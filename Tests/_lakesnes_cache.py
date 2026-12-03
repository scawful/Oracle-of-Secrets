"""Content-addressed shared library cache for LakeSnes's 65816 C CPU core.

Avoids recompiling ``snes/cpu.c`` and ``snes/statehandler.c`` across dozens of
test files by caching ``libcpu-<sha16>.dylib`` in ``~/.cache/oos-test/``
(override via ``OOS_LAKESNES_CACHE_DIR``, with clean fallback to a temp
directory when unwritable) using advisory ``fcntl.flock`` and atomic
``os.replace`` so parallel test workers never race or load partial binaries.
"""
from __future__ import annotations

import ctypes as C
import fcntl
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Mapping, Sequence


_REPO_ROOT = Path(__file__).resolve().parents[1]
_CACHE_ENV = "OOS_LAKESNES_CACHE_DIR"
_DEFAULT_CFLAGS = ("-shared", "-fPIC", "-O2")
_LOCAL_INCLUDE_RE = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE)

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}
_LOADED_LIBS_GUARD = threading.Lock()
_LOADED_LIBS: dict[tuple[str, int, type], C.CDLL] = {}

_MACHO_MAGICS = (
    b"\xcf\xfa\xed\xfe",  # MH_MAGIC_64 (little-endian)
    b"\xfe\xed\xfa\xcf",  # MH_CIGAM_64
    b"\xce\xfa\xed\xfe",  # MH_MAGIC
    b"\xfe\xed\xfa\xce",  # MH_CIGAM
    b"\xca\xfe\xba\xbe",  # FAT_MAGIC
    b"\xbe\xba\xfe\xca",  # FAT_CIGAM
)


class Cpu(C.Structure):
    """ctypes mirror of LakeSnes ``struct Cpu`` from ``snes/cpu.h``."""

    _fields_ = (
        [(n, C.c_void_p) for n in ("mem", "read", "write", "idle")]
        + [(n, C.c_uint16) for n in ("a", "x", "y", "sp", "pc", "dp")]
        + [(n, C.c_uint8) for n in ("k", "db")]
        + [
            (n, C.c_bool)
            for n in (
                "c",
                "z",
                "v",
                "n",
                "i",
                "d",
                "xf",
                "mf",
                "e",
                "waiting",
                "stopped",
                "irqWanted",
                "nmiWanted",
                "intWanted",
                "resetWanted",
            )
        ]
    )


def _shared_lib_ext() -> str:
    if sys.platform == "darwin":
        return ".dylib"
    if sys.platform.startswith("win"):
        return ".dll"
    return ".so"


def _thread_lock_for(key: str) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


def _is_lakesnes_root(path: Path | None) -> bool:
    if path is None:
        return False
    return (path / "snes" / "cpu.c").is_file() and (
        path / "snes" / "statehandler.c"
    ).is_file()


def find_lakesnes(
    root: Path | str | None = None,
    *,
    explicit: Path | str | None = None,
    required: bool = False,
) -> Path | None:
    """Locate a LakeSnes checkout containing ``snes/cpu.c`` and ``snes/statehandler.c``."""
    if explicit is not None:
        cand = Path(explicit).expanduser()
        if _is_lakesnes_root(cand):
            return cand
        raise FileNotFoundError(
            f"LakeSnes CPU sources (snes/cpu.c, snes/statehandler.c) not found under {cand}"
        )

    candidates: list[Path] = []
    for env_name in ("OOS_LAKESNES", "LAKESNES_DIR"):
        env_val = os.environ.get(env_name, "").strip()
        if env_val:
            candidates.append(Path(env_val).expanduser())

    if root is not None:
        base = Path(root).expanduser()
        candidates.extend(
            [
                base,
                base / "lakesnes",
                base.parent / "lakesnes",
                base.parent.parent / "lakesnes",
            ]
        )

    candidates.extend(
        [
            _REPO_ROOT.parent / "lakesnes",
            _REPO_ROOT.parent / "lakesnes" / "lakesnes",
            _REPO_ROOT.parent.parent / "lakesnes",
            Path.home() / "src" / "hobby" / "lakesnes",
            Path("/Users/scawful/src/hobby/lakesnes"),
        ]
    )

    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if _is_lakesnes_root(cand):
            return cand

    if required:
        raise FileNotFoundError(
            "Could not locate LakeSnes checkout (set OOS_LAKESNES or LAKESNES_DIR)"
        )
    return None


