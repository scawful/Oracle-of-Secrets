#!/usr/bin/env python3
"""Shrink-only gate: no NEW Python ROM/map/room binary writers.

scawful 2026-12-01 hard rule (AFS memory/agent_rules.md §3, "NO New Python
ROM/Map/Room Stagers"): agents must not add Python scripts that write ROM
images or room/map binaries. Authoring goes through yaze / z3ed. The Python
writers that still exist are frozen legacy debt, listed one by one in
Data/qa/python_rom_writer_allowlist.json with a reason and a z3ed port target.

The check statically scans tracked *.py files (tests excluded: they write
throwaway fixtures in temp dirs) for write sinks whose target or payload is a
ROM image or a room/map binary:

  * open(path, "wb" / "r+b" / "ab" / ...) and Path.open(...) in binary write mode
  * Path.write_bytes(...)
  * mmap.mmap(...) without ACCESS_READ
  * shutil.copy / copy2 / copyfile / move, os.replace / rename / link onto a ROM path

A sink counts when the path expression, the payload, the names they come from
(up to four levels of assignment and argparse --help lookup) or the writes in
the `with open(...) as f:` body mention a ROM token (`rom`, `.sfc`, `.smc`,
`yazeproj`, `Roms/`) or a room/map `.bin`. It also counts when, in a module
that names a ROM image or takes --rom, the payload is a bytearray(...) buffer
(the read-patch-write idiom). Targets that visibly end in a non-ROM suffix
(.png, .json, .4bpp, .srm, ...) never count.

This is a static heuristic, not a proof: reviewers still apply the rule.

It fails when:
  1. a file writes and is not on the allowlist (a new writer), or
  2. an allowlisted file no longer exists or no longer writes (stale entry:
     trim the list), or
  3. the allowlist is malformed (missing reason / port target, duplicates).

The list only shrinks. Never add an entry to make this pass: port the work to
z3ed / yaze instead.

Usage:
  python3 Scripts/Build/check_python_rom_writers.py            # all tracked files
  python3 Scripts/Build/check_python_rom_writers.py --paths a.py b.py
  python3 Scripts/Build/check_python_rom_writers.py --list     # print detected writers
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST_REL = "Data/qa/python_rom_writer_allowlist.json"

# Test code writes fixture ROMs into temp dirs; it is not authoring.
TEST_PATH_RE = re.compile(r"(^|/)(tests?|Tests)/|(^|/)test_[^/]*\.py$|_test\.py$")

ROM_TOKEN_RE = re.compile(
    r"\.sfc\b|\.smc\b|yazeproj|Roms/|(?<![A-Za-z])roms?(?![a-z])",
    re.IGNORECASE,
)
MAP_BIN_RE = re.compile(
    r"(room|map|tile16|tile32)\w*[^\n]{0,80}?\.bin\b",
    re.IGNORECASE,
)
# A target whose path visibly ends in one of these is not a ROM image.
NON_ROM_SUFFIX_RE = re.compile(
    r"\.(lz2|pal|png|gif|bmp|[1-8]bpp|srm|sav|state|mss|log|json|jsonl|txt|md|asm|"
    r"mlb|sym|cdl|yaze|lssf|wav|spc|mp4|mov|bps|ips|zip|csv|html)\b",
    re.IGNORECASE,
)
ROM_SUFFIX_RE = re.compile(r"\.(sfc|smc)\b|yazeproj/rom\b", re.IGNORECASE)
WRITE_MODE_CHARS = set("wax+")
COPY_FUNCS = {"copy", "copy2", "copyfile", "move"}


@dataclass(frozen=True)
class Sink:
    kind: str
    line: int


def _is_rom_text(text: str) -> bool:
    return bool(ROM_TOKEN_RE.search(text) or MAP_BIN_RE.search(text))


def _unparse(node: ast.AST | None) -> str:
    if node is None:
        return ""
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive for odd nodes
        return ""


def _is_non_rom_target(target_text: str) -> bool:
    return bool(NON_ROM_SUFFIX_RE.search(target_text)) and not ROM_SUFFIX_RE.search(target_text)


def _data_tokens(expr: ast.AST) -> tuple[list[str], set[str]]:
    """(tokens, names) of an expression, skipping the names of called functions."""
    callee_names: set[int] = set()
    for node in ast.walk(expr):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                callee_names.add(id(func))
            elif isinstance(func, ast.Attribute):
                callee_names.add(id(func))  # the method name, not its receiver
    tokens: list[str] = []
    names: set[str] = set()
    for node in ast.walk(expr):
        if id(node) in callee_names:
            if isinstance(node, ast.Attribute):
                continue
            continue
        if isinstance(node, ast.Name):
            tokens.append(node.id)
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            tokens.append(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            tokens.append(node.value)
        elif isinstance(node, ast.arg):
            tokens.append(node.arg)
    return tokens, names


def _names(node: ast.AST | None) -> set[str]:
    if node is None:
        return set()
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


class _Scanner:
    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self.parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent
        self._assign_cache: dict[ast.AST, dict[str, list[ast.AST]]] = {}
        self._cli_cache: dict[str, str] | None = None
        self.rom_context = self._has_rom_context()

    def _has_rom_context(self) -> bool:
        """The module names a ROM image (.sfc/.smc/yazeproj/Roms/) or takes --rom."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if ROM_SUFFIX_RE.search(node.value) or "Roms/" in node.value or node.value in {"--rom", "--base-rom", "--input-rom", "--out-rom"}:
                    return True
        return False

    def _patched_buffer(self, call: ast.Call, exprs: list[ast.AST]) -> bool:
        """A payload that is (or derives from) a bytearray(...) buffer: the ROM-patch idiom."""
        scope = self._scope(call)
        local = self._assignments(scope)
        module = self._assignments(self.tree) if scope is not self.tree else {}
        seen: set[str] = set()
        frontier = list(exprs)
        for _depth in range(4):
            nxt: list[ast.AST] = []
            for expr in frontier:
                for node in ast.walk(expr):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "bytearray":
                        return True
                _tokens, names = _data_tokens(expr)
                for name in names - seen:
                    seen.add(name)
                    nxt.extend(local.get(name, []) + module.get(name, []))
            frontier = nxt
        return False

    def _scope(self, node: ast.AST) -> ast.AST:
        cur = node
        while cur in self.parents:
            cur = self.parents[cur]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return cur
        return self.tree

    def _assignments(self, scope: ast.AST) -> dict[str, list[ast.AST]]:
        cached = self._assign_cache.get(scope)
        if cached is not None:
            return cached
        out: dict[str, list[ast.AST]] = {}
        body_nodes = ast.walk(scope) if scope is not self.tree else iter(self.tree.body)
        for node in body_nodes:
            targets: list[ast.AST] = []
            value: ast.AST | None = None
            if isinstance(node, ast.Assign):
                targets, value = list(node.targets), node.value
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
                targets, value = [node.target], node.value
            elif isinstance(node, ast.NamedExpr):
                targets, value = [node.target], node.value
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
                    # Parameter names (e.g. rom_path) are evidence in themselves.
                    out.setdefault(arg.arg, []).append(ast.Constant(arg.arg))
                continue
            for target in targets:
                for name in _names(target):
                    if value is not None:
                        out.setdefault(name, []).append(value)
        self._assign_cache[scope] = out
        return out

    def _cli_options(self) -> dict[str, str]:
        """Map argparse dest -> source of its add_argument(...) call (incl. help)."""
        if self._cli_cache is not None:
            return self._cli_cache
        out: dict[str, str] = {}
        for node in ast.walk(self.tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"
            ):
                continue
            dest = None
            for kw in node.keywords:
                if kw.arg == "dest" and isinstance(kw.value, ast.Constant):
                    dest = str(kw.value.value)
            flags = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if dest is None and flags:
                longs = [f for f in flags if f.startswith("--")]
                dest = (longs[0] if longs else flags[0]).lstrip("-").replace("-", "_")
            if dest:
                out[dest] = out.get(dest, "") + "\n" + _unparse(node)
        self._cli_cache = out
        return out

    def _target_text(self, call: ast.Call, target: ast.AST | None) -> str:
        """The target path as written plus one level of assignment (no CLI help)."""
        # p.with_name("x.state") / p.with_suffix(".json"): the argument decides the file type.
        if (
            isinstance(target, ast.Call)
            and isinstance(target.func, ast.Attribute)
            and target.func.attr in {"with_name", "with_suffix"}
            and target.args
        ):
            target = target.args[0]
        return self._evidence(call, [target], depth=2, with_cli=False)

    def _evidence(
        self,
        call: ast.Call,
        exprs: list[ast.AST | None],
        depth: int = 4,
        with_cli: bool = True,
    ) -> str:
        """Tokens of the expressions plus what their names / args.* resolve to.

        Called function names (encode_rom_blocks(...)) are not evidence: only
        data names, attributes and string constants are.
        """
        scope = self._scope(call)
        local = self._assignments(scope)
        module = self._assignments(self.tree) if scope is not self.tree else {}
        cli = self._cli_options() if with_cli else {}
        parts: list[str] = []
        seen: set[str] = set()
        frontier = [e for e in exprs if e is not None]
        for _depth in range(depth):
            nxt: list[ast.AST] = []
            for expr in frontier:
                tokens, names = _data_tokens(expr)
                parts.extend(tokens)
                for node in ast.walk(expr):
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                        key = f"{node.value.id}.{node.attr}"
                        if key not in seen and node.attr in cli:
                            seen.add(key)
                            parts.append(cli[node.attr])
                for name in names:
                    if name in seen:
                        continue
                    seen.add(name)
                    nxt.extend(local.get(name, []) + module.get(name, []))
            frontier = nxt
            if not frontier:
                break
        return "\n".join(parts)

    def _with_body_writes(self, call: ast.Call) -> list[ast.AST]:
        """For `with open(...) as f:` return payloads of f.write(...) calls."""
        item = self.parents.get(call)
        if not isinstance(item, ast.withitem) or not isinstance(item.optional_vars, ast.Name):
            return []
        handle = item.optional_vars.id
        with_node = self.parents.get(item)
        if not isinstance(with_node, (ast.With, ast.AsyncWith)):
            return []
        payloads: list[ast.AST] = []
        for node in ast.walk(with_node):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"write", "writelines"}
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == handle
            ):
                payloads.extend(node.args)
        return payloads

    @staticmethod
    def _open_mode(call: ast.Call) -> str | None:
        func = call.func
        is_builtin = isinstance(func, ast.Name) or (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in {"io", "builtins", "codecs"}
        )
        positional = call.args[1:] if is_builtin else call.args
        mode_node: ast.AST | None = positional[0] if positional else None
        for kw in call.keywords:
            if kw.arg == "mode":
                mode_node = kw.value
        if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
            return mode_node.value
        return None

    def sinks(self) -> list[Sink]:
        found: list[Sink] = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            receiver = func.value if isinstance(func, ast.Attribute) else None
            if name == "open":
                if isinstance(func, ast.Attribute) and isinstance(receiver, ast.Name) and receiver.id == "os":
                    continue  # os.open flags are ints; not used for ROM writes here
                mode = self._open_mode(node)
                if not mode or "b" not in mode or not (set(mode) & WRITE_MODE_CHARS):
                    continue
                path_expr = node.args[0] if (isinstance(func, ast.Name) and node.args) else receiver
                if _is_non_rom_target(self._target_text(node, path_expr)):
                    continue
                payloads = self._with_body_writes(node)
                exprs = [path_expr, *payloads]
                if _is_rom_text(self._evidence(node, exprs)) or (
                    self.rom_context and self._patched_buffer(node, payloads)
                ):
                    found.append(Sink("open", node.lineno))
            elif name == "write_bytes" and receiver is not None:
                if _is_non_rom_target(self._target_text(node, receiver)):
                    continue
                if _is_rom_text(self._evidence(node, [receiver, *node.args])) or (
                    self.rom_context and self._patched_buffer(node, list(node.args))
                ):
                    found.append(Sink("write_bytes", node.lineno))
            elif name == "mmap":
                if "ACCESS_READ" in _unparse(node):
                    continue
                if _is_rom_text(self._evidence(node, list(node.args))):
                    found.append(Sink("mmap", node.lineno))
            elif (
                (name in COPY_FUNCS and isinstance(receiver, ast.Name) and receiver.id == "shutil")
                or (name in {"replace", "rename", "link"} and isinstance(receiver, ast.Name) and receiver.id == "os")
            ) and len(node.args) >= 2:
                # Only the destination matters: copying / renaming a ROM *onto* a ROM path.
                if _is_non_rom_target(self._target_text(node, node.args[1])):
                    continue
                is_copy = receiver.id == "shutil"
                # os.replace/rename usually swaps a temp file into place: judge the
                # destination path alone (no CLI help text, which often says "ROM").
                dest_text = (
                    self._evidence(node, [node.args[1]])
                    if is_copy
                    else self._target_text(node, node.args[1])
                )
                if _is_rom_text(dest_text):
                    found.append(Sink("copy" if is_copy else "replace", node.lineno))
        return sorted(found, key=lambda s: s.line)


