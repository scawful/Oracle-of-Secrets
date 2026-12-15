#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 tests for the OOSI declarative extended receipt system ($4C..$7F).

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
SCRIPTS_BUILD_DIR = ROOT / "Scripts" / "Build"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(SCRIPTS_BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_BUILD_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from check_org_overlap import extract_slices as _extract_org_slices  # noqa: E402
import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


BANK2B_FREE_RE = re.compile(r"Bank2B Free Space:\s*(-?\d+)\s*bytes")
RECEIPT_BANK2B_RE = re.compile(r"\$2B\s+(-?\d+)\s+B\b")
BANK2B_MIN_FREE_BYTES = BANK2B_FREE_FLOOR
BANK2B_STREAM_START_PC = snes_to_pc(0x2B8000)
BANK2B_STREAM_LIMIT_PC = snes_to_pc(0x2BE000)
_SYM_SOURCE_ANCHORS = (
    "/Oracle_main.asm",
    "/Core/message.asm",
    "/Items/all_items.asm",
    "/Core/ram.asm",
)
_SYM_SOURCE_LINE_RE = re.compile(r"^([0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+)(.+)$")


def _resolve_rom_and_sym(
    env: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """Resolve compiled OOS_TEST_ROM / OOS_TEST_SYM; skip with reason when unset."""
    active_env = os.environ if env is None else env
    raw_rom = (active_env.get("OOS_TEST_ROM") or "").strip()
    raw_sym = (active_env.get("OOS_TEST_SYM") or "").strip()

    if not raw_rom and not raw_sym:
        raise unittest.SkipTest(
            "OOS_TEST_ROM and OOS_TEST_SYM are not set; point them to a compiled "
            "Oracle ROM and matching WLA .sym to run extended receipt tests"
        )

    if raw_rom:
        rom_path = Path(raw_rom)
        if not rom_path.is_file():
            raise FileNotFoundError(f"OOS_TEST_ROM does not exist: {rom_path}")
        if raw_sym:
            sym_path = Path(raw_sym)
            if not sym_path.is_file():
                raise FileNotFoundError(f"OOS_TEST_SYM does not exist: {sym_path}")
            return rom_path, sym_path
        sibling_sym = rom_path.with_suffix(".sym")
        if sibling_sym.is_file():
            return rom_path, sibling_sym
        raise unittest.SkipTest(
            f"OOS_TEST_SYM is not set and no sibling .sym exists next to "
            f"OOS_TEST_ROM ({rom_path}); compiled extended receipt tests require "
            "a built ROM and matching WLA .sym"
        )

    sym_path = Path(raw_sym)
    if not sym_path.is_file():
        raise FileNotFoundError(f"OOS_TEST_SYM does not exist: {sym_path}")
    sibling_rom = sym_path.with_suffix(".sfc")
    if sibling_rom.is_file():
        return sibling_rom, sym_path
    raise unittest.SkipTest(
        f"OOS_TEST_ROM is not set and no sibling .sfc exists next to "
        f"OOS_TEST_SYM ({sym_path}); compiled extended receipt tests require "
        "a built ROM and matching WLA .sym"
    )


def _normalize_sym_source_files(raw_sym: str, root: Path) -> str:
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
    for p in (root.resolve().as_posix(), root.as_posix()):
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


def _parse_bank2b_free_from_log(log_text: str) -> int | None:
    """Extract Asar's Bank2B Free Space diagnostic from build output."""
    m = BANK2B_FREE_RE.search(log_text)
    return int(m.group(1)) if m else None


def _load_matching_bank_headroom_receipt(
    receipt_path: Path, rom_sha256: str
) -> tuple[int | None, dict] | None:
    """Return (bank2b_free_bytes, check_entry) when receipt matches rom_sha256."""
    if not receipt_path.is_file():
        return None
    try:
        doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    out_sha = doc.get("artifacts", {}).get("output_rom", {}).get("sha256")
    if out_sha != rom_sha256:
        return None
    for entry in doc.get("checks", []):
        if entry.get("name") == "bank_headroom":
            m = RECEIPT_BANK2B_RE.search(str(entry.get("detail", "")))
            return (int(m.group(1)) if m else None), entry
    return None, {}


def _compute_bank2b_free_from_sym(sym_path: Path, root: Path) -> int | None:
    """Compute Bank $2B items-stream free bytes before $2BE000 from WLA .sym."""
    slices = _extract_org_slices(sym_path, root, min_bank=0x2B)
    stream = [
        sl for sl in slices
        if BANK2B_STREAM_START_PC <= sl.start_pc < BANK2B_STREAM_LIMIT_PC
    ]
    if not stream:
        return None
    return BANK2B_STREAM_LIMIT_PC - max(sl.end_pc for sl in stream)


def _discover_compiled_build_metadata(
    rom_path: Path,
    rom_bytes: bytes,
    env: dict[str, str] | None = None,
) -> tuple[Path | None, Path | None]:
    """Locate build log and SHA-256-matched build receipt for a prebuilt ROM."""
    active_env = os.environ if env is None else env
    rom_sha = hashlib.sha256(rom_bytes).hexdigest()

    env_log = (active_env.get("OOS_TEST_BUILD_LOG") or "").strip()
    log_path: Path | None = Path(env_log) if env_log else None

    env_receipt = (active_env.get("OOS_TEST_BUILD_RECEIPT") or "").strip()
    receipt_path: Path | None = Path(env_receipt) if env_receipt else None

    saw_sibling_receipt = False
    if receipt_path is None:
        for cand in (rom_path.with_suffix(".build.json"), Path(f"{rom_path}.build.json")):
            if cand.is_file():
                saw_sibling_receipt = True
                if _load_matching_bank_headroom_receipt(cand, rom_sha) is not None:
                    receipt_path = cand
                    break

    if log_path is None and not (saw_sibling_receipt and receipt_path is None):
        for cand in (rom_path.with_suffix(".asm.log"), Path(f"{rom_path}.asm.log")):
            if cand.is_file():
                log_path = cand
                break

    return log_path, receipt_path


class ExtendedReceiptsOOSITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        cls.registry = json.loads((ROOT / "Data/items/extended_receipts.json").read_text(encoding="utf-8"))
        cls.lib = load_lakesnes_lib(cpu_cls=pb1.Cpu, optional=True)
        cls._explicit_build_log = bool((os.environ.get("OOS_TEST_BUILD_LOG") or "").strip())
        cls._explicit_build_receipt = bool((os.environ.get("OOS_TEST_BUILD_RECEIPT") or "").strip())
        cls.build_log_path, cls.build_receipt_path = _discover_compiled_build_metadata(
            cls.rom_path, cls.rom_bytes
        )
        cls.build_stdout = (
            cls.build_log_path.read_text(encoding="utf-8", errors="ignore")
            if cls.build_log_path is not None and cls.build_log_path.is_file()
            else ""
        )
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosi-")

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _cpu(self) -> oosx.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    def test_01_generator_parity_header_and_overlap_guards(self) -> None:
        chk = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/extended_receipts.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)

        # Discoverable OOSI header at $69:E000
        hdr_pc = snes_to_pc(0x69E000)
        self.assertEqual(self.rom_bytes[hdr_pc : hdr_pc + 4], b"OOSI")
        ver, base_id, count = struct.unpack_from("<HBB", self.rom_bytes, hdr_pc + 4)
        self.assertEqual(ver, 1)
        self.assertEqual(base_id, 0x4C)
        self.assertEqual(count, len(self.registry["receipts"]))

        # Bank $2B reclaimed headroom (>= BANK2B_FREE_FLOOR, Tests/bank_budgets.py)
        raw_sym = self.sym_path.read_text(encoding="utf-8", errors="ignore")
        norm_sym = _normalize_sym_source_files(raw_sym, ROOT)
        nsym = Path(self._tmp.name) / "norm.sym"
        nsym.write_text(norm_sym, encoding="utf-8")

        rom_sha = hashlib.sha256(self.rom_bytes).hexdigest()
        bank2b_free: int | None = None
        run_log_headroom_check = False
        if self._explicit_build_log:
            self.assertIsNotNone(self.build_log_path)
            self.assertTrue(
                self.build_log_path.is_file(),
                f"OOS_TEST_BUILD_LOG not found: {self.build_log_path}",
            )
            bank2b_free = _parse_bank2b_free_from_log(self.build_stdout)
            self.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic in build log")
            run_log_headroom_check = True
        elif self._explicit_build_receipt:
            self.assertIsNotNone(self.build_receipt_path)
            self.assertTrue(
                self.build_receipt_path.is_file(),
                f"OOS_TEST_BUILD_RECEIPT not found: {self.build_receipt_path}",
            )
            parsed = _load_matching_bank_headroom_receipt(self.build_receipt_path, rom_sha)
            self.assertIsNotNone(
                parsed,
                f"Build receipt {self.build_receipt_path} does not match compiled ROM SHA-256",
            )
            bank2b_free, entry = parsed
            self.assertEqual(
                entry.get("name"),
                "bank_headroom",
                f"Receipt missing bank_headroom check: {self.build_receipt_path}",
            )
            self.assertEqual(entry.get("status"), "passed", f"Receipt bank_headroom check failed: {entry}")
            self.assertEqual(entry.get("exit_code"), 0, f"Receipt bank_headroom exit_code != 0: {entry}")
            self.assertIsNotNone(bank2b_free, f"Receipt bank_headroom detail missing $2B headroom: {entry}")
        elif self.build_receipt_path is not None and self.build_receipt_path.is_file():
            parsed = _load_matching_bank_headroom_receipt(self.build_receipt_path, rom_sha)
            self.assertIsNotNone(
                parsed,
                f"Build receipt {self.build_receipt_path} does not match compiled ROM SHA-256",
            )
            bank2b_free, entry = parsed
            self.assertEqual(
                entry.get("name"),
                "bank_headroom",
                f"Receipt missing bank_headroom check: {self.build_receipt_path}",
            )
            self.assertEqual(entry.get("status"), "passed", f"Receipt bank_headroom check failed: {entry}")
            self.assertEqual(entry.get("exit_code"), 0, f"Receipt bank_headroom exit_code != 0: {entry}")
            self.assertIsNotNone(bank2b_free, f"Receipt bank_headroom detail missing $2B headroom: {entry}")
        elif self.build_stdout:
            bank2b_free = _parse_bank2b_free_from_log(self.build_stdout)
            self.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic")
            run_log_headroom_check = self.build_log_path is not None and self.build_log_path.is_file()
        else:
            bank2b_free = _compute_bank2b_free_from_sym(nsym, ROOT)
            self.assertIsNotNone(
                bank2b_free,
                "Missing Bank2B Free Space diagnostic (no build log, matching build receipt, or Bank $2B slices in .sym)",
            )
        self.assertGreaterEqual(bank2b_free, BANK2B_MIN_FREE_BYTES)

        checks = [
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(nsym), "--root", str(ROOT)],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
        ]
        if run_log_headroom_check and self.build_log_path is not None:
            checks.append(
                [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(self.build_log_path)]
            )
        for cmd in checks:
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def _run_main_sram_write(self, c: oosx.SramFullRomCpu, item_id: int) -> None:
        """Execute real AncillaAdd_ItemReceipt SRAM write path $09:862D..$09:8642."""
        stopped = c.run_until(
            0x09862D,
            {0x098642},
            a=0xAB00,
            x=(item_id * 2) & 0xFF,
            y=item_id & 0xFF,
            db=0x09,
            m8=True,
            x8=True,
        )
        self.assertEqual(stopped, 0x098642)

    def test_02_lakesnes_set_val_max_val_and_or_bits_write_modes(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # 1. Bombchu ($4C) & Gust Jar ($4D) legacy parity
            c.clear_ram()
            c.put(0x7EF3B0, 5)
            self._run_main_sram_write(c, 0x4C)
            self.assertEqual(c.get(0x7EF3AD), 1)
            self.assertEqual(c.get(0x7EF3B0), 15)

            c.clear_ram()
            c.put(0x7EF3A7, 0xA5)
            self._run_main_sram_write(c, 0x4D)
            self.assertEqual(c.get(0x7EF3AE), 1)

            # 2. All set_val extended items ($4F..$55, $5C, $5D)
            set_cases = (
                (0x4F, 0x7EF45A, 1),  # Clockwork Beetle
                (0x50, 0x7EF45B, 1),  # Switch Hook (Col 21)
                (0x51, 0x7EF45C, 1),  # Lens of Truth
                (0x52, 0x7EF45D, 1),  # Tempest Harp
                (0x53, 0x7EF466, 1),  # Goron Mask
                (0x54, 0x7EF467, 1),  # Frog Mask
                (0x55, 0x7EF468, 1),  # Fierce Deity Mask
                (0x5C, 0x7EF3A6, 1),  # Portal Rod
                (0x5D, 0x7EF34D, 2),  # Roc's Cape (Level 2)
            )
            for item_id, sram_addr, expected_val in set_cases:
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                self._run_main_sram_write(c, item_id)
                self.assertEqual(c.get(sram_addr), expected_val, f"item=${item_id:02X} -> ${sram_addr:06X}")

            # 3. max_val: Fishing Rod ($56 -> $7EF351) upgrades 0->1, NEVER downgrades 2->1
            for init_val, want in ((0, 1), (1, 1), (2, 2)):
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                c.put(0x7EF351, init_val)
                self._run_main_sram_write(c, 0x56)
                self.assertEqual(c.get(0x7EF351), want, f"FishingRod init={init_val}")

            # 4. max_val: Half Magic ($5A -> 1) and Quarter Magic ($5B -> 2) on $7EF37B
            for item_id, init_val, want in (
                (0x5A, 0, 1),
                (0x5A, 1, 1),
                (0x5A, 2, 2),  # never downgrade 1/4 -> 1/2!
                (0x5B, 0, 2),
                (0x5B, 1, 2),
                (0x5B, 2, 2),
            ):
                c.clear_ram()
                c.put(0x7EF3A7, 0xA5)
                c.put(0x7EF37B, init_val)
                self._run_main_sram_write(c, item_id)
                self.assertEqual(c.get(0x7EF37B), want, f"Magic item=${item_id:02X} init={init_val}")

            # 5. or_bits: Mana ($57=$01), Charge ($58=$02), Whisp ($59=$04) on $7EF469 FOUNDRINGS_EX
            c.clear_ram()
            c.put(0x7EF3A7, 0xA5)
            self._run_main_sram_write(c, 0x58)  # Charge ($02)
            self.assertEqual(c.get(0x7EF469), 0x02)
            self._run_main_sram_write(c, 0x57)  # Mana ($01) -> $03
            self.assertEqual(c.get(0x7EF469), 0x03)
            self._run_main_sram_write(c, 0x59)  # Whisp ($04) -> $07
            self.assertEqual(c.get(0x7EF469), 0x07)
            self._run_main_sram_write(c, 0x57)  # idempotent -> $07
            self.assertEqual(c.get(0x7EF469), 0x07)
        finally:
            c.close()

    def test_03_lakesnes_metadata_readers_and_held_art_mvn(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            # Verify metadata readers + held-item 4BPP art load for every non-passthrough item
            for item in self.registry["receipts"]:
                if item.get("passthrough"):
                    continue
                rid = int(item["id"], 16)
                gid = int(item["gfx_id"], 16)
                msg = int(item["message_id"], 16)
                prop = int(item["prop"])
                width = int(item["width"])

                # GFX ID ($09:877D -> STA $72)
                c.clear_ram()
                c.run_until(0x09877D, {0x098782}, a=0xCD00, y=rid, db=0x09, m8=True, x8=True)
                self.assertEqual(c.get(0x7E0072), gid, item["name"])
                self.assertEqual(c.cpu.a & 0xFF00, 0xCD00, "M8 high byte of A clobbered")

                # Message ID ($08:C5C1 -> CMP #$FFFF; Z=1 when $FFFF)
                c.clear_ram()
                c.run_until(0x08C5C1, {0x08C5C7}, a=0x0000, y=rid * 2, db=0x08, m8=False, x8=True)
                self.assertEqual(c.cpu.a & 0xFFFF, msg, item["name"])
                self.assertEqual(bool(c.cpu.z), msg == 0xFFFF, item["name"])

                # Prop ($08:C6A4) & Width ($08:C6BA)
                c.run_until(0x08C6A4, {0x08C6A8}, a=0xEF00, x=rid, db=0x08, m8=True, x8=True)
                self.assertEqual(c.cpu.a & 0xFF, prop, item["name"])
                c.run_until(0x08C6BA, {0x08C6BE}, a=0xEF00, x=rid, db=0x08, m8=True, x8=True)
                self.assertEqual(c.cpu.a & 0xFF, width, item["name"])

                # Held-item 4BPP art load ($00:D4ED -> $7EBD40..$7EBDBF via MVN $7E, $69)
                if item["gfx_kind"] == "raw_4bpp":
                    off = int(item.get("gfx_offset", 0))
                    expected_art = (ROOT / item["gfx_source"]).read_bytes()[off : off + 128]
                else:
                    expected_art = (ROOT / item["gfx_output"]).read_bytes()[:128]

                c.clear_ram()
                c.put(0x7EBD3F, 0xAA)
                c.put(0x7EBDC0, 0xBB)
                c.call(0x00D4ED, a=0xAB00 | gid, x=0x34, y=0x56, db=0x17, m8=True, x8=True, long_call=True)
                actual_art = bytes(c.get(0x7EBD40 + i) for i in range(128))
                self.assertEqual(actual_art, expected_art, f"art mismatch for {item['name']} (GFX ${gid:02X})")
                self.assertEqual((c.get(0x7EBD3F), c.get(0x7EBDC0)), (0xAA, 0xBB))
                self.assertEqual((c.cpu.a & 0xFFFF, c.cpu.x & 0xFF, c.cpu.y & 0xFF, c.cpu.db), (0xAB00 | gid, 0x34, 0x56, 0x17))

            # Verify Slingshot GFX $3B passes straight through $00:D4ED -> $00:D4F1 (Slingshot_LoadReceiptGfx)!
            c.clear_ram()
            stopped = c.run_until(0x00D4ED, {0x00D4F1}, a=0xAB3B, x=0x12, y=0x34, db=0x17, m8=True, x8=True)
            self.assertEqual(stopped, 0x00D4F1)
            self.assertEqual(c.cpu.db, 0x00)  # PHB : PEA $0000 : PLB : PLB replayed Bank 00
        finally:
            c.close()


class ExtendedReceiptsResolverTests(unittest.TestCase):
    def test_unset_env_skips_with_reason(self) -> None:
        with self.assertRaises(unittest.SkipTest) as ctx:
            _resolve_rom_and_sym({})
        msg = str(ctx.exception)
        self.assertIn("OOS_TEST_ROM", msg)
        self.assertIn("OOS_TEST_SYM", msg)

    def test_explicit_rom_and_sym_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "cart.sfc"
            sym = Path(tmp) / "cart.sym"
            rom.write_bytes(b"\x00")
            sym.write_text("[labels]\n", encoding="utf-8")
            got_rom, got_sym = _resolve_rom_and_sym(
                {"OOS_TEST_ROM": str(rom), "OOS_TEST_SYM": str(sym)}
            )
            self.assertEqual((got_rom, got_sym), (rom, sym))

    def test_rom_only_uses_sibling_sym_or_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "cart.sfc"
            rom.write_bytes(b"\x00")
            with self.assertRaises(unittest.SkipTest) as ctx:
                _resolve_rom_and_sym({"OOS_TEST_ROM": str(rom)})
            self.assertIn("OOS_TEST_SYM", str(ctx.exception))

            sym = rom.with_suffix(".sym")
            sym.write_text("[labels]\n", encoding="utf-8")
            self.assertEqual(
                _resolve_rom_and_sym({"OOS_TEST_ROM": str(rom)}),
                (rom, sym),
            )

    def test_missing_explicit_paths_raise_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_rom = Path(tmp) / "missing.sfc"
            missing_sym = Path(tmp) / "missing.sym"
            with self.assertRaises(FileNotFoundError):
                _resolve_rom_and_sym(
                    {"OOS_TEST_ROM": str(missing_rom), "OOS_TEST_SYM": str(missing_sym)}
                )

    def test_normalize_sym_source_files_strips_external_root(self) -> None:
        raw = (
            "[labels]\n"
            "00:8000 Reset\n"
            "[source files]\n"
            "0000 11111111 /tmp/scratch-build/Core/message.asm\n"
            "0001 22222222 /tmp/scratch-build/.cache/special_overworld_native_data.asm\n"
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


if __name__ == "__main__":
    unittest.main()