def _ensure_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=path, prefix=".oos-cache-probe-", delete=True
        ) as probe:
            probe.write(b"1")
            probe.flush()
        return True
    except OSError:
        return False


def get_cache_dir(cache_dir: Path | str | None = None) -> Path:
    """Return a writable cache directory, falling back to a temp directory if needed."""
    candidates: list[Path] = []
    if cache_dir is not None:
        candidates.append(Path(cache_dir).expanduser())
    else:
        env_dir = os.environ.get(_CACHE_ENV, "").strip()
        if env_dir:
            candidates.append(Path(env_dir).expanduser())
        else:
            candidates.append(Path.home() / ".cache" / "oos-test")

    uid = os.getuid() if hasattr(os, "getuid") else 0
    candidates.append(Path(tempfile.gettempdir()) / f"oos-test-lakesnes-{uid}")

    for cand in candidates:
        if _ensure_writable_dir(cand):
            return cand

    fallback = Path(tempfile.mkdtemp(prefix="oos-test-lakesnes-"))
    return fallback


def _find_compiler() -> str:
    env_cc = os.environ.get("CC", "").strip()
    if env_cc:
        resolved = shutil.which(env_cc) or (env_cc if Path(env_cc).is_file() else None)
        if resolved:
            return resolved
    for name in ("cc", "clang", "gcc"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("C compiler (cc/clang/gcc) not found in PATH")


def _resolve_include(
    header_ref: str,
    owner_dir: Path | None,
    include_dirs: Sequence[Path],
) -> Path | None:
    search_dirs: list[Path] = []
    if owner_dir is not None:
        search_dirs.append(owner_dir)
    search_dirs.extend(include_dirs)
    for base in search_dirs:
        cand = base / header_ref
        if cand.is_file():
            return cand.resolve()
    return None


def _collect_local_headers(
    seed_texts: Sequence[tuple[Path | None, str]],
    include_dirs: Sequence[Path],
) -> list[tuple[str, bytes]]:
    visited: set[Path] = set()
    collected: list[tuple[str, bytes]] = []
    queue: list[tuple[Path | None, str]] = list(seed_texts)

    while queue:
        owner_dir, text = queue.pop(0)
        for match in _LOCAL_INCLUDE_RE.finditer(text):
            inc = match.group(1)
            resolved = _resolve_include(inc, owner_dir, include_dirs)
            if resolved is None or resolved in visited:
                continue
            visited.add(resolved)
            raw = resolved.read_bytes()
            collected.append((inc, raw))
            queue.append((resolved.parent, raw.decode("utf-8", errors="ignore")))

    collected.sort(key=lambda item: item[0])
    return collected


def _compute_cache_key(
    lakesnes_dir: Path,
    compiler: str,
    cflags: Sequence[str],
    extra_sources: Sequence[Path],
    extra_blobs: Mapping[str, bytes],
    bind_toolchain: bool = False,
) -> str:
    cpu_c = lakesnes_dir / "snes" / "cpu.c"
    state_c = lakesnes_dir / "snes" / "statehandler.c"
    cpu_bytes = cpu_c.read_bytes()
    state_bytes = state_c.read_bytes()

    include_dirs: list[Path] = [lakesnes_dir, lakesnes_dir / "snes"]
    for flag in cflags:
        if flag.startswith("-I") and len(flag) > 2:
            inc_p = Path(flag[2:])
            if inc_p.is_dir():
                include_dirs.append(inc_p)

    seeds: list[tuple[Path | None, str]] = [
        (cpu_c.parent, cpu_bytes.decode("utf-8", errors="ignore")),
        (state_c.parent, state_bytes.decode("utf-8", errors="ignore")),
    ]
    extra_src_records: list[tuple[str, bytes]] = []
    for src in extra_sources:
        raw = src.read_bytes()
        extra_src_records.append((src.name, raw))
        seeds.append((src.parent, raw.decode("utf-8", errors="ignore")))

    blob_records: list[tuple[str, bytes]] = []
    for name in sorted(extra_blobs):
        raw = extra_blobs[name]
        blob_records.append((name, raw))
        seeds.append((None, raw.decode("utf-8", errors="ignore")))

    headers = _collect_local_headers(seeds, include_dirs)

    # Normalize the LakeSnes include flag so identical checkouts at different
    # paths still share the exact same content-addressed binary.
    lakesnes_resolved = str(lakesnes_dir.resolve())
    norm_flags: list[str] = []
    for flag in cflags:
        if flag == f"-I{lakesnes_dir}" or flag == f"-I{lakesnes_resolved}":
            norm_flags.append("-I<lakesnes>")
        else:
            norm_flags.append(flag)

    h = hashlib.sha256()

    def feed(tag: str, data: bytes) -> None:
        h.update(tag.encode("utf-8"))
        h.update(b"\x00")
        h.update(len(data).to_bytes(8, "little"))
        h.update(data)

    feed("platform", sys.platform.encode("utf-8"))
    feed("machine", platform.machine().encode("utf-8"))
    feed("compiler", Path(compiler).name.encode("utf-8"))
    if bind_toolchain:
        # Keep existing CPU-test cache entries valid. The full emulator also
        # binds the compiler and its SDK selection to the binary it loads.
        exe = Path(compiler).resolve()
        feed("compiler-path", os.fsencode(exe))
        feed("compiler-version", subprocess.check_output([compiler, "--version"]))
        for name in ("DEVELOPER_DIR", "SDKROOT", "MACOSX_DEPLOYMENT_TARGET",
                     "CPATH", "C_INCLUDE_PATH", "LIBRARY_PATH"):
            feed(name, os.fsencode(os.environ.get(name, "")))
    for fl in norm_flags:
        feed("flag", fl.encode("utf-8"))
    feed("src:snes/cpu.c", cpu_bytes)
    feed("src:snes/statehandler.c", state_bytes)
    for name, raw in headers:
        feed(f"hdr:{name}", raw)
    for name, raw in extra_src_records:
        feed(f"extra_src:{name}", raw)
    for name, raw in blob_records:
        feed(f"blob:{name}", raw)

    return h.hexdigest()[:16]


def _is_valid_cached_lib(path: Path) -> bool:
    try:
        st = path.stat()
    except OSError:
        return False
    if not path.is_file() or st.st_size < 1024:
        return False
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
    except OSError:
        return False
    if sys.platform == "darwin":
        return magic in _MACHO_MAGICS
    if sys.platform.startswith("linux"):
        return magic == b"\x7fELF"
    return True


def _compile_dylib(
    cmd: Sequence[str],
    out_path: Path,
) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"LakeSnes compilation failed (exit {res.returncode}):\n"
            f"cmd: {' '.join(cmd)}\n"
            f"stdout: {res.stdout}\n"
            f"stderr: {res.stderr}"
        )
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError(f"LakeSnes compilation produced empty output: {out_path}")


