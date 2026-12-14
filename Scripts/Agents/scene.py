#!/usr/bin/env python3
"""Scene director CLI: drive Link inside one room from a JSON scene file.

  Scripts/Agents/scene.py run SCENE --rom ROM [--record OUT] [--out DIR]
  Scripts/Agents/scene.py batch SCENE1 [SCENE2 ...] --rom ROM [--checkpoints DIR] [--detectors] [--out DIR] [--json]
  Scripts/Agents/scene.py check SCENE          # parse and validate only, no emulator
  Scripts/Agents/scene.py srm IN OUT [--file 1] --set 7EF360:u16=87 [--set ...]
                                               # edit save fields on a copy, fix the checksum

`run` and `batch` take one mesen-lane lock slot, launch a private headless
Mesen2 OOS instance on a copy of ROM, execute the scene(s), write result JSON
and stop the instance. `--record OUT.mp4` (or record start/stop steps) records
Mesen's native 256x224 AVI plus a 48 kHz stereo WAV (OUT.avi, OUT.wav) and muxes
them into OUT.mp4 (every frame, 4x nearest, AAC audio). Power-on RAM is pinned
to zeros so the same scene ends on the same WRAM hash.
Exit codes: 0 pass, 1 failed check/wait/walk or runtime error,
2 bad scene file, 3 lock busy, 4 insufficient disk space.
See Scripts/Agents/scene_director/scenefile.py for the format.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_director.scenefile import SceneError, load_scene  # noqa: E402


def _is_lock_busy(error: Exception, runner_mod) -> bool:
    lock_busy_cls = getattr(runner_mod, "LockBusyError", None)
    if lock_busy_cls is not None and isinstance(error, lock_busy_cls):
        return True
    msg = str(error).lower()
    return "lock is busy" in msg or "heavy lock is busy" in msg


def _is_disk_space_error(error: Exception, runner_mod) -> bool:
    disk_cls = getattr(runner_mod, "DiskSpaceError", None)
    if disk_cls is not None and isinstance(error, disk_cls):
        return True
    return type(error).__name__ == "InsufficientDiskSpaceError"


def _batch(args) -> int:
    scenes = []
    for path in args.scenes:
        try:
            scenes.append(load_scene(path))
        except (SceneError, OSError) as error:
            print(f"scene error: {error}", file=sys.stderr)
            return 2

    from scene_director import runner
    try:
        batch_result = runner.run_batch(
            scenes,
            args.rom,
            checkpoints_dir=args.checkpoints,
            detectors=args.detectors,
            out=args.out,
            lane=args.lane,
            log=lambda m: print(m, file=sys.stderr, flush=True),
            wait=args.wait,
            max_run=args.max_run,
        )
    except runner.RunCapExceeded as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 124
    except SceneError as error:
        print(f"scene error: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - setup/runtime failure is exit 1 (3 lock busy, 4 disk space)
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        if _is_disk_space_error(error, runner):
            return 4
        return 3 if _is_lock_busy(error, runner) else 1

    if args.json:
        print(json.dumps(batch_result, indent=2))
    else:
        for item in batch_result["results"]:
            status = "PASS" if item["passed"] else "FAIL"
            line = f"{status} {item['scene']} ({item['duration_ms']:.2f} ms, boot={item.get('boot_mode')})"
            if item.get("checkpoint"):
                line += f" [ckpt={item['checkpoint']}]"
            if item.get("error"):
                line += f": {item['error']}"
            print(line)
        print(
            f"batch {batch_result['passed_count']}/{batch_result['total']} passed "
            f"in {batch_result['duration_ms']:.2f} ms (work={batch_result['work']})"
        )
    return 0 if batch_result.get("passed") else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run a scene in a private headless Mesen")
    run.add_argument("scene", type=Path)
    run.add_argument("--rom", type=Path, required=True, help="patched ROM, e.g. Roms/oos168x.sfc")
    run.add_argument("--record", type=Path, help="mp4 output; OUT.avi/OUT.wav are kept beside it (record start/stop, or all after load)")
    run.add_argument("--out", type=Path, help="work/result directory (default: a new temp dir)")
    run.add_argument("--lane", choices=("heavy", "mesen"), default="mesen", help="lock lane (default: mesen)")
    run.add_argument("--wait", type=float, default=0,
                        help="seconds to wait in line for the lane (default 0: refuse when busy)")
    run.add_argument("--max-run", type=float, metavar="SEC",
                        help="raise the 900 s mesen run cap; logged")
    run.add_argument("--detectors", action="store_true", help="run deterministic anomaly detectors")
    run.add_argument("--profile-cpu", action="store_true", help="write cpu_profile.json and cpu_profile.md")
    run.add_argument("--mlb", type=Path, default=None, help="symbol file (.mlb or .sym) for CPU profiling")
    run.add_argument("--pixel-audit", action="store_true", help="run video/frame pixel-inspection audit + contact sheets")
    run.add_argument("--oam-monitor", action="store_true", help="monitor OAM holes/overflow on ticks and stills")
    run.add_argument("--record-scale", type=int, default=3, help="nearest-neighbor MP4 scale factor (default: 3 -> 768x672)")
    run.add_argument("--record-mode", choices=("auto", "avi", "frames"), default="auto",
                     help="video capture backend (default: auto -> native AVI+WAV, fallback PNG pipe)")
    run.add_argument("--telemetry-every", type=int, default=1,
                     help="OAM/WRAM telemetry snapshot cadence during --pixel-audit recording (default: 1)")

    batch = sub.add_parser("batch", help="run multiple scenes on one persistent headless Mesen")
    batch.add_argument("scenes", nargs="+", type=Path, metavar="SCENE")
    batch.add_argument("--rom", type=Path, required=True, help="patched ROM, e.g. Roms/oos168x.sfc")
    batch.add_argument("--checkpoints", type=Path, default=None, help="earned savestate checkpoint bank dir")
    batch.add_argument("--detectors", action="store_true", help="run deterministic anomaly detectors on each scene")
    batch.add_argument("--out", type=Path, default=None, help="work/result directory (default: a new temp dir)")
    batch.add_argument("--json", action="store_true", help="print full batch result JSON to stdout")
    batch.add_argument("--lane", choices=("heavy", "mesen"), default="mesen", help="lock lane (default: mesen)")
    batch.add_argument("--wait", type=float, default=0,
                        help="seconds to wait in line for the lane (default 0: refuse when busy)")
    batch.add_argument("--max-run", type=float, metavar="SEC",
                        help="raise the 900 s mesen run cap; logged")

    chk = sub.add_parser("check", help="validate a scene file offline")
    chk.add_argument("scene", type=Path)
    srm = sub.add_parser("srm", help="copy a battery SRM with edited save fields and a fixed checksum")
    srm.add_argument("input", type=Path)
    srm.add_argument("output", type=Path)
    srm.add_argument("--file", type=int, default=1, help="save file 1..3 (default 1, the file scenes boot)")
    srm.add_argument("--set", action="append", required=True, metavar="ADDR[:u8|u16]=VALUE")
    args = ap.parse_args(argv)
    if args.cmd == "srm":
        return _srm(args)
    if args.cmd == "batch":
        return _batch(args)

    try:
        scene = load_scene(args.scene)
    except (SceneError, OSError) as error:
        print(f"scene error: {error}", file=sys.stderr)
        return 2
    if args.cmd == "check":
        print(json.dumps({"scene": scene.name, "steps": [s.kind for s in scene.steps]}, indent=2))
        return 0

    from scene_director import runner
    try:
        result = runner.run_scene(
            scene,
            args.rom,
            out=args.out,
            record=args.record,
            lane=args.lane,
            detectors=args.detectors,
            log=lambda m: print(m, file=sys.stderr, flush=True),
            wait=args.wait,
            max_run=args.max_run,
            record_scale=args.record_scale,
            record_mode=args.record_mode,
            profile_cpu=args.profile_cpu,
            mlb_path=args.mlb,
            pixel_audit=args.pixel_audit,
            oam_monitor=args.oam_monitor,
            telemetry_every=args.telemetry_every,
        )
    except runner.RunCapExceeded as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 124
    except SceneError as error:
        print(f"scene error: {error}", file=sys.stderr)
        return 2
    except runner.SceneFailed as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - any setup/runtime failure is exit 1 (3 lock busy, 4 disk space)
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        if _is_disk_space_error(error, runner):
            return 4
        return 3 if _is_lock_busy(error, runner) else 1
    print(json.dumps({k: result[k] for k in ("scene", "passed", "frame_count", "wram_sha256", "work", "record",
                                             "cpu_profile", "pixel_audit", "oam_monitor")
                      if k in result}, indent=2))
    return 0 if result.get("passed") else 1


def _srm(args) -> int:
    from scene_director import srm
    if args.input.resolve() == args.output.resolve() or args.output.exists():
        print(f"srm error: {args.output} exists or is the input; never overwrite a save", file=sys.stderr)
        return 2
    try:
        writes = [srm.parse_set(text) for text in args.set]
        data = args.input.read_bytes()
        out = srm.edit(data, args.file, writes)
    except (srm.SrmError, OSError) as error:
        print(f"srm error: {error}", file=sys.stderr)
        return 2
    with args.output.open("xb") as handle:
        handle.write(out)
    print(json.dumps({"input": str(args.input), "output": str(args.output),
                      **srm.report(data, out, args.file, writes)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
