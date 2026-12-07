"""Unit tests for Scripts/Agents/native_session.py tripwires & Scripts/Lua/tripwires.lua."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import signal
import socket as ipc
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
NATIVE_SESSION_PATH = REPO / "Scripts" / "Agents" / "native_session.py"
TRIPWIRES_LUA_PATH = REPO / "Scripts" / "Lua" / "tripwires.lua"
SAVESTATE_GUARD_PATH = REPO / "Scripts" / "QA" / "savestate_guard.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ns = _load_module("native_session_under_test", NATIVE_SESSION_PATH)
sg = _load_module("savestate_guard_under_test", SAVESTATE_GUARD_PATH)
hl = ns.heavy_lock

FAKE_DIR = tempfile.TemporaryDirectory()
FAKE_MESEN = Path(FAKE_DIR.name) / "fake-mesen"
if sys.platform == "darwin":
    shutil.copyfile("/bin/sleep", FAKE_MESEN)
else:
    FAKE_MESEN.write_text(
        f"#!{sys.executable}\nimport sys, time\ntime.sleep(float(sys.argv[1]))\n",
        encoding="utf-8",
    )
FAKE_MESEN.chmod(0o755)


def spawn_fake_mesen_pid() -> int:
    helper = (
        "import subprocess, sys; p = subprocess.Popen(['sleep', '60'], executable=sys.argv[1], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
        "start_new_session=True); print(p.pid)"
    )
    out = subprocess.run(
        [sys.executable, "-c", helper, str(FAKE_MESEN)],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(out.stdout.strip())


class FakeEmulatorBridge:
    """In-memory fake Mesen2 bridge answering ROMINFO, LOADSCRIPT, STATE, SCREENSHOT."""

    def __init__(self, rom_path: Path):
        self.rom_path = rom_path
        data = rom_path.read_bytes()
        self.rom_sha1 = hashlib.sha1(data).hexdigest()
        self.rom_sha256 = hashlib.sha256(data).hexdigest()
        self.commands: list[tuple[str, dict]] = []
        self.loaded_scripts: list[dict] = []

    def __call__(self, socket_path):
        self._last_socket = str(socket_path)
        return self

    def send_command(self, cmd: str, params: dict | None = None, timeout: float = 2.0):
        params = dict(params or {})
        self.commands.append((cmd, params))
        if cmd == "ROMINFO":
            return {
                "success": True,
                "data": json.dumps({
                    "name": self.rom_path.name,
                    "path": str(self.rom_path),
                    "sha1": self.rom_sha1,
                }),
            }
        if cmd == "LOADSCRIPT":
            self.loaded_scripts.append(params)
            return {"success": True, "data": str(len(self.loaded_scripts))}
        if cmd == "STATE":
            return {"success": True, "data": json.dumps({"frame": 42, "paused": False, "lastLoad": 0})}
        return {"success": True, "data": "{}"}


class NativeSessionTripwiresTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "OOS_NATIVE_SESSIONS_DIR": str(self.root / "sessions"),
                "OOS_NATIVE_SPECTATE": "0",
                "OOS_NATIVE_RECORD": "0",
            },
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.saved_lock = (hl.LOCK, hl.ARCHIVE, hl.MODE_FILE, os.environ.pop(ns.REGISTRY_ENV, None))
        hl.LOCK = self.root / "oos-heavy.lock"
        hl.ARCHIVE = self.root / "reclaimed"
        hl.MODE_FILE = self.root / "build_mode"
        self.strays: list[int] = []

        self.fake_rom = self.root / "oos168x_test.sfc"
        self.fake_rom.write_bytes(b"OOS_TEST_ROM_" + os.urandom(64))
        self.fake_rom_sha256 = hashlib.sha256(self.fake_rom.read_bytes()).hexdigest()
        self.fake_rom_sha1 = hashlib.sha1(self.fake_rom.read_bytes()).hexdigest()
        self.bridge = FakeEmulatorBridge(self.fake_rom)

    def tearDown(self):
        for pid in self.strays:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        hl.LOCK, hl.ARCHIVE, hl.MODE_FILE, reg = self.saved_lock
        if reg is not None:
            os.environ[ns.REGISTRY_ENV] = reg
        self.tmp.cleanup()

    def _spawn_registered_endpoint(self, name: str = "tw") -> tuple[int, Path]:
        pid = spawn_fake_mesen_pid()
        self.strays.append(pid)
        sock = self.root / f"mesen2-{name}.sock"
        ns.status_path(sock).write_text(
            json.dumps({"pid": pid, "socketPath": str(sock)}),
            encoding="utf-8",
        )
        return pid, sock

    def test_tripwires_lua_contract_and_all_rules_present(self):
        src = TRIPWIRES_LUA_PATH.read_text(encoding="utf-8")
        for required in (
            '"lag"',
            '"lag_streak"',
            '"module_zero"',
            '"oam_overflow"',
            '"oam_bounds"',
            '"black_screen"',
            '"stuck"',
            "GAMEPLAY_FAMILY_MODULES",
            "warmup_frames",
            "0x7E001A",
            "0x7E0010",
            "0x7E0011",
            "0x7E0FE2",
            "0x7E0FE4",
            "snesSpriteRam",
            "emu.createSavestate",
            "emu.takeScreenshot",
            "emu.callbackType.exec",
            ".sha256.json",
        ):
            self.assertIn(required, src)

    def test_default_on_attaches_tripwires_via_loadscript_on_register(self):
        since = time.time()
        pid, sock = self._spawn_registered_endpoint("default")
        run_dir = self.root / "run_default"
        with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
            with ns.NativeSession("QA", "tripwire attach test", run_dir, deadline=30, term_wait=2) as session:
                self.assertTrue(session.tripwires)
                self.assertEqual(session.register(sock, since=since, timeout=5), pid)

        self.assertEqual(len(self.bridge.loaded_scripts), 1)
        loaded = self.bridge.loaded_scripts[0]
        self.assertEqual(loaded["name"], ns.TRIPWIRE_SCRIPT_NAME)
        self.assertEqual(Path(loaded["path"]).name, "tripwires.lua")
        self.assertIn("_G.OOS_TRIPWIRE_CONFIG", loaded["content"])
        self.assertIn(self.fake_rom_sha256, loaded["content"])
        self.assertIn(str((run_dir / "tripwires").resolve()), loaded["content"])

        rec = ns.records.load(session.instance)
        self.assertTrue(rec["tripwires"]["enabled"])
        self.assertEqual(rec["tripwires"]["hit_count"], 0)

    def test_no_tripwires_flag_disables_attachment_and_env(self):
        run_dir = self.root / "run_disabled"
        env_out = self.root / "child_env.json"
        child_script = (
            f"import json, os, pathlib; "
            f"pathlib.Path({str(env_out)!r}).write_text(json.dumps({{"
            f"'tw': os.environ.get('OOS_NATIVE_TRIPWIRES'), "
            f"'dir': os.environ.get('OOS_NATIVE_TRIPWIRE_DIR')}}))"
        )
        with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
            rc = ns.main([
                "run", "--owner", "QA", "--purpose", "no-tripwires",
                "--run-dir", str(run_dir), "--deadline", "30", "--no-tripwires", "--",
                sys.executable, "-c", child_script,
            ])
        self.assertEqual(rc, 0)
        child_env = json.loads(env_out.read_text(encoding="utf-8"))
        self.assertEqual(child_env["tw"], "0")
        self.assertEqual(self.bridge.loaded_scripts, [])

        since = time.time()
        pid, sock = self._spawn_registered_endpoint("disabled_reg")
        with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
            with ns.NativeSession("QA", "disabled unit", run_dir, deadline=30, term_wait=2, tripwires=False) as s:
                self.assertFalse(s.tripwires)
                self.assertEqual(s.register(sock, since=since, timeout=5), pid)
        self.assertEqual(self.bridge.loaded_scripts, [])
        rec = ns.records.load(s.instance)
        self.assertFalse(rec["tripwires"]["enabled"])

    def test_cmd_run_default_sets_tripwires_env_and_cmd_register_attaches(self):
        run_dir = self.root / "run_cli"
        env_out = self.root / "cli_env.json"
        child_script = (
            f"import json, os, pathlib; "
            f"pathlib.Path({str(env_out)!r}).write_text(json.dumps({{"
            f"'tw': os.environ.get('OOS_NATIVE_TRIPWIRES'), "
            f"'dir': os.environ.get('OOS_NATIVE_TRIPWIRE_DIR')}}))"
        )
        rc = ns.main([
            "run", "--owner", "QA", "--purpose", "default-on",
            "--run-dir", str(run_dir), "--deadline", "30", "--",
            sys.executable, "-c", child_script,
        ])
        self.assertEqual(rc, 0)
        child_env = json.loads(env_out.read_text(encoding="utf-8"))
        self.assertEqual(child_env["tw"], "1")
        self.assertEqual(Path(child_env["dir"]), (run_dir / "tripwires").resolve())

        since = time.time()
        pid, sock = self._spawn_registered_endpoint("cmdreg")
        reg_file = run_dir / "owned_pids.jsonl"
        with mock.patch.dict(
            os.environ,
            {
                ns.TRIPWIRES_ENV: "1",
                ns.TRIPWIRE_DIR_ENV: str((run_dir / "tripwires").resolve()),
                ns.INSTANCE_ENV: "QA_cli-reg_1",
            },
        ):
            with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
                rc = ns.main(["register", "--registry", str(reg_file), "--socket", str(sock), "--since", str(since)])
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.bridge.loaded_scripts), 1)
        ns.stop_owned(ns.Registry(reg_file).entries())

    def test_ingest_tripwire_hits_and_savestate_guard_sidecar_validation(self):
        run_dir = self.root / "run_hits"
        tw_dir = run_dir / "tripwires"
        tw_dir.mkdir(parents=True, exist_ok=True)
        jsonl_path = tw_dir / "tripwires.jsonl"

        rules = [
            "lag",
            "lag_streak",
            "module_zero",
            "oam_bounds",
            "oam_overflow",
            "black_screen",
            "stuck",
        ]
        rows = []
        for idx, rule in enumerate(rules, start=1):
            png = tw_dir / f"hit_{idx:04d}_{rule}.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
            mss = tw_dir / f"hit_{idx:04d}_{rule}.mss"
            mss.write_bytes(f"MSS_STATE_{idx}_{rule}".encode("utf-8"))
            # Simulate Lua-written sidecar with rom_sha1 only (no state_sha256 yet).
            Path(f"{mss}.sha256.json").write_text(
                json.dumps({"rom_sha1": self.fake_rom_sha1, "rom_path": str(self.fake_rom), "rule": rule}),
                encoding="utf-8",
            )
            rows.append({
                "schema": "oos-tripwire-hit-v1",
                "instance": "hit-test",
                "hit_index": idx,
                "frame": 100 + idx * 10,
                "room": "0x0027",
                "area": "0x29",
                "module": "0x09",
                "sub": "0x00",
                "rule": rule,
                "reason": f"synthetic {rule}",
                "rom_sha": self.fake_rom_sha256,
                "rom_sha1": self.fake_rom_sha1,
                "rom_sha256": self.fake_rom_sha256,
                "rom_path": str(self.fake_rom),
                "screenshot": str(png),
                "savestate": str(mss),
            })

        # Also test duplicate line suppression.
        rows.append(dict(rows[0]))
        jsonl_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

        with ns.NativeSession("QA", "hit-ingestion", run_dir, deadline=30, term_wait=2) as session:
            pass

        rec = ns.records.load(session.instance)
        tw = rec["tripwires"]
        self.assertTrue(tw["enabled"])
        self.assertEqual(tw["hit_count"], len(rules))
        self.assertEqual(sorted(tw["rules_triggered"]), sorted(rules))
        self.assertEqual(len(tw["hits"]), len(rules))

        other_rom = self.root / "other.sfc"
        other_rom.write_bytes(b"DIFFERENT_ROM_BYTES")
        for hit in tw["hits"]:
            verified = sg.require_matching_savestate(hit["savestate"], rom_path=self.fake_rom)
            self.assertEqual(verified["rom_sha256"], self.fake_rom_sha256)
            self.assertEqual(verified["rom_sha1"], self.fake_rom_sha1)
            with self.assertRaises(sg.SavestateMismatchError):
                sg.require_matching_savestate(hit["savestate"], rom_path=other_rom)

    def test_sampler_loop_attaches_and_syncs_tripwires(self):
        since = time.time()
        pid, sock = self._spawn_registered_endpoint("sampler")
        run_dir = self.root / "run_sampler"
        saved_mesen_lock = hl.MESEN_LOCK
        hl.MESEN_LOCK = self.root / "oos-mesen.lock"
        self.addCleanup(lambda: setattr(hl, "MESEN_LOCK", saved_mesen_lock))
        with ipc.socket(ipc.AF_UNIX) as sock_listener:
            sock_listener.bind(str(sock))
            with mock.patch.dict(os.environ, {"OOS_NATIVE_RECORD": "1"}):
                with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
                    with ns.NativeSession("QA", "sampler attach", run_dir, deadline=30, term_wait=2) as session:
                        session.register(sock, since=since, timeout=5)
                        # Wait briefly for sampler thread to run its polling cycle.
                        deadline = time.monotonic() + 3.0
                        while time.monotonic() < deadline and not any(c == "STATE" for c, _ in self.bridge.commands):
                            time.sleep(0.05)
        self.assertEqual(len(self.bridge.loaded_scripts), 1)

    def test_single_attach_across_register_cmd_register_and_sampler(self):
        since = time.time()
        pid, sock = self._spawn_registered_endpoint("singleattach")
        run_dir = self.root / "run_single_attach"
        tw_dir = run_dir / "tripwires"
        reg_file = run_dir / "owned_pids.jsonl"
        saved_mesen_lock = hl.MESEN_LOCK
        hl.MESEN_LOCK = self.root / "oos-mesen-single.lock"
        self.addCleanup(lambda: setattr(hl, "MESEN_LOCK", saved_mesen_lock))

        with ipc.socket(ipc.AF_UNIX) as sock_listener:
            sock_listener.bind(str(sock))
            with mock.patch.dict(
                os.environ,
                {
                    "OOS_NATIVE_RECORD": "1",
                    ns.TRIPWIRES_ENV: "1",
                    ns.TRIPWIRE_DIR_ENV: str(tw_dir.resolve()),
                    ns.INSTANCE_ENV: "QA_single-attach_1",
                },
            ):
                with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
                    rc = ns.main(["register", "--registry", str(reg_file), "--socket", str(sock), "--since", str(since)])
                    self.assertEqual(rc, 0)
                    with ns.NativeSession(
                        "QA",
                        "single attach",
                        run_dir,
                        deadline=30,
                        term_wait=2,
                    ) as session:
                        session.register(sock, since=since, timeout=5)
                        deadline = time.monotonic() + 2.0
                        while time.monotonic() < deadline and not any(c == "STATE" for c, _ in self.bridge.commands):
                            time.sleep(0.05)
                        # Direct calls for the same (socket, pid) must also be no-ops
                        # (both with explicit pid and with pid=None resolved from status file).
                        self.assertIsNone(ns.attach_tripwires(sock, tw_dir, "direct-1", pid=pid))
                        self.assertIsNone(ns.attach_tripwires(sock, tw_dir, "direct-2", pid=pid))
                        self.assertIsNone(ns.attach_tripwires(sock, tw_dir, "direct-3"))

        self.assertEqual(len(self.bridge.loaded_scripts), 1)
        ns.stop_owned(ns.Registry(reg_file).entries())

        # A distinct Mesen pid/socket pair attaches cleanly once.
        since2 = time.time()
        pid2, sock2 = self._spawn_registered_endpoint("singleattach2")
        with mock.patch.object(ns.evidence, "connect", side_effect=self.bridge):
            res = ns.attach_tripwires(sock2, tw_dir, "second-instance", pid=pid2)
            self.assertIsNotNone(res)
            self.assertIsNone(ns.attach_tripwires(sock2, tw_dir, "second-instance-dup", pid=pid2))
        self.assertEqual(len(self.bridge.loaded_scripts), 2)

    def test_optional_lua_runtime_execution_if_lua_present(self):
        lua_bin = shutil.which("lua") or shutil.which("luajit")
        if not lua_bin:
            self.skipTest("lua interpreter not installed on host")
        out_dir = self.root / "lua_out"
        out_dir.mkdir(parents=True, exist_ok=True)
        driver = self.root / "run_lua_rules.lua"
        driver.write_text(
            f"""