def get_lakesnes_path(
    lakesnes: Path | str | None = None,
    *,
    root: Path | str | None = None,
    extra_sources: Sequence[Path | str] = (),
    extra_cflags: Sequence[str] = (),
    extra_blobs: Mapping[str, bytes | str] | None = None,
    cache_dir: Path | str | None = None,
    force: bool = False,
    bind_toolchain: bool = False,
) -> Path:
    """Return path to cached ``libcpu-<sha16>.dylib``, compiling atomically on miss."""
    src_root = find_lakesnes(root=root, explicit=lakesnes, required=True)
    assert src_root is not None

    resolved_cache_dir = get_cache_dir(cache_dir)
    compiler = _find_compiler()

    resolved_extra_sources = [Path(s).resolve() for s in extra_sources]
    norm_blobs: dict[str, bytes] = {}
    if extra_blobs:
        for name, content in extra_blobs.items():
            norm_blobs[name] = (
                content.encode("utf-8") if isinstance(content, str) else bytes(content)
            )

    cflags: list[str] = [*_DEFAULT_CFLAGS, *extra_cflags]
    if (resolved_extra_sources or norm_blobs) and f"-I{src_root}" not in cflags:
        cflags.append(f"-I{src_root}")

    sha16 = _compute_cache_key(
        src_root, compiler, cflags, resolved_extra_sources, norm_blobs, bind_toolchain
    )
    ext = _shared_lib_ext()
    target_path = resolved_cache_dir / f"libcpu-{sha16}{ext}"

    if not force and _is_valid_cached_lib(target_path):
        return target_path

    lock_path = resolved_cache_dir / f".libcpu-{sha16}.lock"
    t_lock = _thread_lock_for(str(lock_path))
    with t_lock:
        with lock_path.open("a+") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                if force:
                    try:
                        target_path.unlink()
                    except FileNotFoundError:
                        pass
                elif _is_valid_cached_lib(target_path):
                    return target_path

                tmp_fd, tmp_name = tempfile.mkstemp(
                    dir=resolved_cache_dir,
                    prefix=f".libcpu-{sha16}.",
                    suffix=ext,
                )
                os.close(tmp_fd)
                tmp_path = Path(tmp_name)

                blob_tmpdir: tempfile.TemporaryDirectory[str] | None = None
                try:
                    blob_paths: list[Path] = []
                    if norm_blobs:
                        blob_tmpdir = tempfile.TemporaryDirectory(
                            prefix="oos-lakesnes-blobs-"
                        )
                        broot = Path(blob_tmpdir.name)
                        for rel, raw in sorted(norm_blobs.items()):
                            dest = broot / rel
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(raw)
                            blob_paths.append(dest)

                    cmd = [
                        compiler,
                        *cflags,
                        str(src_root / "snes" / "cpu.c"),
                        str(src_root / "snes" / "statehandler.c"),
                        *(str(p) for p in resolved_extra_sources),
                        *(str(p) for p in blob_paths),
                        "-o",
                        str(tmp_path),
                    ]
                    _compile_dylib(cmd, tmp_path)
                    os.chmod(tmp_path, 0o755)
                    os.replace(tmp_path, target_path)
                except Exception:
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                    raise
                finally:
                    if blob_tmpdir is not None:
                        blob_tmpdir.cleanup()
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    return target_path


