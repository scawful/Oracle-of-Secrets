#!/usr/bin/env python3
"""Stage A OOSX v1 verification & LakeSNES 65816 proofs.

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import configparser
import hashlib
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

import test_post_b1_progression_and_fixes as pb1  # noqa: E402


OOSX_HEADER_SNES = 0x68A000
OOSX_HEADER_PC = 0x342000
OOSX_EXITS_PC = 0x342040
OOSX_HOLES_PC = 0x343740
OOSX_CHESTS_PC = 0x343880
OOSX_STAGE_B_START_PC = 0x344000  # $68:C000..$68:EFFF
OOSX_STAGE_B_END_PC = 0x347000
OOSR_META_PC = 0x07FE80
OOSG_META_PC = 0x07FED0
OW_ENT_EXT_PC = 0x2F0000  # $5E:8000..$5E:82FF

_NATIVE_OW_DIR_PC = 0x147000
_NATIVE_OW_MAGIC = b"OOSOW192"
DEFAULT_YAZE_BUNDLE = (
    Path.home() / "Zelda" / "Projects" / "Oracle-of-Secrets" / "Oracle-of-Secrets.yazeproj"
)
_REV5_BUNDLE_ENTRIES = ("project.yaze", "manifest.json", "assets", "project")
_AUTHORING_BUNDLE_BUILD = ROOT / "Scripts" / "Build" / "authoring_bundle_build.py"
_SYM_SOURCE_ANCHORS = (
    "/Oracle_main.asm",
    "/Core/message.asm",
    "/Items/all_items.asm",
    "/Core/ram.asm",
)
_SYM_SOURCE_LINE_RE = re.compile(r"^([0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+)(.+)$")


def _detect_native_ow_revision(rom_path: Path) -> int:
    """Return the installed OOSOW192 special-overworld directory revision, or 0 if absent."""
    with rom_path.open("rb") as fh:
        fh.seek(_NATIVE_OW_DIR_PC)
        hdr = fh.read(10)
    if len(hdr) < 10 or hdr[:8] != _NATIVE_OW_MAGIC:
        return 0
    return struct.unpack_from("<H", hdr, 8)[0]


def _find_project_bundle(
    bundle_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    """Locate a read-only .yazeproj bundle containing project.yaze."""
    active_env = os.environ if env is None else env
    raw_candidates: list[Path] = []
    if bundle_dir is not None:
        raw_candidates.append(bundle_dir)
    for key in ("OOS_PROJECT_BUNDLE", "YAZE_PROJECT_FILE"):
        val = (active_env.get(key) or "").strip()
        if val:
            raw_candidates.append(Path(val).expanduser())
    raw_candidates.append(DEFAULT_YAZE_BUNDLE)
    for cand in raw_candidates:
        root = cand.parent if cand.is_file() else cand
        if (root / "project.yaze").is_file():
            return root
    return None


def _find_shadow_base_rom(env: Mapping[str, str] | None = None) -> Path | None:
    """Resolve a read-only base ROM for shadow assembly (OOS_BASE_ROM > live bundle > oos168.sfc)."""
    active_env = os.environ if env is None else env
    raw_base = (active_env.get("OOS_BASE_ROM") or "").strip()
    if raw_base:
        cand = Path(raw_base).expanduser()
        if not cand.is_file():
            raise FileNotFoundError(f"OOS_BASE_ROM does not exist: {cand}")
        return cand
    bundle = _find_project_bundle(env=active_env)
    if bundle is not None:
        live_rom = bundle / "rom"
        if live_rom.is_file():
            return live_rom
    return pb1.find_base_rom_readonly()


def _find_z3ed_for_shadow(
    z3ed_bin: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Resolve z3ed for shadow assembly (OOS_Z3ED_BIN > oracle_render.py which > explicit > PATH > daily)."""
    active_env = os.environ if env is None else env
    env_bin = (active_env.get("OOS_Z3ED_BIN") or "").strip()
    if env_bin:
        cand = Path(env_bin).expanduser()
        if cand.is_file():
            return str(cand)
    locator = ROOT / "Scripts" / "Tools" / "oracle_render.py"
    if locator.is_file():
        try:
            proc = subprocess.run(
                [sys.executable, str(locator), "which"],
                capture_output=True,
                text=True,
                env=None if env is None else dict(env),
            )
        except (OSError, subprocess.SubprocessError):
            proc = None
        if proc is not None and proc.returncode == 0:
            lines = [
                line.strip()
                for line in (proc.stdout or "").splitlines()
                if line.strip()
            ]
            if lines:
                cand = Path(lines[-1]).expanduser()
                if cand.is_file():
                    return str(cand)
    if z3ed_bin:
        return z3ed_bin
    found = pb1.find_z3ed()
    if found:
        return found
    daily = Path.home() / ".local" / "yaze" / "daily" / "current" / "z3ed"
    if daily.is_file():
        return str(daily)
    return None


def _make_tree_writable(root: Path) -> None:
    """Ensure staged copies under a temp dir are owner-writable for edits and cleanup."""
    if root.is_dir():
        root.chmod(root.stat().st_mode | 0o700)
        for dirpath, dirnames, filenames in os.walk(root):
            dp = Path(dirpath)
            dp.chmod(dp.stat().st_mode | 0o700)
            for dname in dirnames:
                sub = dp / dname
                if not sub.is_symlink():
                    sub.chmod(sub.stat().st_mode | 0o700)
            for fname in filenames:
                fpath = dp / fname
                if not fpath.is_symlink():
                    fpath.chmod(fpath.stat().st_mode | 0o200)
    elif root.exists() and not root.is_symlink():
        root.chmod(root.stat().st_mode | 0o200)