local mem = {{}}
local oam = {{}}
for i = 0, 543 do oam[i] = 0 end
for s = 0, 127 do oam[s * 4 + 1] = 0xF0 end

local cur_frame = 0
local forced_blank = false
local brightness = 15
local inp = {{ up = false, down = false, left = false, right = false }}

emu = {{
  memType = {{ snesMemory = 1, snesSpriteRam = 2 }},
  eventType = {{ nmi = 1, endFrame = 2, reset = 3, scriptEnded = 4 }},
  callbackType = {{ exec = 1 }},
  addEventCallback = function() end,
  addMemoryCallback = function(cb) return cb end,
  removeMemoryCallback = function() end,
  read = function(addr, mtype)
    if mtype == 2 then return oam[addr] or 0 end
    return mem[addr] or 0
  end,
  getState = function()
    return {{ ppu = {{ frameCount = cur_frame, forcedBlank = forced_blank, screenBrightness = brightness }} }}
  end,
  getRomInfo = function()
    return {{ name = "test.sfc", path = {json.dumps(str(self.fake_rom))}, fileSha1Hash = {json.dumps(self.fake_rom_sha1)} }}
  end,
  getInput = function() return inp end,
  takeScreenshot = function() return "\\137PNG\\r\\n\\026\\nMOCK" end,
  createSavestate = function() return "MOCK_MSS" end,
  log = function() end,
  getScriptDataFolder = function() return {json.dumps(str(out_dir))} end,
}}

