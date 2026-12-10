"""Passive area-change evidence for scene_check and the existing LakeSNES frame loop."""

from __future__ import annotations

import json
import hashlib
from bisect import bisect_left
from pathlib import Path
import re

from PIL import Image

if __package__:
    from .lakesnes_gauntlet import parse_buttons_mask
else:
    from lakesnes_gauntlet import parse_buttons_mask

SCHEMA = "oracle.overworld-edges.v1"


def outside(row):
    return row["module"] == 9 and not row["indoors"]


def settled(row):
    return outside(row) and row["sub"] == 0


def summarize(rows, target):
    first, last = rows[0], rows[-1]
    dense = all(b["frame"] == a["frame"] + 1 for a, b in zip(rows, rows[1:]))
    # The first row is the approach. Count hardware frames after it.
    measured = rows[1:]
    has_lag = dense and all(r["lag"] is not None for r in measured)
    has_mosaic = dense and all(r["mosaic"] is not None for r in rows)
    episodes = None
    if has_mosaic:
        episodes = int(measured[0]["mosaic"]) + sum(not a["mosaic"] and b["mosaic"]
                                                    for a, b in zip(measured, measured[1:]))
    return dict(from_area=first["area"], to_area=target, start_frame=first["frame"],
                end_frame=last["frame"], settled=settled(last) and last["area"] == target,
                samples=len(rows), consecutive_frames=dense,
                lag_frames=sum(r["lag"] for r in measured) if has_lag else None,
                mosaic_episodes=episodes, repeated_mosaic_candidate=episodes > 1 if has_mosaic else None,
                mosaic_active_at_start=first["mosaic"], approach_picture=first.get("approach_picture"),
                controller_inputs=list(dict.fromkeys(str(r["buttons"]) for r in rows if r.get("buttons"))),
                mosaic_frames=sum(r["mosaic"] for r in measured) if has_mosaic else None,
                captures=[{k: r.get(k) for k in ("frame", "area", "sub", "link", "camera", "image",
                                                 "scene", "forced_blank", "mosaic", "mosaic_shadow")}
                          for r in rows if r.get("image") or r.get("scene")])


class EdgeReview:
    """Track outdoor area changes starting from a sampled settled approach."""

    def __init__(self, rom_sha256, coverage, trace_dir=None):
        if not isinstance(rom_sha256, str) or not re.fullmatch("[0-9a-f]{64}", rom_sha256):
            raise ValueError("Missing cartridge SHA-256")
        self.report = dict(schema=SCHEMA, rom_sha256=rom_sha256, coverage=coverage, edges=[])
        self.trace_dir = trace_dir
        self.rows = []
        self.target = None
        self.last_frame = None

    def finish(self):
        if self.target is not None:
            edge = summarize(self.rows, self.target)
            if self.trace_dir:
                path = self.trace_dir / f"frames-{edge['start_frame']}.json"
                raw = json.dumps(self.rows, separators=(",", ":")).encode()
                path.write_bytes(raw)
                edge.update(trace=str(path), source_sha256=hashlib.sha256(raw).hexdigest())
            self.report["edges"].append(edge)
        self.rows = []
        self.target = None

    def add(self, row):
        frame = row["frame"]
        if type(frame) is not int or (self.last_frame is not None and frame <= self.last_frame):
            raise ValueError("Scene frames must increase within one uninterrupted recording")
        self.last_frame = frame
        if not outside(row):
            # A menu, door or indoor sequence cannot bridge two outdoor samples.
            self.finish()
            return
        if self.rows:
            origin = self.rows[0]["area"]
            if self.target is not None and row["area"] != self.target:
                self.finish()  # no settled approach for the next change
            elif row["area"] != origin or not settled(row) or len(self.rows) > 1:
                self.rows.append(row)
                if row["area"] != origin:
                    self.target = row["area"]
                if not settled(row):
                    return
                self.finish()
        if settled(row):
            self.rows = [row]