def _configure_cpu_api(lib: C.CDLL, cpu_cls: type[C.Structure]) -> C.CDLL:
    cpu_ptr = C.POINTER(cpu_cls)
    if hasattr(lib, "cpu_init"):
        lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
        lib.cpu_init.restype = cpu_ptr
    if hasattr(lib, "cpu_free"):
        lib.cpu_free.argtypes = [cpu_ptr]
        lib.cpu_free.restype = None
    if hasattr(lib, "cpu_reset"):
        lib.cpu_reset.argtypes = [cpu_ptr, C.c_bool]
        lib.cpu_reset.restype = None
    if hasattr(lib, "cpu_runOpcode"):
        lib.cpu_runOpcode.argtypes = [cpu_ptr]
        lib.cpu_runOpcode.restype = C.c_int
    if hasattr(lib, "cpu_nmi"):
        lib.cpu_nmi.argtypes = [cpu_ptr]
        lib.cpu_nmi.restype = None
    if hasattr(lib, "cpu_setIrq"):
        lib.cpu_setIrq.argtypes = [cpu_ptr, C.c_bool]
        lib.cpu_setIrq.restype = None
    return lib


def load_lakesnes_lib(
    lakesnes: Path | str | None = None,
    *,
    root: Path | str | None = None,
    cpu_cls: type[C.Structure] = Cpu,
    extra_sources: Sequence[Path | str] = (),
    extra_cflags: Sequence[str] = (),
    extra_blobs: Mapping[str, bytes | str] | None = None,
    cache_dir: Path | str | None = None,
    optional: bool = False,
) -> C.CDLL | None:
    """Load the cached LakeSnes ``CDLL`` and configure exact ctypes signatures.

    If ``optional=True`` and no LakeSnes checkout is found (when ``lakesnes`` is
    not explicitly specified), returns ``None``. Automatically recovers from
    corrupt on-disk binaries by invalidating and recompiling under lock.
    """
    if lakesnes is None and optional and find_lakesnes(root=root) is None:
        return None

    lib_path = get_lakesnes_path(
        lakesnes=lakesnes,
        root=root,
        extra_sources=extra_sources,
        extra_cflags=extra_cflags,
        extra_blobs=extra_blobs,
        cache_dir=cache_dir,
    )

    try:
        st_ino = lib_path.stat().st_ino
    except OSError:
        st_ino = 0

    mem_key = (str(lib_path), st_ino, cpu_cls)
    with _LOADED_LIBS_GUARD:
        cached = _LOADED_LIBS.get(mem_key)
        if cached is not None:
            return cached

    try:
        lib = C.CDLL(str(lib_path))
    except OSError:
        # Corrupt binary that passed size/magic header check: force rebuild once.
        lib_path = get_lakesnes_path(
            lakesnes=lakesnes,
            root=root,
            extra_sources=extra_sources,
            extra_cflags=extra_cflags,
            extra_blobs=extra_blobs,
            cache_dir=cache_dir,
            force=True,
        )
        lib = C.CDLL(str(lib_path))
        try:
            st_ino = lib_path.stat().st_ino
        except OSError:
            st_ino = 0
        mem_key = (str(lib_path), st_ino, cpu_cls)

    _configure_cpu_api(lib, cpu_cls)
    with _LOADED_LIBS_GUARD:
        _LOADED_LIBS[mem_key] = lib
    return lib