_G.OOS_TRIPWIRE_CONFIG = {{
  out_dir = {json.dumps(str(out_dir))},
  instance_id = "lua-harness",
  rom_sha256 = {json.dumps(self.fake_rom_sha256)},
  warmup_frames = 0,
  module_settle_frames = 0,
  rule_cooldown_frames = 1,
  lag_streak_frames = 3,
  black_screen_frames = 3,
  stuck_frames = 3,
  transition_stuck_frames = 3,
}}

local tw = assert(loadfile({json.dumps(str(TRIPWIRES_LUA_PATH))}))()
assert(tw.thresholds.max_hits_per_rule == 3, "expected default max_hits_per_rule == 3")
assert(tw.thresholds.max_hits_total == 12, "expected default max_hits_total == 12")
assert(tw.thresholds.stuck_input == false, "expected default stuck_input == false")
local exec_cb = nil
emu.addMemoryCallback = function(cb) exec_cb = cb; return cb end

local function step_frame(nmi)
  cur_frame = cur_frame + 1
  if nmi then tw.on_nmi() end
  tw.on_end_frame()
  if exec_cb then
    local cb = exec_cb
    exec_cb = nil
    cb()
  end
end

-- Enter overworld gameplay cleanly (no hits)
mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x00
mem[0x7E001A] = 1
step_frame(true)