def review_dumps(paths, run_path=None):
    if __package__:
        from .scene_check import SceneDump, scene_context
    else:
        from scene_check import SceneDump, scene_context

    review = None
    parent = None
    source = hashlib.sha256()
    run = None
    if run_path:
        raw = Path(run_path).read_bytes()
        run = json.loads(raw)
        run_hash = hashlib.sha256(raw).hexdigest()
        if not isinstance(run.get("steps"), list) or not run["steps"]:
            raise ValueError("Expected the controller run's steps")
        elapsed = [0]
        for step in run["steps"]:
            elapsed.append(elapsed[-1] + step["frames"])
    frame_origin = None
    for path in paths:
        path = Path(path).resolve()
        raw_scene = path.read_bytes()
        dump = SceneDump.from_bytes(raw_scene)
        source.update(hashlib.sha256(raw_scene).digest())
        sha = dump.meta.get("cart_sha256")
        if review is None:
            review = EdgeReview(sha, "saved scene samples")
            parent = path.parent
        if sha != review.report["rom_sha256"] or path.parent != parent:
            raise ValueError("Use dumps from one cartridge and recording directory")
        ctx = scene_context(dump)
        buttons = None
        if run is not None:
            label = dump.meta.get("label", "")
            if (run.get("rom_sha256") != sha or not isinstance(label, str)
                    or not label.isdecimal() or int(label) > len(run["steps"])):
                raise ValueError("Scene lacks a matching controller step or cartridge")
            index = int(label)
            step = run["steps"][max(0, index-1)]
            state = step["after" if index else "before"]
            actual = (dump.u8(0x10), dump.u8(0x11), dump.u8(0x1B), dump.u8(0x8A), *ctx["link_world"])
            if actual != tuple(state[k] for k in ("module", "sub", "indoors", "area", "x", "y")):
                raise ValueError(f"Controller step {label} disagrees with the captured state")
            offset = dump.meta["frame"] - elapsed[int(label)]
            if index:
                if frame_origin is not None and offset != frame_origin:
                    raise ValueError("Controller frame interval disagrees with the scene sequence")
                frame_origin = offset
                buttons = step["buttons"]
        png = path.with_suffix("").with_suffix(".png")
        image = None
        if png.is_file():
            with Image.open(png) as im:
                scale = im.width // 256
                if (scale and im.size == (256 * scale, 224 * scale) and im.convert("RGB").tobytes() ==
                        dump.image().resize(im.size, Image.Resampling.NEAREST).tobytes()):
                    image = str(png)
        review.add(dict(frame=dump.meta.get("frame"), module=dump.u8(0x10), sub=dump.u8(0x11),
                        indoors=dump.u8(0x1B), area=dump.u8(0x8A), camera=ctx["camera"],
                        link=ctx["link_world"], lag=None, mosaic=None, mosaic_shadow=dump.u8(0x95),
                        forced_blank=dump.ppu.get("forced_blank"), buttons=buttons, scene=str(path), image=image))
    if review is None:
        raise ValueError("No scenes")
    review.finish()
    review.report.update(frame_clock="backend frame in scene metadata", source_sha256=source.hexdigest(),
                         source_binding="sha256 of ordered binary sha256 digests of scene dumps",
                         source_files=[str(Path(p).resolve()) for p in paths])
    if run is not None:
        review.report.update(run_sha256=run_hash, run_path=str(Path(run_path).resolve()),
                             reported_origin=run.get("origin"))
    return review.report