def _project_admits_page_tile16(project_file: Path) -> bool:
    """Read [feature_flags] experimental_page_tile16 the way a real Yaze Build does.

    Uses authoring_bundle_build._admits_page_tile16 itself, so the spellings
    ("true", "1", "yes"; anything else or absent is off) cannot drift from the
    Build that decides whether build_rom.sh gets --experimental-page-tile16.
    """
    spec = importlib.util.spec_from_file_location(
        "_oos_authoring_bundle_build", _AUTHORING_BUNDLE_BUILD
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = configparser.ConfigParser(interpolation=None)
    config.read(project_file, encoding="utf-8")
    return module._admits_page_tile16(config)


def _rev5_native_args(
    base_rom: Path,
    ctx_dir: Path,
    *,
    project_context: Path | None = None,
    bundle_dir: Path | None = None,
    code_folder: Path | None = None,
) -> tuple[Path, list[str]]:
    """Native-overworld stage inputs for base_rom: (lyra_rom, extra lyra args).

    Revision3/4 or no directory: (base_rom, []). Revision5: binds a copy of the
    project (project_context, else the .yazeproj bundle staged into ctx_dir with
    code_folder, default ROOT) and returns
    ["--experimental-page-tile16", "--project-context", ctx]. As in a real
    Yaze Build, a project whose experimental_page_tile16 flag is off is
    refused: Build would not pass the flag, and lyra_native_loaders.py refuses
    revision5 without it.
    """
    if _detect_native_ow_revision(base_rom) != 5:
        return base_rom, []
    lyra_rom = base_rom
    ctx_file = project_context
    if ctx_file is None:
        resolved_bundle = _find_project_bundle(bundle_dir=bundle_dir)
        if resolved_bundle is None:
            raise unittest.SkipTest(
                "rev5 base ROM requires a .yazeproj bundle for --project-context "
                "(set OOS_PROJECT_BUNDLE / YAZE_PROJECT_FILE or pass "
                "OOS_TEST_ROM + OOS_TEST_SYM)"
            )
        lyra_rom, ctx_file = _stage_rev5_project_context(
            resolved_bundle, base_rom, ctx_dir, code_folder=code_folder
        )
    if not _project_admits_page_tile16(Path(ctx_file)):
        raise RuntimeError(
            f"{ctx_file}: [feature_flags] experimental_page_tile16 is not on, so a "
            "Yaze Build of this project would not pass --experimental-page-tile16 "
            "and lyra_native_loaders.py refuses the revision5 base ROM "
            f"{base_rom}"
        )
    return lyra_rom, ["--experimental-page-tile16", "--project-context", str(ctx_file)]


def _stage_rev5_project_context(
    bundle_dir: Path,
    base_rom: Path,
    ctx_dir: Path,
    *,
    code_folder: Path | None = None,
) -> tuple[Path, Path]:
    """Copy a read-only .yazeproj descriptor into ctx_dir and bind it to base_rom + code_folder (default ROOT)."""
    ctx_dir.mkdir(parents=True, exist_ok=True)
    for item in _REV5_BUNDLE_ENTRIES:
        src = bundle_dir / item
        dst = ctx_dir / item
        if src.is_dir():
            shutil.copytree(src, dst, copy_function=shutil.copyfile)
            _make_tree_writable(dst)
        elif src.is_file():
            shutil.copyfile(src, dst)
    rom_copy = ctx_dir / "rom"
    shutil.copyfile(base_rom, rom_copy)
    sha1 = hashlib.sha1(rom_copy.read_bytes()).hexdigest()
    root_resolved = (ROOT if code_folder is None else code_folder).resolve()
    py = ctx_dir / "project.yaze"
    py.chmod(py.stat().st_mode | 0o200)
    txt = py.read_text(encoding="utf-8")
    txt = re.sub(r"^rom_filename=.*$", lambda _m: "rom_filename=rom", txt, flags=re.MULTILINE)
    txt = re.sub(r"^expected_hash=.*$", lambda _m: f"expected_hash={sha1}", txt, flags=re.MULTILINE)
    txt = re.sub(
        r"^code_folder=.*$",
        lambda _m: f"code_folder={root_resolved}",
        txt,
        flags=re.MULTILINE,
    )
    txt = re.sub(
        r"^custom_objects_folder=.*$",
        lambda _m: f"custom_objects_folder={root_resolved / 'Dungeons' / 'Objects' / 'Data'}",
        txt,
        flags=re.MULTILINE,
    )
    spec = root_resolved / "Data" / "graphics" / "source_sprite_sheets.json"
    if spec.is_file():
        spec_sha1 = hashlib.sha1(spec.read_bytes()).hexdigest()
        txt = re.sub(
            r"^source_spec_sha1=.*$",
            lambda _m: f"source_spec_sha1={spec_sha1}",
            txt,
            flags=re.MULTILINE,
        )
    py.write_text(txt, encoding="utf-8")
    return rom_copy, py


def _first_env_var(
    active_env: Mapping[str, str],
    names: tuple[str, ...],
) -> tuple[str | None, str]:
    for name in names:
        val = (active_env.get(name) or "").strip()
        if val:
            return name, val
    return None, ""


def _resolve_prebuilt_rom_and_sym(
    env: Mapping[str, str] | None = None,
    *,
    extra_rom_vars: tuple[str, ...] = (),
    extra_sym_vars: tuple[str, ...] = (),
) -> tuple[Path, Path] | None:
    """Resolve explicit compiled ROM/SYM env vars, or return None to allow shadow assembly."""
    active_env = os.environ if env is None else env
    rom_var, raw_rom = _first_env_var(active_env, ("OOS_TEST_ROM", *extra_rom_vars))
    sym_var, raw_sym = _first_env_var(active_env, ("OOS_TEST_SYM", *extra_sym_vars))

    if not raw_rom and not raw_sym:
        return None

    if raw_rom:
        rom_path = Path(raw_rom)
        if not rom_path.is_file():
            raise FileNotFoundError(f"{rom_var} does not exist: {rom_path}")
        if raw_sym:
            sym_path = Path(raw_sym)
            if not sym_path.is_file():
                raise FileNotFoundError(f"{sym_var} does not exist: {sym_path}")
            return rom_path, sym_path
        sibling_sym = rom_path.with_suffix(".sym")
        if sibling_sym.is_file():
            return rom_path, sibling_sym
        raise unittest.SkipTest(
            f"OOS_TEST_SYM is not set and no sibling .sym exists next to "
            f"{rom_var} ({rom_path}); set OOS_TEST_SYM or unset {rom_var} "
            "to use shadow assembly"
        )

    sym_path = Path(raw_sym)
    if not sym_path.is_file():
        raise FileNotFoundError(f"{sym_var} does not exist: {sym_path}")
    sibling_rom = sym_path.with_suffix(".sfc")
    if sibling_rom.is_file():
        return sibling_rom, sym_path
    raise unittest.SkipTest(
        f"OOS_TEST_ROM is not set and no sibling .sfc exists next to "
        f"{sym_var} ({sym_path}); set OOS_TEST_ROM or unset {sym_var} "
        "to use shadow assembly"
    )


def _resolve_prebuilt_build_log(
    rom_path: Path,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    """Resolve optional OOS_TEST_BUILD_LOG or sibling .asm.log for a prebuilt ROM."""
    active_env = os.environ if env is None else env
    raw_log = (active_env.get("OOS_TEST_BUILD_LOG") or "").strip()
    if raw_log:
        log_path = Path(raw_log)
        if not log_path.is_file():
            raise FileNotFoundError(f"OOS_TEST_BUILD_LOG does not exist: {log_path}")
        return log_path
    sibling_log = rom_path.with_suffix(".asm.log")
    return sibling_log if sibling_log.is_file() else None


def _normalize_sym_source_files(
    raw_sym: str,
    root: Path,
    extra_roots: tuple[Path, ...] = (),
) -> str:
    """Normalize absolute build-root prefixes in WLA [source files] to repo-relative POSIX paths."""
    lines = raw_sym.splitlines()
    detected_prefix: str | None = None
    in_sources = False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_sources = s == "[source files]"
            continue
        if not in_sources or not s or s.startswith(";"):
            continue
        m = _SYM_SOURCE_LINE_RE.match(s)
        if not m:
            continue
        norm = m.group(2).replace("\\", "/")
        for anchor in _SYM_SOURCE_ANCHORS:
            if norm.endswith(anchor):
                cand = norm[: -len(anchor) + 1]
                if cand.startswith("/"):
                    detected_prefix = cand
                    break
        if detected_prefix is not None:
            break

    root_prefixes: list[str] = []
    for base in (*extra_roots, root):
        for p in (base.resolve().as_posix(), base.as_posix()):
            pref = p.rstrip("/") + "/"
            if pref not in root_prefixes:
                root_prefixes.append(pref)
    if detected_prefix is not None and detected_prefix not in root_prefixes:
        root_prefixes.insert(0, detected_prefix)

    out: list[str] = []
    in_sources = False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_sources = s == "[source files]"
            out.append(line)
            continue
        if in_sources and s and not s.startswith(";"):
            m = _SYM_SOURCE_LINE_RE.match(s)
            if m:
                norm = m.group(2).replace("\\", "/")
                for pref in root_prefixes:
                    if norm.startswith(pref):
                        norm = norm[len(pref) :]
                        break
                while norm.startswith("./"):
                    norm = norm[2:]
                out.append(f"{m.group(1)}{norm}")
                continue
        out.append(line)
    return "\n".join(out) + ("\n" if raw_sym.endswith(("\n", "\r")) else "")


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    return (bank << 15) | (off & 0x7FFF)


def _shadow_assemble(
    base_rom: Path,
    out_rom: Path,
    out_sym: Path,
    asar_bin: str,
    z3ed_bin: str | None,
    *,
    run_lyra: bool = True,
    preseeded_cache: Path | None = None,
    project_context: Path | None = None,
    bundle_dir: Path | None = None,
) -> tuple[str, Path, object]:
    """Assemble Oracle_main.asm in a shadow copy; returns (stdout, shadow_dir, td_obj)."""
    td_obj = tempfile.TemporaryDirectory(prefix="oos-oosx-shadow-")
    try:
        tdir = Path(td_obj.name)
        shadow = tdir / "src"
        shadow.mkdir()

        for p in ROOT.iterdir():
            if p.name in (".git", ".cache", "Data", "Dungeons", "Roms"):
                continue
            (shadow / p.name).symlink_to(p)
        (shadow / "Roms").mkdir()
        if preseeded_cache is not None:
            shutil.copytree(preseeded_cache, shadow / ".cache")
        else:
            (shadow / ".cache").mkdir()
        (shadow / "Data").mkdir()
        for p in (ROOT / "Data").iterdir():
            if p.name == "overworld":
                continue
            (shadow / "Data" / p.name).symlink_to(p)
        (shadow / "Data" / "overworld").mkdir()
        for p in (ROOT / "Data" / "overworld").iterdir():
            if p.name == "sprite_sets_night_p2_vram.asm":
                continue
            (shadow / "Data" / "overworld" / p.name).symlink_to(p)
        night_asm_src = ROOT / "Data" / "overworld" / "sprite_sets_night_p2_vram.asm"
        night_asm_dst = shadow / "Data" / "overworld" / "sprite_sets_night_p2_vram.asm"
        if night_asm_src.is_file():
            shutil.copyfile(night_asm_src, night_asm_dst)
        (shadow / "Dungeons").mkdir()
        for p in (ROOT / "Dungeons").iterdir():
            if p.name == "generated":
                continue
            (shadow / "Dungeons" / p.name).symlink_to(p)
        (shadow / "Dungeons" / "d4_water_control.asm").unlink()
        shutil.copyfile(
            ROOT / "Dungeons" / "d4_water_control.asm",
            shadow / "Dungeons" / "d4_water_control.asm",
        )
        (shadow / "Dungeons" / "generated").mkdir()
        for p in (ROOT / "Dungeons" / "generated").iterdir():
            if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
                continue
            (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
        wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
        if wgr.is_file():
            shutil.copyfile(wgr, shadow / "Dungeons" / "generated" / wgr.name)

        resolved_z3ed = _find_z3ed_for_shadow(z3ed_bin)
        lyra_rom = base_rom
        native_args = ["--build-cache", str(shadow / ".cache")]
        if run_lyra:
            lyra_rom, rev5_args = _rev5_native_args(
                base_rom,
                tdir / "project_ctx",
                project_context=project_context,
                bundle_dir=bundle_dir,
            )
            native_args.extend(rev5_args)
        if resolved_z3ed:
            native_args.extend(["--z3ed", resolved_z3ed])

        if run_lyra:
            sync_script = ROOT / "Scripts" / "Generate" / "sync_sprite_sets_night_p2_vram.py"
            if night_asm_dst.is_file() and sync_script.is_file():
                subprocess.run(
                    [
                        sys.executable,
                        str(sync_script),
                        "--root",
                        str(ROOT),
                        "--bind-project-rosters",
                        str(lyra_rom),
                        "--output",
                        str(night_asm_dst),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom",
                    str(lyra_rom),
                    "--constants",
                    str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                    *native_args,
                ],
                cwd=str(shadow),
                check=True,
                capture_output=True,
                text=True,
            )
            if resolved_z3ed:
                subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
                        "--derive-saved",
                        "--root",
                        str(shadow),
                        "--source",
                        str(lyra_rom),
                        "--output",
                        str(shadow / "Dungeons" / "generated"),
                        "--z3ed",
                        resolved_z3ed,
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )

        def _run_asar() -> str:
            shutil.copyfile(base_rom, out_rom)
            res = subprocess.run(
                [
                    asar_bin,
                    "--no-title-check",
                    f"-I{shadow}",
                    "--symbols=wla",
                    f"--symbols-path={out_sym}",
                    str(shadow / "Oracle_main.asm"),
                    str(out_rom),
                ],
                cwd=str(shadow),
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
            return res.stdout

        stdout = _run_asar()
        if run_lyra and (shadow / ".cache" / "special_overworld_native_source.json").is_file():
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom",
                    str(lyra_rom),
                    "--seal-compiled",
                    str(out_rom),
                    "--symbols",
                    str(out_sym),
                    *native_args,
                ],
                cwd=str(shadow),
                check=True,
                capture_output=True,
                text=True,
            )
            if (shadow / ".cache" / "binaries" / "special-overworld-directory.bin").is_file():
                stdout = _run_asar()

        if run_lyra:
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom",
                    str(lyra_rom),
                    "--compiled",
                    str(out_rom),
                    "--symbols",
                    str(out_sym),
                    *native_args,
                ],
                cwd=str(shadow),
                check=True,
                capture_output=True,
                text=True,
            )
        return stdout, shadow, td_obj  # caller cleans up td_obj
    except BaseException:
        td_obj.cleanup()
        raise