-- Transition 1-frame lag ($7E0011 ~= 0) should NOT trigger single lag false positive
mem[0x7E0011] = 0x01
step_frame(true)
assert(tw.state.hit_count == 0, "unexpected transition single-lag false positive")

-- Menu OAM ($7E0010 == 0x0E) should NOT trigger oam_bounds false positive
mem[0x7E0011] = 0x00
mem[0x7E0010] = 0x0E
mem[0x7E001A] = 2
oam[0] = 10; oam[1] = 5
step_frame(true)
assert(tw.state.hit_count == 0, "unexpected menu oam_bounds false positive")
oam[1] = 0xF0

-- Settled gameplay: holding D-pad against wall must NOT fire stuck by default
mem[0x7E0010] = 0x09
inp.right = true
for i = 1, 8 do mem[0x7E001A] = 2 + i; step_frame(true) end
inp.right = false
assert(tw.state.hit_count == 0, "settled D-pad hold must not fire stuck by default")

-- Stalled transition ($7E0011 ~= 0 unchanged) MUST fire stuck by default
mem[0x7E0011] = 0x05
for i = 1, 4 do mem[0x7E001A] = 10 + i; step_frame(true) end
assert((tw.state.rule_hits.stuck or 0) >= 1, "expected stalled-transition stuck hit")
mem[0x7E0011] = 0x00

-- Settled gameplay: provoke lag + lag_streak (3 frames same 0x1A)
for _ = 1, 3 do step_frame(true) end

-- Provoke oam_bounds & oam_overflow
mem[0x7E001A] = 20
oam[0] = 20; oam[1] = 10 -- Y < 24
mem[0x7E0FE2] = 0x05; mem[0x7E0FE3] = 0x02 -- 0x0205 > 0x0200
step_frame(true)
oam[1] = 0xF0; mem[0x7E0FE2] = 0x00; mem[0x7E0FE3] = 0x00

-- Provoke black_screen
forced_blank = true
for i = 1, 3 do mem[0x7E001A] = 20 + i; step_frame(true) end
forced_blank = false

-- Provoke module_zero
mem[0x7E0010] = 0x00
mem[0x7E001A] = 40
step_frame(true)
""",
            encoding="utf-8",
        )
        proc = subprocess.run([lua_bin, str(driver)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        hits = ns.collect_tripwire_hits(out_dir)
        rules_seen = {h["rule"] for h in hits}
        self.assertEqual(
            rules_seen,
            {"lag", "lag_streak", "module_zero", "oam_bounds", "oam_overflow", "black_screen", "stuck"},
        )
        for h in hits:
            self.assertTrue(Path(h["screenshot"]).is_file())
            self.assertTrue(Path(h["savestate"]).is_file())
            sg.require_matching_savestate(h["savestate"], rom_path=self.fake_rom)

    def test_lua_hit_caps_summary_and_opt_in_stuck_input(self):
        lua_bin = shutil.which("lua") or shutil.which("luajit")
        if not lua_bin:
            self.skipTest("lua interpreter not installed on host")
        out_dir = self.root / "run_cap_sync" / "tripwires"
        out_dir.mkdir(parents=True, exist_ok=True)
        driver = self.root / "run_lua_caps.lua"
        driver.write_text(
            f"""