def scan_source(source: str, filename: str = "<src>") -> list[Sink]:
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []
    return _Scanner(tree).sinks()


def is_scanned_path(rel: str) -> bool:
    return rel.endswith(".py") and not TEST_PATH_RE.search(rel)


def tracked_python(root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0 or Path(proc.stdout.strip()).resolve() != root.resolve():
        # A pre-commit index snapshot (git checkout-index) is a plain folder.
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py") if p.is_file())
    out = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z", "--", "*.py"])
    return sorted(p for p in out.decode("utf-8", "replace").split("\0") if p)


def load_allowlist(root: Path) -> tuple[dict[str, dict], list[str]]:
    path = root / ALLOWLIST_REL
    errors: list[str] = []
    if not path.is_file():
        return {}, []  # no list: every writer is new
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [f"{ALLOWLIST_REL}: invalid JSON: {exc}"]
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return {}, [f"{ALLOWLIST_REL}: expected an object with an 'entries' list"]
    out: dict[str, dict] = {}
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            errors.append(f"{ALLOWLIST_REL}: entry {idx} has no 'path'")
            continue
        rel = entry["path"]
        if rel in out:
            errors.append(f"{ALLOWLIST_REL}: duplicate entry {rel}")
        for key in ("reason", "port_target"):
            if not str(entry.get(key, "")).strip():
                errors.append(f"{ALLOWLIST_REL}: {rel} needs a non-empty '{key}'")
        out[rel] = entry
    return out, errors


def check(root: Path, paths: list[str] | None = None) -> tuple[list[str], dict[str, list[Sink]]]:
    """Return (errors, writers). `paths=None` scans every tracked file."""
    root = root.resolve()
    allow, errors = load_allowlist(root)
    full = paths is None
    candidates = tracked_python(root) if full else sorted({p.replace("\\", "/").removeprefix("./") for p in paths})

    writers: dict[str, list[Sink]] = {}
    for rel in candidates:
        if not is_scanned_path(rel):
            continue
        target = root / rel
        if not target.is_file():
            continue
        sinks = scan_source(target.read_text(encoding="utf-8", errors="replace"), rel)
        if sinks:
            writers[rel] = sinks

    for rel, sinks in writers.items():
        if rel not in allow:
            lines = ", ".join(f"{s.kind}@L{s.line}" for s in sinks)
            errors.append(
                f"NEW Python ROM/map/room writer: {rel} ({lines}). Python stagers are banned "
                "(agent_rules.md §3); author through yaze / z3ed instead."
            )

    stale_scope = allow.keys() if full else [p for p in allow if p in set(candidates)]
    for rel in sorted(stale_scope):
        if not (root / rel).is_file():
            errors.append(f"STALE allowlist entry: {rel} no longer exists; remove it from {ALLOWLIST_REL}")
        elif rel not in writers:
            errors.append(f"STALE allowlist entry: {rel} no longer writes ROM/map data; remove it from {ALLOWLIST_REL}")
    return errors, writers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--paths", nargs="*", help="Check only these repo-relative files")
    parser.add_argument("--list", action="store_true", help="Print detected writers and exit 0")
    args = parser.parse_args(argv)

    paths = None
    if args.paths is not None:
        paths = list(args.paths)
        if ALLOWLIST_REL in paths:
            paths = None  # an allowlist edit is checked against the whole tree
    errors, writers = check(args.root, paths)
    if args.list:
        for rel, sinks in sorted(writers.items()):
            print(f"{rel}\t{' '.join(f'{s.kind}@L{s.line}' for s in sinks)}")
        return 0
    if errors:
        for err in errors:
            print(f"[python-rom-writers FAIL] {err}", file=sys.stderr)
        return 1
    scope = "all tracked files" if paths is None else f"{len(paths)} path(s)"
    print(f"[python-rom-writers ok] {len(writers)} legacy writer(s) found, all allowlisted; scanned {scope}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