# Items/all_items.asm "Bank2B Free Space" must not drop below this.
BANK2B_FREE_FLOOR = 1388

class SramFullRomCpu(pb1.FullRomCpu):
    """pb1.FullRomCpu extended with $70:0000..$70:1FFF SRAM and stop_pcs runner."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.cart_sram = bytearray(0x2000)
        super().__init__(lib, rom, labels)

    def _read(self, addr: int) -> int:
        if ((addr >> 16) & 0x7F) == 0x70 and (addr & 0xFFFF) < len(self.cart_sram):
            return self.cart_sram[addr & 0xFFFF]
        return super()._read(addr)

    def _write(self, addr: int, val: int) -> None:
        if ((addr >> 16) & 0x7F) == 0x70 and (addr & 0xFFFF) < len(self.cart_sram):
            self.cart_sram[addr & 0xFFFF] = val & 0xFF
            return
        super()._write(addr, val)

    def run_until(
        self,
        start_pc: int,
        stop_pcs: set[int],
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0,
        m8: bool = True,
        x8: bool = True,
        sp: int = 0x01FF,
        push_ret16: int | None = None,
        limit: int = 60000,
    ) -> int:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.mf = m8
        cpu.xf = x8
        cpu.c = False
        cpu.dp = 0x0000
        cpu.db = db & 0xFF
        cpu.sp = sp
        cpu.k = (start_pc >> 16) & 0xFF
        cpu.pc = start_pc & 0xFFFF
        if push_ret16 is not None:
            self.put(sp, (push_ret16 >> 8) & 0xFF)
            self.put(sp - 1, push_ret16 & 0xFF)
            cpu.sp = sp - 2
        for _ in range(limit):
            cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
            if cur in stop_pcs:
                return cur
            self.lib.cpu_runOpcode(self.ptr)
        cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
        raise AssertionError(f"run_until timed out at ${cur:06X} (start=${start_pc:06X})")


class OOSXStageAExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asar = pb1.find_asar()
        cls.base_rom = _find_shadow_base_rom()
        cls.z3ed = _find_z3ed_for_shadow()
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosx-stage-a-")
        try:
            tdir = Path(cls._tmp.name)
            cls.rom_path = tdir / "oosx_stage_a.sfc"
            cls.sym_path = tdir / "oosx_stage_a.sym"
            cls.base_bytes = cls.base_rom.read_bytes()

            stdout, shadow, shadow_td = _shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            try:
                cls.base_cache = tdir / "base_cache"
                shutil.copytree(shadow / ".cache", cls.base_cache)
            finally:
                shadow_td.cleanup()

            cls.build_stdout = stdout
            cls.rom_bytes = cls.rom_path.read_bytes()
            cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        except BaseException:
            cls._tmp.cleanup()
            cls._tmp = None
            raise

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _cpu(self, rom_override: bytes | None = None) -> SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return SramFullRomCpu(self.lib, rom_override or self.rom_bytes, self.labels)

    def test_01_header_tables_and_static_checks(self):
        d = self.rom_bytes
        self.assertEqual(d[OOSX_HEADER_PC : OOSX_HEADER_PC + 4], b"OOSX")
        (
            ver,
            flags,
            exit_cap,
            ow_ent_cap,
            hole_cap,
            chest_cap,
            dgn_cap,
            base_cnt,
            ext_stride,
            exits_snes,
            ow_base_snes,
            ow_ext_snes,
            holes_snes,
            chests_snes,
            v2_hdr,
            v2_tbl,
            v2_rooms,
            v2_sram_kb,
            v2_ext_save,
        ) = struct.unpack_from("<HHHHHHBBHIIIIIIIHHI", d, OOSX_HEADER_PC + 4)

        self.assertEqual(ver, 1)
        self.assertEqual(flags, 0x001F)
        self.assertEqual(exit_cap, 256)
        self.assertEqual(ow_ent_cap, 256)
        self.assertEqual(hole_cap, 64)
        self.assertEqual(chest_cap, 512)
        self.assertEqual(dgn_cap, 16)
        self.assertEqual(base_cnt, 129)
        self.assertEqual(ext_stride, 0x0100)
        self.assertEqual(exits_snes, 0x0068A040)
        self.assertEqual(ow_base_snes, 0x001BB96F)
        self.assertEqual(ow_ext_snes, 0x005E8000)
        self.assertEqual(holes_snes, 0x0068B740)
        self.assertEqual(chests_snes, 0x0068B880)
        self.assertEqual((v2_hdr, v2_tbl, v2_rooms, v2_sram_kb, v2_ext_save), (0, 0, 0x0140, 8, 0))
        self.assertEqual(d[OOSX_HEADER_PC + 0x38 : OOSX_HEADER_PC + 0x40], b"\x00" * 8)

        # Bank $68 $68:C000..$68:EFFF: Stage B (OOSR v2) is not placed (header
        # pointers above stay 0). Since 4164d6195 (scawful, 2026-11-28) the
        # span holds WallSel_SlotSrc/SlotLen (wall_profiles.asm asserts
        # <= $68F000; Core/oosx_expansion.asm:13-14). The tables must start at
        # $68:C000, stay inside the span, and leave its tail untouched.
        slot_src = self.labels["Oracle_WallSel_SlotSrc"]
        slot_end = self.labels["Oracle_WallSel_SlotTables_End"]
        self.assertEqual(slot_src, 0x68C000)
        self.assertLessEqual(slot_end, 0x68F000)
        tail_pc = snes_to_pc(slot_end)
        self.assertEqual(
            d[tail_pc:OOSX_STAGE_B_END_PC],
            self.base_bytes[tail_pc:OOSX_STAGE_B_END_PC],
        )
        # OOSR v1 and OOSG v1 untouched in Bank $0F
        self.assertEqual(d[OOSR_META_PC : OOSR_META_PC + 4], b"OOSR")
        self.assertEqual(d[OOSG_META_PC : OOSG_META_PC + 4], b"OOSG")

        # Bank $2B free space floor (no regression)
        m = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m)
        # Regression floor: master beefc496 measures 1388 B free.
        self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR)

        # Initial exit $2E keeps Ranch coordinates and $4F..$FF are clean deleted ($FFFF)
        y_player_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0900 + 0x4F * 2)[0]
        x_player_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0B00 + 0x4F * 2)[0]
        room_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x4F * 2)[0]
        self.assertEqual((room_4f, y_player_4f, x_player_4f), (0xFFFF, 0xFFFF, 0xFFFF))
        self.assertEqual(struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0900 + 0x2E * 2)[0], 0x0289)
        self.assertEqual(struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0B00 + 0x2E * 2)[0], 0x01C8)

        # Holes 0..18 copied + 19..63 unused
        self.assertEqual(struct.unpack_from("<H", d, OOSX_HOLES_PC + 19 * 2)[0], 0xFFFF)
        self.assertEqual(d[OOSX_HOLES_PC + 256 + 19], 0xFF)

        # Chests pointer & length at $01:EBF6 / $01:EBFB clean and Shrines preserved
        self.assertEqual(d[snes_to_pc(0x01EBF5)], 0xE0)
        chest_len = struct.unpack_from("<H", d, snes_to_pc(0x01EBF6))[0]
        chest_ptr = int.from_bytes(d[snes_to_pc(0x01EBFB) : snes_to_pc(0x01EBFB) + 3], "little")
        self.assertEqual(chest_ptr, 0x68B880)
        self.assertGreater(chest_len, 0)
        self.assertLessEqual(chest_len, 0x0600)

        # Windmill $63 companion cells preserved in $5E:8000..$5E:82FF
        self.assertEqual(struct.unpack_from("<HHH", d, OW_ENT_EXT_PC), (0x0063, 0x0063, 0x0063))
        self.assertEqual(struct.unpack_from("<HHH", d, OW_ENT_EXT_PC + 0x100), (0x035C, 0x0360, 0x0362))
        self.assertEqual(d[OW_ENT_EXT_PC + 0x200 : OW_ENT_EXT_PC + 0x203], b"\x33\x33\x33")

        # Overlap & flag gates
        norm_sym = _normalize_sym_source_files(
            self.sym_path.read_text(encoding="utf-8"),
            ROOT,
        )
        nsym = Path(self._tmp.name) / "norm_static.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        log_p = Path(self._tmp.name) / "build.log"
        log_p.write_text(self.build_stdout, encoding="utf-8")
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(nsym), "--root", str(ROOT)],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
            [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_p)],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def test_02_conditional_init_preserves_editor_mutations_across_reassembly(self):
        mut = bytearray(self.rom_bytes)
        # Exit #0x55 across all 13 SOA fields
        e = 0x55
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0000 + e * 2, 0x0129)
        mut[OOSX_EXITS_PC + 0x0200 + e] = 0x20
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0300 + e * 2, 0x0512)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0500 + e * 2, 0x0210)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0700 + e * 2, 0x0180)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0900 + e * 2, 0x0290)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0B00 + e * 2, 0x01A0)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0D00 + e * 2, 0x02A0)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0F00 + e * 2, 0x01C0)
        mut[OOSX_EXITS_PC + 0x1100 + e] = 0xFE
        mut[OOSX_EXITS_PC + 0x1200 + e] = 0x06
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x1300 + e * 2, 0x1234)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x1500 + e * 2, 0x5678)

        # OW Entrance #0x85 (ext row 4) and row 127 (boundary)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 4 * 2, 0x0020)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x103C)
        mut[OW_ENT_EXT_PC + 0x200 + 4] = 0x87
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 127 * 2, 0x0042)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 0x100 + 127 * 2, 0x05A0)
        mut[OW_ENT_EXT_PC + 0x200 + 127] = 0x9A

        # Hole #0x15
        h = 0x15
        struct.pack_into("<H", mut, OOSX_HOLES_PC + h * 2, 0x0688)
        struct.pack_into("<H", mut, OOSX_HOLES_PC + 128 + h * 2, 0x0025)
        mut[OOSX_HOLES_PC + 256 + h] = 0x88

        # Chest #170 + update active length $01:EBF6 -> 171*3 = 513 ($0201)
        struct.pack_into("<HB", mut, OOSX_CHESTS_PC + 170 * 3, 0x0128, 0x4B)
        struct.pack_into("<H", mut, snes_to_pc(0x01EBF6), 0x0201)

        tdir = Path(self._tmp.name)
        mut_in = tdir / "mut_in.sfc"
        rebuilt = tdir / "rebuilt.sfc"
        rebuilt_sym = tdir / "rebuilt.sym"

        # 2a. Mutate unpatched base ROM with OOSX v1 + custom Exit #0x00 / #0x55 / Ent #0x85 / row 127 / Hole #0x15 / Chest #170
        mut_base = bytearray(self.base_bytes)
        mut_base[OOSX_HEADER_PC : OOSX_EXITS_PC] = mut[OOSX_HEADER_PC : OOSX_EXITS_PC]
        mut_base[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700] = mut[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700]
        # Also mutate existing Exit #0x00 MapId to prove vanilla rows $00..$4E preserve edits once OOSX is active
        mut_base[OOSX_EXITS_PC + 0x0200] = 0x77
        mut_base[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300] = mut[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300]
        mut_base[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140] = mut[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140]
        mut_base[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536] = mut[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536]
        mut_base[snes_to_pc(0x01EBF6) : snes_to_pc(0x01EBFE)] = mut[snes_to_pc(0x01EBF6) : snes_to_pc(0x01EBFE)]
        mut_base[snes_to_pc(0x01EC09) : snes_to_pc(0x01EC13)] = mut[snes_to_pc(0x01EC09) : snes_to_pc(0x01EC13)]
        mut_in.write_bytes(bytes(mut_base))

        _, _, shadow_td = _shadow_assemble(
            mut_in, rebuilt, rebuilt_sym, self.asar, self.z3ed
        )
        shadow_td.cleanup()
        after = rebuilt.read_bytes()

        self.assertEqual(after[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700], mut_base[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700])
        self.assertEqual(after[OOSX_EXITS_PC + 0x0200], 0x77)
        self.assertEqual(after[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300], mut_base[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300])
        self.assertEqual(after[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140], mut_base[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140])
        self.assertEqual(after[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536], mut_base[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536])
        self.assertEqual(struct.unpack_from("<H", after, snes_to_pc(0x01EBF6))[0], 0x0201)

        # 2b. Pre-OOSX base ROM with existing $5E:8000 entries preserves those entries on first OOSX build
        pre_oosx = bytearray(self.base_bytes)
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC + 4 * 2, 0x0021)
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x0444)
        pre_oosx[OW_ENT_EXT_PC + 0x200 + 4] = 0x89
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC, 0x0063)  # existing row 0 != 0/FFFF
        pre_in = tdir / "pre_in.sfc"
        rebuilt2 = tdir / "rebuilt2.sfc"
        pre_in.write_bytes(bytes(pre_oosx))
        _, _, shadow_td2 = _shadow_assemble(
            pre_in, rebuilt2, rebuilt_sym, self.asar, self.z3ed
        )
        shadow_td2.cleanup()
        after2 = rebuilt2.read_bytes()
        self.assertEqual(after2[OOSX_HEADER_PC : OOSX_HEADER_PC + 4], b"OOSX")
        self.assertEqual(struct.unpack_from("<H", after2, OW_ENT_EXT_PC + 4 * 2)[0], 0x0021)
        self.assertEqual(after2[OW_ENT_EXT_PC + 0x200 + 4], 0x89)

    def test_03_lakesnes_exit_0x55_and_cached_fallback(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        e = 0x55
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0000 + e * 2, 0x0129)
        rom[OOSX_EXITS_PC + 0x0200 + e] = 0x20
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0300 + e * 2, 0x0512)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0500 + e * 2, 0x0210)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0700 + e * 2, 0x0180)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0900 + e * 2, 0x0290)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0B00 + e * 2, 0x01A0)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0D00 + e * 2, 0x02A0)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0F00 + e * 2, 0x01C0)
        rom[OOSX_EXITS_PC + 0x1100 + e] = 0xFE
        rom[OOSX_EXITS_PC + 0x1200 + e] = 0x06
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x1300 + e * 2, 0x1234)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x1500 + e * 2, 0x5678)

        c = self._cpu(bytes(rom))
        try:
            # 1. Room $0129 matches Exit #0x55 and hits Overworld_LoadNewScreenProperties_pre ($02:E58A)
            c.clear_ram()
            c.word(0x7E00A0, 0x0129)
            c.put(0x7E0010, 0x07)
            stopped = c.run_until(0x02E4A3, {0x02E58A, 0x02E4CE}, m8=True, x8=True, db=0x00, push_ret16=0x6FFF)
            self.assertEqual(stopped, 0x02E58A)
            self.assertFalse(c.cpu.mf)  # M=16
            self.assertTrue(c.cpu.xf)   # X=8
            self.assertEqual(c.get16(0x7E008A), 0x0020)
            self.assertEqual(c.get16(0x7E040A), 0x0020)
            self.assertEqual(c.get16(0x7E0084), 0x0512)
            self.assertEqual(c.get16(0x7E00E6), 0x0210)
            self.assertEqual(c.get16(0x7E00E0), 0x0180)
            self.assertEqual(c.get16(0x7E0020), 0x0290)
            self.assertEqual(c.get16(0x7E0022), 0x01A0)
            self.assertEqual(c.get16(0x7E0618), 0x02A0)
            self.assertEqual(c.get16(0x7E061C), 0x01C0)
            self.assertEqual(c.get16(0x7E0624), 0xFFFE)
            self.assertEqual(c.get16(0x7E0626), 0x0002)
            self.assertEqual(c.get16(0x7E0628), 0x0006)
            self.assertEqual(c.get16(0x7E062A), 0xFFFA)
            self.assertEqual(c.get16(0x7E0696), 0x1234)
            self.assertEqual(c.get16(0x7E0698), 0x5678)
            self.assertEqual(c.cpu.sp, 0x01FC)  # RTS(2) + PHB(1) still on stack at $02:E58A (PLB pops PHB next)

            # 2. Room $0128 (Wayward NE House, no exit row) falls back to LoadCachedEntranceProperties
            c.clear_ram()
            c.word(0x7E00A0, 0x0128)
            c.put(0x7E0010, 0x07)
            stopped2 = c.run_until(0x02E4A3, {0x02E58A, 0x02E4CE}, m8=True, x8=True, db=0x00, push_ret16=0x6FFF)
            self.assertEqual(stopped2, 0x02E4CE)
            self.assertFalse(c.cpu.mf)
            self.assertTrue(c.cpu.xf)
            self.assertEqual(c.cpu.sp, 0x01FC)
        finally:
            c.close()

    def test_04_lakesnes_ow_entrance_0x85_and_row127(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        # Ext index #0x85 = 133 -> row 4 in $5E:8000
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 4 * 2, 0x0020)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x103C)
        rom[OW_ENT_EXT_PC + 0x200 + 4] = 0x87
        # Row 127 boundary ($FE offset, reached only via LDX.w #$0100)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 127 * 2, 0x0042)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 0x100 + 127 * 2, 0x05A0)
        rom[OW_ENT_EXT_PC + 0x200 + 127] = 0x9A

        c = self._cpu(bytes(rom))
        try:
            find_ent = self.labels["Oracle_FindEntrance"]
            for area, tile, exp_id in (
                (0x0020, 0x103C, 0x87),
                (0x0042, 0x05A0, 0x9A),
                (0x0063, 0x035C, 0x33),  # Windmill companion cell preserved
            ):
                c.clear_ram()
                c.word(0x7E040A, area)
                c.call(find_ent, a=0, x=0, y=tile, m8=False, x8=False, long_call=True)
                self.assertEqual(c.get(0x7E010E), exp_id, f"area=${area:02X} tile=${tile:04X}")
                self.assertEqual(c.get(0x7E0010), 0x0F)
        finally:
            c.close()

    def test_05_lakesnes_hole_0x15_and_houlihan_fallback(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        # Hole #0x15 -> Area $0025, Pos $0688, Entrance $88
        h = 0x15
        struct.pack_into("<H", rom, OOSX_HOLES_PC + h * 2, 0x0688)
        struct.pack_into("<H", rom, OOSX_HOLES_PC + 128 + h * 2, 0x0025)
        rom[OOSX_HOLES_PC + 256 + h] = 0x88

        c = self._cpu(bytes(rom))
        try:
            # Configure $0708..$070E and $20/$22 so Overworld_GetPitDestination ($1B:B860) computes $00 = $0688:
            # $00 = (((Y&$FFF8) - $0708) & $070A) << 3  +  (((X&$FFF8)>>3 - $070C) & $070E)
            # With $0708=0, $070A=$0FF8, $070C=0, $070E=$003F: Y=$00D0 ($00D0<<3=$0680), X=$0040 ($40>>3=$08) -> $0688
            c.clear_ram()
            c.word(0x7E040A, 0x0025)
            c.word(0x7E070A, 0x0FF8)
            c.word(0x7E070E, 0x003F)
            c.word(0x7E0020, 0x00D0)
            c.word(0x7E0022, 0x0040)
            c.call(0x1BB860, m8=True, x8=True, db=0x07, long_call=True)
            self.assertEqual(c.get(0x7E010E), 0x88)
            self.assertEqual(c.get(0x7E010F), 0x00)
            self.assertTrue(c.cpu.mf)
            self.assertTrue(c.cpu.xf)

            # Miss -> Chris Houlihan ($82) + clears Dark World flag $7EF3CA
            c.clear_ram()
            c.put(0x7EF3CA, 0x40)
            c.word(0x7E040A, 0x0025)
            c.word(0x7E070A, 0x0FF8)
            c.word(0x7E070E, 0x003F)
            c.word(0x7E0020, 0x0010)
            c.word(0x7E0022, 0x0010)
            c.call(0x1BB860, m8=True, x8=True, db=0x07, long_call=True)
            self.assertEqual(c.get(0x7E010E), 0x82)
            self.assertEqual(c.get(0x7EF3CA), 0x00)
        finally:
            c.close()

    def test_06_lakesnes_chest_170_and_shipc3(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        struct.pack_into("<HB", rom, OOSX_CHESTS_PC + 170 * 3, 0x0128, 0x4B)
        struct.pack_into("<H", rom, snes_to_pc(0x01EBF6), 0x0201)  # 171 * 3

        c = self._cpu(bytes(rom))
        try:
            # Open chest #170 in Room $0128 (small chest #0: A=$58, Y=0, X=0)
            c.clear_ram()
            c.word(0x7E00A0, 0x0128)
            c.word(0x7E06E0, 0x0128)  # chest object room word in room buffer
            c.add_rtl_stub(0x02B929, "Underworld_FlagRoomData_Quadrants")
            c.call(0x01EB66, a=0x0058, x=0x0000, y=0x0000, m8=True, x8=True, db=0x01, long_call=True)
            self.assertIn("Underworld_FlagRoomData_Quadrants", c.stub_hits)
            self.assertEqual(c.get(0x7E000C), 0x4B)
            self.assertEqual(c.get16(0x7E0402), 0x0100)  # RoomFlagMask[0] = $0100
            self.assertEqual(c.get16(0x7E0072), 0x0128)

            # Ship C3 Boss Key fallback still works with active chest length $0201
            c.clear_ram()
            c.word(0x7E00A0, 0x00C3)
            c.put(0x7EF44C, 0x01)  # ShipC3PlateFlags solved
            c.call(0x01EB66, a=0x0058, x=0x0000, y=0x0000, m8=True, x8=True, db=0x01, long_call=True)
            self.assertIn("Underworld_FlagRoomData_Quadrants", c.stub_hits)
            self.assertEqual(c.get(0x7E000C), 0x17)  # Piece of Heart (C3 teach reward; Big Key is the $A2 drop)
        finally:
            c.close()

    def test_07_lakesnes_dungeon_1c_1e_keys_sram_receipt_death_map_palace(self):
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            sram_keys_1c = self.labels["Oracle_KeysDungeon1C"]
            sram_keys_1e = self.labels["Oracle_KeysDungeon1E"]
            sram_games_1c = self.labels["Oracle_GamesDungeon1C"]
            sram_games_1e = self.labels["Oracle_GamesDungeon1E"]
            self.assertEqual((sram_keys_1c, sram_keys_1e, sram_games_1c, sram_games_1e), (0x7EF450, 0x7EF451, 0x7EF452, 0x7EF454))

            # 1. Small keys save/load for $1C and $1E with FishingRod ($7EF38A) & Bananas ($7EF38B) safe
            c.clear_ram()
            c.put(0x7EF38A, 0x5A)
            c.put(0x7EF38B, 0x7B)
            c.put(0x7EF36F, 0x04)
            c.put(0x7E040C, 0x1C)
            c.call(0x02A1C7, m8=True, x8=True, db=0x02, long_call=True)
            self.assertEqual(c.get(0x7EF450), 0x04)
            self.assertEqual(c.get(0x7EF38A), 0x5A)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # GameOver site ($09:F571) saves $1E cleanly and branches to $09:F588
            c.put(0x7EF36F, 0x02)
            c.put(0x7E040C, 0x1E)
            stopped_go = c.run_until(0x09F571, {0x09F588}, m8=True, x8=True, db=0x09)
            self.assertEqual(stopped_go, 0x09F588)
            self.assertEqual(c.get(0x7EF451), 0x02)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # Load sites $02:824D & $02:9B27 restore $1C -> A before RebuildHUD_Keys
            for site, end_pc in ((0x02824D, 0x028260), (0x029B27, 0x029B3A)):
                c.put(0x7EF36F, 0x00)
                c.put(0x7E040C, 0x1C)
                stopped_ld = c.run_until(site, {end_pc}, m8=True, x8=True, db=0x02)
                self.assertEqual(stopped_ld, end_pc)
                self.assertEqual(c.cpu.a & 0xFF, 0x04)

            # 2. Death counter SaveDeathCount ($00:F9DD) stores $1C/$1E into $7EF452/$7EF454
            c.put(0x7E040C, 0x1C)
            c.word(0x7EF403, 0x0007)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF403), 0x0000)

            c.put(0x7E040C, 0x1E)
            c.word(0x7EF403, 0x0009)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF454), 0x0009)
            self.assertEqual(c.get16(0x7EF403), 0x0000)

            # Out-of-dungeon $FF must not corrupt SRAM
            c.put(0x7E040C, 0xFF)
            c.word(0x7EF403, 0x0003)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF403), 0x0000)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF454), 0x0009)

            # 3. Full SRAM save ($00:894A) -> cold WRAM wipe -> reload ($0C:CFBB) preserves $1C/$1E
            c.put(0x7EF3E5, 0xAA)
            c.put(0x7EF3E6, 0x55)
            c.cart_sram[0x1FFE] = 0x00
            c.cart_sram[0x1FFF] = 0x00
            c.call(0x00894A, m8=True, x8=True, db=0x00, long_call=True)
            c.clear_ram()
            self.assertEqual(c.get(0x7EF450), 0x00)
            c.word(0x7E0000, 0x0000)
            c.add_rtl_stub(0x0CD00E, "CopySaveDone")
            c.call(0x0CCFBB, m8=True, x8=True, db=0x0C, long_call=True)
            self.assertEqual(c.get(0x7EF450), 0x04)
            self.assertEqual(c.get(0x7EF451), 0x02)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF454), 0x0009)
            self.assertEqual(c.get(0x7EF38A), 0x5A)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # 4. ItemReceiptMask helper ($09:86AE hook / OOSX_LoadItemReceiptMask)
            fn_mask = self.labels["Oracle_OOSX_LoadItemReceiptMask"]
            for dgn_id, exp_mask in ((0x00, 0x8000), (0x1C, 0x0002), (0x1E, 0x0001), (0xFF, 0x0000)):
                c.call(fn_mask, x=dgn_id, m8=True, x8=True, long_call=True)
                self.assertEqual(c.cpu.a & 0xFFFF, exp_mask, f"dgn=${dgn_id:02X}")
                self.assertFalse(c.cpu.mf)
                self.assertTrue(c.cpu.xf)

            # 5. CheckForTingleMaps blocks $1C, $1E, $FF (Z=1) and permits $00 (Z=0)
            fn_tingle = self.labels["Oracle_CheckForTingleMaps"]
            for dgn_id, expect_z in ((0x00, False), (0x1C, True), (0x1E, True), (0xFF, True)):
                c.put(0x7E040C, dgn_id)
                c.call(fn_tingle, m8=True, x8=True, db=0x02, long_call=True)
                self.assertEqual(bool(c.cpu.z), expect_z, f"CheckForTingleMaps dgn=${dgn_id:02X}")

            # 6. CheckPalaceItemPossession rejects $1C, $1E, $FF cleanly ($02=0, $03=0)
            fn_palace = self.labels["Oracle_CheckPalaceItemPossession"]
            for dgn_id in (0x1C, 0x1E, 0xFF):
                c.put(0x7E040C, dgn_id)
                c.put(0x7E0002, 0xAA)
                c.put(0x7E0003, 0xAA)
                c.call(fn_palace, m8=True, x8=True, db=(fn_palace >> 16), long_call=False)
                self.assertEqual((c.get(0x7E0002), c.get(0x7E0003)), (0, 0), f"palace dgn=${dgn_id:02X}")
        finally:
            c.close()


class ShadowAssembleHelperTests(unittest.TestCase):
    @staticmethod
    def _make_fake_rom(path: Path, *, revision: int | None) -> None:
        buf = bytearray(_NATIVE_OW_DIR_PC + 0x20)
        if revision is not None:
            buf[_NATIVE_OW_DIR_PC : _NATIVE_OW_DIR_PC + 8] = _NATIVE_OW_MAGIC
            struct.pack_into("<H", buf, _NATIVE_OW_DIR_PC + 8, revision)
        path.write_bytes(buf)

    @staticmethod
    def _make_fake_bundle(bundle: Path) -> Path:
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / "assets").mkdir(exist_ok=True)
        (bundle / "project").mkdir(exist_ok=True)
        (bundle / "manifest.json").write_text("{}\n", encoding="utf-8")
        py = bundle / "project.yaze"
        py.write_text(
            "[files]\n"
            "rom_filename=rom\n"
            "code_folder=compiler-source\n"
            "custom_objects_folder=compiler-source/Dungeons/Objects/Data\n"
            "[rom]\n"
            "expected_hash=0000000000000000000000000000000000000000\n"
            "[feature_flags]\n"
            "experimental_page_tile16=true\n"
            "[graphics_sheets]\n"
            "source_spec=Data/graphics/source_sprite_sheets.json\n"
            "source_spec_sha1=0000000000000000000000000000000000000000\n",
            encoding="utf-8",
        )
        return py

    def test_detect_native_ow_revision_rev5_rev4_and_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rev5 = tdir / "rev5.sfc"
            rev4 = tdir / "rev4.sfc"
            legacy = tdir / "legacy.sfc"
            short = tdir / "short.sfc"
            self._make_fake_rom(rev5, revision=5)
            self._make_fake_rom(rev4, revision=4)
            self._make_fake_rom(legacy, revision=None)
            short.write_bytes(b"\x00" * 64)
            self.assertEqual(_detect_native_ow_revision(rev5), 5)
            self.assertEqual(_detect_native_ow_revision(rev4), 4)
            self.assertEqual(_detect_native_ow_revision(legacy), 0)
            self.assertEqual(_detect_native_ow_revision(short), 0)

    def test_shadow_assemble_rev5_passes_experimental_flag_and_project_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_rom = tdir / "rev5_base.sfc"
            out_rom = tdir / "out.sfc"
            out_sym = tdir / "out.sym"
            self._make_fake_rom(base_rom, revision=5)
            bundle = tdir / "Oracle.yazeproj"
            orig_py = self._make_fake_bundle(bundle)
            orig_py_text = orig_py.read_text(encoding="utf-8")

            recorded: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                argv = [str(c) for c in cmd]
                recorded.append(argv)
                if any("lyra_native_loaders.py" in a for a in argv) and "--constants" in argv:
                    cache_dir = Path(argv[argv.index("--build-cache") + 1])
                    (cache_dir / "special_overworld_native_source.json").write_text(
                        "{}\n", encoding="utf-8"
                    )
                return subprocess.CompletedProcess(argv, 0, stdout="ok\n", stderr="")

            with mock.patch.object(subprocess, "run", side_effect=fake_run):
                stdout, shadow, td_obj = _shadow_assemble(
                    base_rom,
                    out_rom,
                    out_sym,
                    "/fake/asar",
                    "/fake/z3ed",
                    bundle_dir=bundle,
                )
                try:
                    self.assertEqual(stdout, "ok\n")
                    lyra_calls = [
                        c for c in recorded if any("lyra_native_loaders.py" in a for a in c)
                    ]
                    self.assertEqual(len(lyra_calls), 3)
                    for call in lyra_calls:
                        self.assertIn("--experimental-page-tile16", call)
                        self.assertIn("--project-context", call)
                        ctx_path = Path(call[call.index("--project-context") + 1])
                        self.assertNotEqual(ctx_path.resolve(), orig_py.resolve())
                        self.assertTrue(ctx_path.is_file())
                        ctx_txt = ctx_path.read_text(encoding="utf-8")
                        want_sha1 = hashlib.sha1(base_rom.read_bytes()).hexdigest()
                        self.assertIn(f"expected_hash={want_sha1}", ctx_txt)
                        self.assertIn(f"code_folder={ROOT.resolve()}", ctx_txt)
                    self.assertEqual(orig_py.read_text(encoding="utf-8"), orig_py_text)
                    night_dst = shadow / "Data" / "overworld" / "sprite_sets_night_p2_vram.asm"
                    self.assertFalse(night_dst.is_symlink())
                finally:
                    td_obj.cleanup()

    def test_shadow_assemble_non_rev5_omits_experimental_flag(self) -> None:
        for rev in (4, None):
            with tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                base_rom = tdir / "base.sfc"
                out_rom = tdir / "out.sfc"
                out_sym = tdir / "out.sym"
                self._make_fake_rom(base_rom, revision=rev)
                recorded: list[list[str]] = []

                def fake_run(cmd, **kwargs):
                    argv = [str(c) for c in cmd]
                    recorded.append(argv)
                    if rev == 4 and any("lyra_native_loaders.py" in a for a in argv) and "--constants" in argv:
                        cache_dir = Path(argv[argv.index("--build-cache") + 1])
                        (cache_dir / "special_overworld_native_source.json").write_text(
                            "{}\n", encoding="utf-8"
                        )
                    return subprocess.CompletedProcess(argv, 0, stdout="ok\n", stderr="")

                with mock.patch.object(subprocess, "run", side_effect=fake_run):
                    _, _, td_obj = _shadow_assemble(
                        base_rom, out_rom, out_sym, "/fake/asar", "/fake/z3ed"
                    )
                    td_obj.cleanup()

                lyra_calls = [c for c in recorded if any("lyra_native_loaders.py" in a for a in c)]
                self.assertEqual(len(lyra_calls), 3 if rev == 4 else 2)
                for call in lyra_calls:
                    self.assertNotIn("--experimental-page-tile16", call)
                    self.assertNotIn("--project-context", call)

    def test_project_admits_page_tile16_matches_yaze_build_spellings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            py = Path(tmp) / "project.yaze"
            cases = {
                "experimental_page_tile16=true\n": True,
                "experimental_page_tile16=1\n": True,
                "experimental_page_tile16=yes\n": True,
                "experimental_page_tile16=false\n": False,
                "experimental_page_tile16=True\n": False,
                "experimental_page_tile16=\n": False,
                "": False,
            }
            for line, want in cases.items():
                with self.subTest(line=line):
                    py.write_text("[files]\nrom_filename=rom\n[feature_flags]\n" + line, encoding="utf-8")
                    self.assertIs(_project_admits_page_tile16(py), want)

    def test_shadow_assemble_rev5_refuses_project_without_page_tile16_flag(self) -> None:
        for explicit in (False, True):
            with self.subTest(explicit_project_context=explicit), tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                base_rom = tdir / "rev5_base.sfc"
                self._make_fake_rom(base_rom, revision=5)
                bundle = tdir / "Oracle.yazeproj"
                orig_py = self._make_fake_bundle(bundle)
                orig_py.write_text(
                    orig_py.read_text(encoding="utf-8").replace(
                        "experimental_page_tile16=true", "experimental_page_tile16=false"
                    ),
                    encoding="utf-8",
                )
                recorded: list[list[str]] = []

                def fake_run(cmd, **kwargs):
                    recorded.append([str(c) for c in cmd])
                    return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

                kwargs = {"project_context": orig_py} if explicit else {"bundle_dir": bundle}
                with mock.patch.object(subprocess, "run", side_effect=fake_run):
                    with self.assertRaises(RuntimeError) as ctx:
                        _shadow_assemble(
                            base_rom, tdir / "out.sfc", tdir / "out.sym",
                            "/fake/asar", "/fake/z3ed", **kwargs,
                        )
                self.assertIn("experimental_page_tile16", str(ctx.exception))
                self.assertEqual(
                    [c for c in recorded if any("lyra_native_loaders.py" in a for a in c)], []
                )

    def test_rev5_native_args_binds_code_folder_and_skips_non_rev5(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rev4 = tdir / "rev4.sfc"
            self._make_fake_rom(rev4, revision=4)
            self.assertEqual(_rev5_native_args(rev4, tdir / "unused"), (rev4, []))
            self.assertFalse((tdir / "unused").exists())

            rev5 = tdir / "rev5.sfc"
            self._make_fake_rom(rev5, revision=5)
            bundle = tdir / "Oracle.yazeproj"
            self._make_fake_bundle(bundle)
            code = tdir / "clone"
            code.mkdir()
            lyra_rom, args = _rev5_native_args(
                rev5, tdir / "ctx", bundle_dir=bundle, code_folder=code
            )
            self.assertEqual(lyra_rom, tdir / "ctx" / "rom")
            self.assertEqual(args[:2], ["--experimental-page-tile16", "--project-context"])
            ctx_txt = Path(args[2]).read_text(encoding="utf-8")
            self.assertIn(f"code_folder={code.resolve()}", ctx_txt)

    def test_shadow_assemble_rev5_without_bundle_skips_with_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_rom = tdir / "rev5_base.sfc"
            self._make_fake_rom(base_rom, revision=5)
            missing_bundle = tdir / "missing.yazeproj"
            with mock.patch.dict(os.environ, {"OOS_PROJECT_BUNDLE": "", "YAZE_PROJECT_FILE": ""}):
                with mock.patch.object(sys.modules[__name__], "DEFAULT_YAZE_BUNDLE", missing_bundle):
                    with self.assertRaises(unittest.SkipTest) as ctx:
                        _shadow_assemble(
                            base_rom, tdir / "out.sfc", tdir / "out.sym", "/fake/asar", "/fake/z3ed"
                        )
            msg = str(ctx.exception)
            self.assertIn("OOS_PROJECT_BUNDLE", msg)
            self.assertIn("OOS_TEST_ROM", msg)

    def test_resolve_prebuilt_rom_and_sym_matrix(self) -> None:
        self.assertIsNone(_resolve_prebuilt_rom_and_sym({}))
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rom = tdir / "cart.sfc"
            sym = tdir / "cart.sym"
            rom.write_bytes(b"\x00")
            with self.assertRaises(unittest.SkipTest):
                _resolve_prebuilt_rom_and_sym({"OOS_TEST_ROM": str(rom)})
            sym.write_text("[labels]\n", encoding="utf-8")
            self.assertEqual(_resolve_prebuilt_rom_and_sym({"OOS_TEST_ROM": str(rom)}), (rom, sym))
            self.assertEqual(
                _resolve_prebuilt_rom_and_sym({"OOS_TEST_ROM": str(rom), "OOS_TEST_SYM": str(sym)}),
                (rom, sym),
            )
            self.assertEqual(
                _resolve_prebuilt_rom_and_sym(
                    {"OOS_COMPILED_ROM": str(rom), "OOS_COMPILED_SYM": str(sym)},
                    extra_rom_vars=("OOS_COMPILED_ROM",),
                    extra_sym_vars=("OOS_COMPILED_SYM",),
                ),
                (rom, sym),
            )
            with self.assertRaises(FileNotFoundError):
                _resolve_prebuilt_rom_and_sym({"OOS_TEST_ROM": str(tdir / "missing.sfc")})

    def test_normalize_sym_source_files_strips_shadow_and_external_roots(self) -> None:
        raw = (
            "[labels]\n"
            "00:8000 Reset\n"
            "[source files]\n"
            "0000 11111111 /private/var/folders/aa/bb/T/oos-oosx-shadow-1/src/Core/message.asm\n"
            "0001 22222222 /private/var/folders/aa/bb/T/oos-oosx-shadow-1/src/.cache/special_overworld_native_data.asm\n"
            "[addr-to-line mapping]\n"
            "2b:8000 0000:0001\n"
        )
        expected = (
            "[labels]\n"
            "00:8000 Reset\n"
            "[source files]\n"
            "0000 11111111 Core/message.asm\n"
            "0001 22222222 .cache/special_overworld_native_data.asm\n"
            "[addr-to-line mapping]\n"
            "2b:8000 0000:0001\n"
        )
        self.assertEqual(_normalize_sym_source_files(raw, ROOT), expected)
        self.assertEqual(_normalize_sym_source_files(expected, ROOT), expected)

    def test_find_z3ed_for_shadow_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            env_z3ed = tdir / "env_z3ed"
            locator_z3ed = tdir / "channel_z3ed"
            arg_z3ed = tdir / "arg_z3ed"
            path_z3ed = tdir / "path_z3ed"
            for p in (env_z3ed, locator_z3ed, arg_z3ed, path_z3ed):
                p.write_text("#!/bin/sh\n", encoding="utf-8")

            ok_proc = subprocess.CompletedProcess(
                ["python3", "oracle_render.py", "which"],
                0,
                stdout=f"{locator_z3ed}\n",
                stderr="",
            )
            with mock.patch.object(subprocess, "run", return_value=ok_proc) as run_mock:
                with mock.patch.object(pb1, "find_z3ed", return_value=str(path_z3ed)):
                    self.assertEqual(_find_z3ed_for_shadow(env={}), str(locator_z3ed))
                    self.assertEqual(
                        _find_z3ed_for_shadow(str(arg_z3ed), env={}),
                        str(locator_z3ed),
                    )
                    self.assertEqual(run_mock.call_count, 2)

            with mock.patch.object(
                subprocess, "run", side_effect=AssertionError("locator should not run")
            ):
                with mock.patch.object(pb1, "find_z3ed", return_value=str(path_z3ed)):
                    self.assertEqual(
                        _find_z3ed_for_shadow(
                            str(arg_z3ed), env={"OOS_Z3ED_BIN": str(env_z3ed)}
                        ),
                        str(env_z3ed),
                    )

            fail_proc = subprocess.CompletedProcess(
                ["python3", "oracle_render.py", "which"], 1, stdout="", stderr="no channel"
            )
            with mock.patch.object(subprocess, "run", return_value=fail_proc):
                with mock.patch.object(pb1, "find_z3ed", return_value=str(path_z3ed)):
                    self.assertEqual(
                        _find_z3ed_for_shadow(str(arg_z3ed), env={}),
                        str(arg_z3ed),
                    )
                    self.assertEqual(_find_z3ed_for_shadow(env={}), str(path_z3ed))

    def test_stage_rev5_project_context_handles_readonly_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            base_rom = tdir / "rev5_base.sfc"
            self._make_fake_rom(base_rom, revision=5)
            bundle = tdir / "Oracle.yazeproj"
            orig_py = self._make_fake_bundle(bundle)
            nested_dir = bundle / "assets" / "nested"
            nested_dir.mkdir(parents=True, exist_ok=True)
            nested_file = nested_dir / "sheet.bin"
            nested_file.write_bytes(b"\x01\x02\x03\x04")
            orig_py_text = orig_py.read_text(encoding="utf-8")

            ro_files = [base_rom, orig_py, bundle / "manifest.json", nested_file]
            ro_dirs = [nested_dir, bundle / "assets", bundle / "project", bundle]
            for f in ro_files:
                f.chmod(0o444)
            for d in ro_dirs:
                d.chmod(0o555)
            try:
                ctx_dir = tdir / "project_ctx"
                rom_copy, ctx_py = _stage_rev5_project_context(bundle, base_rom, ctx_dir)
                self.assertTrue(ctx_py.is_file())
                self.assertTrue(os.access(ctx_py, os.W_OK))
                self.assertTrue(os.access(rom_copy, os.W_OK))
                want_sha1 = hashlib.sha1(base_rom.read_bytes()).hexdigest()
                ctx_txt = ctx_py.read_text(encoding="utf-8")
                self.assertIn(f"expected_hash={want_sha1}", ctx_txt)
                self.assertIn(f"code_folder={ROOT.resolve()}", ctx_txt)
                self.assertEqual(orig_py.read_text(encoding="utf-8"), orig_py_text)
                shutil.rmtree(ctx_dir)
                self.assertFalse(ctx_dir.exists())
            finally:
                for d in reversed(ro_dirs):
                    d.chmod(0o755)
                for f in ro_files:
                    f.chmod(0o644)


if __name__ == "__main__":
    unittest.main()