local mem = {{}}
local oam = {{}}
for i = 0, 543 do oam[i] = 0 end
for s = 0, 127 do oam[s * 4 + 1] = 0xF0 end

local cur_frame = 0
local forced_blank = false
local brightness = 15
local inp = {{ up = false, down = false, left = false, right = false }}
local callbacks = {{}}

emu = {{
  memType = {{ snesMemory = 1, snesSpriteRam = 2 }},
  eventType = {{ nmi = 1, endFrame = 2, reset = 3, scriptEnded = 4 }},
  callbackType = {{ exec = 1 }},
  addEventCallback = function(cb, ev) callbacks[ev] = cb end,
  addMemoryCallback = function(cb) return cb end,
  removeMemoryCallback = function() end,
  read = function(addr, mtype)
    if mtype == 2 then return oam[addr] or 0 end
    return mem[addr] or 0
  end,
  getState = function()
    return {{ ppu = {{ frameCount = cur_frame, forcedBlank = forced_blank, screenBrightness = brightness }} }}
  end,
  getRomInfo = function()
    return {{ name = "test.sfc", path = {json.dumps(str(self.fake_rom))}, fileSha1Hash = {json.dumps(self.fake_rom_sha1)} }}
  end,
  getInput = function() return inp end,
  takeScreenshot = function() return "\\137PNG\\r\\n\\026\\nMOCK" end,
  createSavestate = function() return "MOCK_MSS" end,
  log = function() end,
  getScriptDataFolder = function() return {json.dumps(str(out_dir))} end,
}}

_G.OOS_TRIPWIRE_CONFIG = {{
  out_dir = {json.dumps(str(out_dir))},
  instance_id = "lua-caps",
  rom_sha256 = {json.dumps(self.fake_rom_sha256)},
  warmup_frames = 0,
  module_settle_frames = 0,
  rule_cooldown_frames = 1,
  lag_streak_frames = 3,
  black_screen_frames = 2,
  stuck_frames = 3,
  stuck_input = true,
}}

local tw = assert(loadfile({json.dumps(str(TRIPWIRES_LUA_PATH))}))()
assert(tw.thresholds.max_hits_per_rule == 3)
assert(tw.thresholds.max_hits_total == 12)
assert(tw.thresholds.stuck_input == true)

local exec_cb = nil
emu.addMemoryCallback = function(cb) exec_cb = cb; return cb end

local function step_frame(nmi)
  cur_frame = cur_frame + 1
  if nmi then tw.on_nmi() end
  tw.on_end_frame()
  if exec_cb then
    local cb = exec_cb
    exec_cb = nil
    cb()
  end
end

mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x00
mem[0x7E001A] = 1
step_frame(true)

-- Provoke lag 6 times: max_hits_per_rule=3 -> 3 emitted, 3 suppressed
for _ = 1, 6 do step_frame(true) end
assert(tw.state.rule_hits.lag == 3, "expected lag capped at 3")
assert(tw.state.suppressed_counts.lag == 3, "expected 3 suppressed lag hits")

-- Note lag_streak also fired while 0x1A stayed 1 (cap 3)
assert(tw.state.rule_hits.lag_streak == 3, "expected lag_streak capped at 3")
assert(tw.state.suppressed_counts.lag_streak == 1, "expected 1 suppressed lag_streak hit")

-- Advance frame_1a cleanly and trigger 3 oam_bounds + 3 oam_overflow (= 12 total)
for k = 1, 3 do
  mem[0x7E001A] = 10 + k
  oam[0] = 20; oam[1] = 10
  mem[0x7E0FE2] = 0x05; mem[0x7E0FE3] = 0x02
  step_frame(true)
end
oam[1] = 0xF0; mem[0x7E0FE2] = 0x00; mem[0x7E0FE3] = 0x00
assert(tw.state.hit_count == 12, "expected global hit_count == 12")

-- Opt-in stuck_input in settled play: hits global cap 12, so PNG/MSS suppressed and counted in memory
mem[0x7E0022] = 0x10
inp.right = true
for k = 1, 5 do
  mem[0x7E001A] = 30 + k
  step_frame(true)
end
inp.right = false
assert(tw.state.hit_count == 12, "hit_count must remain capped at 12")
assert((tw.state.suppressed_counts.stuck or 0) == 2, "expected 2 suppressed stuck hits after global cap")

-- Trigger black_screen after cap 12 -> suppressed too
forced_blank = true
for k = 1, 3 do
  mem[0x7E001A] = 40 + k
  step_frame(true)
end
forced_blank = false
assert((tw.state.suppressed_counts.black_screen or 0) == 2, "expected 2 suppressed black_screen hits")

-- Script ended callback emits one summary row per rule with suppressed hits, and idempotently skips repeat
assert(callbacks[4] ~= nil, "expected scriptEnded callback registered")
callbacks[4]()
callbacks[4]()
""",
            encoding="utf-8",
        )
        proc = subprocess.run([lua_bin, str(driver)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

        pngs = sorted(out_dir.glob("*.png"))
        mss_files = sorted(out_dir.glob("*.mss"))
        self.assertEqual(len(pngs), 12)
        self.assertEqual(len(mss_files), 12)

        hits = ns.collect_tripwire_hits(out_dir)
        summaries = ns.collect_tripwire_summaries(out_dir)
        self.assertEqual(len(hits), 12)
        self.assertTrue(all(h.get("kind") == "hit" for h in hits))

        by_rule = {s["rule"]: s for s in summaries}
        self.assertEqual(len(summaries), 4)
        self.assertEqual(by_rule["lag"]["suppressed_count"], 3)
        self.assertEqual(by_rule["lag_streak"]["suppressed_count"], 1)
        self.assertEqual(by_rule["stuck"]["suppressed_count"], 2)
        self.assertEqual(by_rule["stuck"]["emitted_count"], 0)
        self.assertEqual(by_rule["black_screen"]["suppressed_count"], 2)
        self.assertEqual(by_rule["black_screen"]["emitted_count"], 0)

        with ns.NativeSession("QA", "cap-sync", self.root / "run_cap_sync", deadline=30, term_wait=2) as sess:
            pass
        rec = ns.records.load(sess.instance)
        self.assertEqual(rec["tripwires"]["hit_count"], 12)
        self.assertEqual(rec["tripwires"]["suppressed_count"], 8)
        self.assertEqual(
            rec["tripwires"]["suppressed_by_rule"],
            {"lag": 3, "lag_streak": 1, "stuck": 2, "black_screen": 2},
        )

    def _run_lua_cold_boot_harness(self, out_dir: Path, instance_id: str, config_extra: str, body_lua: str):
        lua_bin = shutil.which("lua") or shutil.which("luajit")
        if not lua_bin:
            self.skipTest("lua interpreter not installed")
        driver = self.root / f"run_{instance_id}.lua"
        driver.write_text(
            f"""