class OverworldEdgeRecorder:
    """Attach to the authoritative runtime before its first step; no control or replay."""

    def __init__(self, runtime, directory):
        self.runtime = runtime
        if runtime.frame_observer is not None:
            raise ValueError("This runtime already has a frame observer")
        self.out = Path(directory).resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.review = EdgeReview(runtime.rom_sha256, "hardware frame observer", self.out)
        self.review.report["frame_clock"] = "runtime.frames_run"
        self.last_picture = None
        self.stable_picture = None
        self.pad_hash = hashlib.sha256()
        self.pad_frames = 0
        self.pads_from_boot = True
        runtime.frame_observer = self.observe

    def save_picture(self, frame, rgba):
        path = self.out / f"{frame:08d}.png"
        Image.frombytes("RGBA", (256, 224), rgba).convert("RGB").save(path)
        return str(path)

    def publish(self):
        report = self.review.report
        digests = (bytes.fromhex(e["source_sha256"]) for e in report["edges"])
        report.update(source_sha256=hashlib.sha256(b"".join(digests)).hexdigest(),
                      source_binding="sha256 of ordered binary sha256 digests of per-edge frame traces",
                      runtime_inputs=dict(self.runtime.input_evidence))
        report["controller_stream"] = dict(frames=self.pad_frames, from_frame_one=self.pads_from_boot,
                                           pad16le_sha256=self.pad_hash.hexdigest())
        path = self.out / "edges.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.review.report, indent=2) + "\n")
        tmp.replace(path)

    def observe(self, rt, stats, buttons):
        frame = rt.frames_run
        self.pad_frames += 1
        self.pads_from_boot &= frame == self.pad_frames
        self.pad_hash.update(parse_buttons_mask(buttons).to_bytes(2, "little"))
        module = rt.u8(0x7E0010)
        indoors = rt.u8(0x7E001B)
        if module != 9 or indoors:
            if self.review.rows:
                self.review.finish()
                self.publish()
            self.stable_picture = None
            return
        sub, area = rt.u8(0x7E0011), rt.u8(0x7E008A)
        mosaic = None if stats.mosaic_size == 0 else bool(
            stats.mosaic_size > 1 and stats.mosaic_layers & (stats.tm | stats.ts) & 15)
        row = dict(frame=frame, module=module, sub=sub, area=area, indoors=indoors,
                   camera=[rt.u16(0x7E00E2), rt.u16(0x7E00E8)],
                   link=[rt.u16(0x7E0022), rt.u16(0x7E0020)], buttons=buttons,
                   mosaic=mosaic, mosaic_size=stats.mosaic_size, mosaic_layers=stats.mosaic_layers,
                   tm=stats.tm, ts=stats.ts, mosaic_shadow=rt.u8(0x7E0095),
                   forced_blank=bool(stats.forced_blank), brightness=stats.brightness,
                   lag=bool(stats.lag_frame) if stats.nmi_sampled else None)
        previous = self.review.rows[-1] if self.review.rows else None
        transition = previous and (sub or previous["sub"] or area != previous["area"])
        if transition:
            if self.stable_picture is not None:
                stable, rgba = self.stable_picture
                image = self.save_picture(stable["frame"], rgba)
                # The cached approach frame can precede the last settled sample.
                self.review.rows[0]["approach_picture"] = dict(frame=stable["frame"], image=image)
                self.stable_picture = None
            if (self.last_picture is None or frame - self.last_picture >= 24 or
                    any(row[k] != previous[k] for k in ("area", "mosaic", "forced_blank", "sub"))):
                row["image"] = self.save_picture(frame, rt.screenshot_rgba())
                self.last_picture = frame
        elif not sub and (self.stable_picture is None or frame % 8 == 0):
            self.stable_picture = row, rt.screenshot_rgba()
        count = len(self.review.report["edges"])
        self.review.add(row)
        if len(self.review.report["edges"]) != count:
            self.publish()

    def close(self, run_path=None):
        self.runtime.frame_observer = None
        self.review.finish()
        self.publish()
        if run_path is not None:
            self.bind_controls(Path(run_path).resolve())
            self.publish()

    def bind_controls(self, path):
        self.review.report.update(self.verify_controller_inputs(self.review.report, path))

    @staticmethod
    def verify_controller_inputs(report, path):
        """Verify an exported hardware trace against the journal and return its binding."""
        if report.get("coverage") != "hardware frame observer":
            raise ValueError("Expected hardware frame observer traces")
        path = Path(path).resolve()
        raw = path.read_bytes()
        run = json.loads(raw)
        campaign = run.get("schema") == "oracle.campaign-play.v1"
        tape = run.get("schema") == "oos.controller-tape.v1"
        if tape:
            # A bare pad tape contains no ROM identity. The observed runtime supplies it.
            sha = report.get("runtime_inputs", {}).get("rom", {}).get("sha256")
            stream = report.get("controller_stream", {})
            count = run.get("total_frames")
            if (type(count) is not int or count <= 0 or stream.get("from_frame_one") is not True
                    or count != stream.get("frames")):
                raise ValueError("Tape needs a complete observer stream from frame one")
            tape_hash = hashlib.sha256()
        else:
            sha = run["rom"]["sha256"] if campaign else run.get("rom_sha256")
        if sha != report["rom_sha256"]:
            raise ValueError("Controller run cartridge mismatch")
        end = run["initial"]["frame"] if campaign else 0
        first = end + 1
        ends, masks = [], []
        for step in run["entries"] if tape else run["steps"]:
            if campaign:
                schedule = step["input"]
                if step["before"]["frame"] != end:
                    raise ValueError("Discontinuous controller steps")
                intervals = [(schedule["hold_frames"], schedule["button"]), (schedule["release_frames"], "")]
            elif tape:
                if not isinstance(step, list) or len(step) != 2 or not isinstance(step[0], str):
                    raise ValueError("Expected a controller tape [buttons, frames] pair")
                intervals = [(step[1], step[0])]
            else:
                intervals = [(step["frames"], step["buttons"])]
            for length, buttons in intervals:
                if type(length) is not int or length < 0:
                    raise ValueError("Invalid controller duration")
                if length:
                    end += length
                    ends.append(end)
                    mask = parse_buttons_mask("" if buttons == "neutral" and not tape else buttons)
                    masks.append(mask)
                    if tape:
                        if end > count:
                            raise ValueError("Tape entries exceed total_frames")
                        tape_hash.update(mask.to_bytes(2, "little") * length)
            if campaign and step["after"]["frame"] != end:
                raise ValueError("Controller duration differs from observed frame")
        if tape and (end != count or tape_hash.hexdigest() != stream.get("pad16le_sha256")):
            raise ValueError("Tape differs from the full observed controller stream")
        for edge in report["edges"]:
            data = Path(edge["trace"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != edge["source_sha256"]:
                raise ValueError("Frame trace changed after capture")
            for row in json.loads(data):
                f = row["frame"]
                if not first <= f <= end or parse_buttons_mask(row["buttons"]) != masks[bisect_left(ends, f)]:
                    raise ValueError(f"Controller run does not match frame {f}")
        return dict(run_path=str(path), run_sha256=hashlib.sha256(raw).hexdigest())