local mem = {{}}
local oam = {{}}
for i = 0, 543 do oam[i] = 0 end
for s = 0, 127 do oam[s * 4 + 1] = 0xF0 end

local cur_frame = 0
local forced_blank = false
local brightness = 15
local inp = {{ up = false, down = false, left = false, right = false }}
local callbacks = {{}}

emu = {{
  memType = {{ snesMemory = 1, snesSpriteRam = 2 }},
  eventType = {{ nmi = 1, endFrame = 2, reset = 3, scriptEnded = 4 }},
  callbackType = {{ exec = 1 }},
  addEventCallback = function(cb, ev) callbacks[ev] = cb; return cb end,
  addMemoryCallback = function(cb) exec_cb = cb; return cb end,
  removeMemoryCallback = function() end,
  read = function(addr, mtype)
    if mtype == 2 then return oam[addr] or 0 end
    return mem[addr] or 0
  end,
  getState = function()
    return {{ ppu = {{ frameCount = cur_frame, forcedBlank = forced_blank, screenBrightness = brightness }} }}
  end,
  getRomInfo = function()
    return {{ name = "test.sfc", path = {json.dumps(str(self.fake_rom))}, fileSha1Hash = {json.dumps(self.fake_rom_sha1)} }}
  end,
  getInput = function() return inp end,
  takeScreenshot = function() return "\\137PNG\\r\\n\\026\\nMOCK" end,
  createSavestate = function() return "MOCK_MSS" end,
  log = function() end,
  getScriptDataFolder = function() return {json.dumps(str(out_dir))} end,
}}

_G.OOS_TRIPWIRE_CONFIG = {{
  out_dir = {json.dumps(str(out_dir))},
  instance_id = {json.dumps(instance_id)},
  rom_sha256 = {json.dumps(self.fake_rom_sha256)},
  {config_extra}
}}

local tw = assert(loadfile({json.dumps(str(TRIPWIRES_LUA_PATH))}))()
assert(tw.thresholds.warmup_frames == 120, "expected default warmup_frames == 120")

local function set_u16(addr, val)
  mem[addr] = val % 256
  mem[addr + 1] = math.floor(val / 256) % 256
end

local function step_frame(nmi)
  cur_frame = cur_frame + 1
  if nmi then tw.on_nmi() end
  tw.on_end_frame()
  if exec_cb then
    local cb = exec_cb
    exec_cb = nil
    cb()
  end
end

{body_lua}
""",
            encoding="utf-8",
        )
        proc = subprocess.run([lua_bin, str(driver)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_cold_boot_noise_and_unarmed_modules_produce_zero_hits(self):
        out_dir = self.root / "lua_cold_boot"
        out_dir.mkdir(parents=True)
        body = """
-- (a) Exact replay of oam_overflow rows at frames 1 and 61:
--     module=0x34, sub=0xE7, room=0x76FF, B=0x1390, C=0xA917
mem[0x7E0010] = 0x34
mem[0x7E0011] = 0xE7
set_u16(0x7E00A0, 0x76FF)
set_u16(0x7E0FE2, 0x1390)
set_u16(0x7E0FE4, 0xA917)
forced_blank = true
mem[0x7E001A] = 0x00
step_frame(false) -- frame 1
for _ = 2, 61 do
  step_frame(true) -- through frame 61
end

-- (b) Exact replay of lag_streak rows at frames 112, 172, 234:
--     module=0x00, sub=0x01 with NMI + stalled $7E001A
mem[0x7E0010] = 0x00
mem[0x7E0011] = 0x01
set_u16(0x7E00A0, 0x0000)
set_u16(0x7E0FE2, 0x0000)
set_u16(0x7E0FE4, 0x0000)
forced_blank = false
for _ = 62, 250 do
  step_frame(true) -- passes 112, 172, 234 cleanly past warmup 120
end
assert(tw.state.lag_streak == 0, "lag_streak must remain 0 in module 0x00")

-- Exercise non-gameplay modules 0x01..0x05, 0x19..0x1B, and garbage > 0x1B past warmup
for _, mod in ipairs({0x01, 0x02, 0x03, 0x04, 0x05, 0x19, 0x1A, 0x1B, 0x34, 0xFF}) do
  mem[0x7E0010] = mod
  mem[0x7E0011] = 0x00
  set_u16(0x7E0FE2, 0x1390)
  set_u16(0x7E0FE4, 0xA917)
  for _ = 1, 35 do
    step_frame(true)
  end
end
assert(tw.state.seen_playable == false, "seen_playable must remain false before 0x07/0x09/0x0B")
assert(tw.state.lag_streak == 0, "lag_streak must stay 0 in title/credits/garbage")

-- Advance safely to attract frame 1691
mem[0x7E0010] = 0x01
set_u16(0x7E0FE2, 0x0000)
set_u16(0x7E0FE4, 0x0000)
while cur_frame < 1680 do
  mem[0x7E001A] = (cur_frame + 1) % 256
  step_frame(true)
end

-- (c) Exact replay of lag row at frame 1691: module=0x14 (attract), sub=0x00
mem[0x7E0010] = 0x14
mem[0x7E0011] = 0x00
while cur_frame < 1700 do
  step_frame(true) -- passes frame 1691 with stalled $7E001A
end
assert(tw.state.hit_count == 0, "expected 0 hits across all 6 cold-boot rows")
assert(tw.state.lag_streak == 0, "lag_streak must remain 0 in attract mode")

-- Even after entering gameplay (seen_playable=true), unarmed modules must disarm rules & not count lag_streak
mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x00
mem[0x7E001A] = 1
step_frame(true)
mem[0x7E001A] = 2
step_frame(true)
assert(tw.state.seen_playable == true, "0x09 must latch seen_playable")

for _, unarmed in ipairs({0x02, 0x14, 0x1A, 0x0C, 0x0D, 0x12, 0x35}) do
  mem[0x7E0010] = unarmed
  mem[0x7E0011] = 0x00
  set_u16(0x7E0FE2, 0x1390)
  set_u16(0x7E0FE4, 0xA917)
  for _ = 1, 35 do
    step_frame(true)
  end
  assert(tw.state.lag_streak == 0, "lag_streak must stay 0 outside gameplay-family set")
end

-- Re-enter 0x09 for 3 transition lag frames (just under default lag_streak_frames=4);
-- must NOT inherit streak from unarmed modules
mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x01
set_u16(0x7E0FE2, 0x0000)
set_u16(0x7E0FE4, 0x0000)
for _ = 1, 3 do
  step_frame(true)
end
assert(tw.state.lag_streak == 3, "lag_streak should count only the 3 frames inside armed 0x09")
assert(tw.state.hit_count == 0, "expected 0 hits on 3 transition lag frames")

-- Reset must re-arm the 120-frame warmup gate and clear seen_playable
assert(callbacks[3] ~= nil, "expected reset callback")
callbacks[3]()
assert(tw.state.session_frames == 0 and tw.state.seen_playable == false and tw.state.lag_streak == 0)
mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x00
set_u16(0x7E0FE2, 0x1390)
set_u16(0x7E0FE4, 0xA917)
for _ = 1, 35 do
  step_frame(true)
end
assert(tw.state.hit_count == 0, "warmup after reset must suppress all hits for 120 frames")
"""
        self._run_lua_cold_boot_harness(out_dir, "lua-cold-boot", "", body)
        self.assertEqual(ns.collect_tripwire_hits(out_dir), [])
        self.assertEqual(list(out_dir.glob("*.png")), [])
        self.assertEqual(list(out_dir.glob("*.mss")), [])

    def test_armed_overworld_fires_same_oam_overflow_lag_and_lag_streak(self):
        out_dir = self.root / "lua_armed_hits"
        out_dir.mkdir(parents=True)
        body = """
-- During first 120 warmup frames, even module 0x09 + cursor overflow + lag produces zero hits
mem[0x7E0010] = 0x09
mem[0x7E0011] = 0x00
set_u16(0x7E0FE2, 0x1390)
set_u16(0x7E0FE4, 0xA917)
mem[0x7E001A] = 0x10
for _ = 1, 120 do
  step_frame(true)
end
assert(tw.state.hit_count == 0 and tw.state.seen_playable == false)

-- Post-warmup frame 121: clean frame in 0x09 arms seen_playable
set_u16(0x7E0FE2, 0x0000)
set_u16(0x7E0FE4, 0x0000)
mem[0x7E001A] = 0x11
step_frame(true)
assert(tw.state.seen_playable == true and tw.state.hit_count == 0)

-- Condition (a): B=0x1390, C=0xA917 inside module 0x09 -> oam_overflow
set_u16(0x7E0FE2, 0x1390)
set_u16(0x7E0FE4, 0xA917)
mem[0x7E001A] = 0x12
step_frame(true)

-- Condition (c): stalled $7E001A with sub=0x00 inside module 0x09 -> lag
set_u16(0x7E0FE2, 0x0000)
set_u16(0x7E0FE4, 0x0000)
step_frame(true)

-- Condition (b): consecutive stalled $7E001A frames with sub=0x01 inside module 0x09 -> lag_streak
mem[0x7E0011] = 0x01
for _ = 1, 30 do
  step_frame(true)
end
"""
        self._run_lua_cold_boot_harness(
            out_dir,
            "lua-armed-hits",
            "rule_cooldown_frames = 1, module_settle_frames = 0,",
            body,
        )
        hits = ns.collect_tripwire_hits(out_dir)
        rules = {h["rule"] for h in hits}
        self.assertIn("oam_overflow", rules)
        self.assertIn("lag", rules)
        self.assertIn("lag_streak", rules)
        self.assertGreaterEqual(len(list(out_dir.glob("*.png"))), 3)
        self.assertGreaterEqual(len(list(out_dir.glob("*.mss"))), 3)


    def test_single_frame_lag_waits_for_module_settle_after_handover(self):
        """Live proof 2026-12-07: the first overworld frame after a file load ran long once."""
        out_dir = self.root / "lua_settle"
        out_dir.mkdir(parents=True)
        body = """
assert(tw.thresholds.module_settle_frames == 8)
mem[0x7E0010] = 0x08
mem[0x7E001A] = 0x10
for _ = 1, 121 do step_frame(true) end
-- Handover frame: module 0x08 -> 0x09 with $7E001A stalled once. No hit while settling.
mem[0x7E0010] = 0x09
step_frame(true)
assert(tw.state.hit_count == 0, "handover lag frame must not hit")
-- Seven more clean frames complete the settle window.
for k = 1, 8 do
  mem[0x7E001A] = 0x10 + k
  step_frame(true)
end
assert(tw.state.hit_count == 0)
-- A stalled frame in settled play still hits.
step_frame(true)
assert(tw.state.rule_hits.lag == 1, "settled lag frame must hit")
-- A real stall across a handover is still caught by lag_streak.
mem[0x7E0011] = 0x02
for _ = 1, 6 do step_frame(true) end
assert((tw.state.rule_hits.lag_streak or 0) >= 1, "lag_streak must survive the settle window")
"""
        self._run_lua_cold_boot_harness(out_dir, "lua-settle", "rule_cooldown_frames = 1,", body)
        rules = [h["rule"] for h in ns.collect_tripwire_hits(out_dir)]
        self.assertEqual(rules.count("lag"), 1)
        self.assertIn("lag_streak", rules)

    def test_killed_session_keeps_cap_summary_through_snapshot(self):
        """Mesen's socket never unloads a script, so scriptEnded cannot be the only summary path."""
        out_dir = self.root / "run_killed" / "tripwires"
        out_dir.mkdir(parents=True)
        body = """
mem[0x7E0010] = 0x09
mem[0x7E001A] = 0x10
for k = 1, 121 do step_frame(true) end
set_u16(0x7E0FE2, 0x0300)
for k = 1, 8 do
  mem[0x7E001A] = 0x20 + k
  step_frame(true)
end
assert(tw.state.rule_hits.oam_overflow == 3)
assert(tw.state.suppressed_counts.oam_overflow == 5)
-- No scriptEnded call: the process is simply gone.
"""
        self._run_lua_cold_boot_harness(out_dir, "lua-killed", "rule_cooldown_frames = 1,", body)
        jsonl = out_dir / "tripwires.jsonl"
        rows = [json.loads(line) for line in jsonl.read_text().splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["hit"] * 3)
        self.assertEqual(len(list(out_dir.glob("hit_*.png"))), 3)
        snapshot = json.loads((out_dir / ns.TRIPWIRE_SUMMARY_SNAPSHOT).read_text())
        self.assertEqual(snapshot["summaries"][0]["suppressed_count"], 5)
        # While the script is alive the snapshot stands in for the missing row.
        live = ns.collect_tripwire_summaries(out_dir)
        self.assertEqual([(s["rule"], s["suppressed_count"]) for s in live], [("oam_overflow", 5)])

        with ns.NativeSession("QA", "killed", self.root / "run_killed", deadline=30, term_wait=2) as sess:
            pass
        rows = [json.loads(line) for line in jsonl.read_text().splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["hit"] * 3 + ["summary"])
        self.assertEqual(rows[-1]["emitted_count"], 3)
        self.assertEqual(rows[-1]["total_count"], 8)
        self.assertEqual(ns.finalize_tripwire_summaries(out_dir), 0)
        self.assertEqual(len(jsonl.read_text().splitlines()), 4)
        rec = ns.records.load(sess.instance)
        self.assertEqual(rec["tripwires"]["hit_count"], 3)
        self.assertEqual(rec["tripwires"]["suppressed_by_rule"], {"oam_overflow": 5})

    def test_threshold_overrides_reach_the_script_header_and_reject_unknown_keys(self):
        with mock.patch.dict(os.environ, {ns.TRIPWIRE_OVERRIDES_ENV: '{"oam_y_min": 120, "stuck_input": true}'}):
            content = ns.build_tripwire_script_content(self.root / "tw", "inst")
        header = content.split("}\n", 1)[0]
        self.assertIn("  oam_y_min = 120,\n", header)
        self.assertIn("  stuck_input = true,\n", header)
        self.assertNotIn("oam_y_min", ns.build_tripwire_script_content(self.root / "tw", "inst").split("}\n", 1)[0])
        for bad in ('{"out_dir": "/tmp/x"}', '{"oam_y_min": "os.exit()"}', '{"oam_y_min": 1.5}', "[1]"):
            with self.assertRaises(ValueError, msg=bad):
                ns.tripwire_overrides(bad)

    def test_rom_sha256_is_resolved_only_from_a_file_matching_mesens_sha1(self):
        other = self.root / "other.sfc"
        other.write_bytes(b"different cartridge")
        info = {"filename": self.fake_rom.name, "sha1": self.fake_rom_sha1}
        self.assertEqual(ns.resolve_tripwire_rom_sha256(info, candidates=[other, self.fake_rom]), self.fake_rom_sha256)
        self.assertEqual(ns.resolve_tripwire_rom_sha256(info, candidates=[other]), "")
        self.assertEqual(ns.resolve_tripwire_rom_sha256(None, candidates=[self.fake_rom]), "")
        # With no ROMINFO path the cartridge comes from the owned Mesen's command line.
        spaced = self.root / "My Roms" / "cart x.sfc"
        spaced.parent.mkdir()
        spaced.write_bytes(self.fake_rom.read_bytes())
        argv = f"/Apps/Mesen.app/Contents/MacOS/Mesen --headless {spaced} --socket /tmp/a.sock\n"
        done = mock.Mock(stdout=argv)
        with mock.patch.object(ns.subprocess, "run", return_value=done):
            self.assertEqual(ns._rom_candidates_of_pid(123), [spaced])
            self.assertEqual(ns.resolve_tripwire_rom_sha256(info, pid=123), self.fake_rom_sha256)
        self.assertEqual(ns._rom_candidates_of_pid(None), [])


if __name__ == "__main__":
    unittest.main()
