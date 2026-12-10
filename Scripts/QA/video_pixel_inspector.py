#!/usr/bin/env python3
"""Video capture (3x nearest-neighbor 768x672 @ 60fps MP4) and automated
pixel-inspection debugger for Oracle of Secrets playtesting.

Capabilities:
  1. Watchable MP4 export (`StreamingVideoRecorder`, `export_mp4_from_frames`,
     `transcode_avi_to_mp4`, `probe_video`): crisp nearest-neighbor 3x
     (768x672 @ 60fps, yuv420p, libx264 +faststart) via ffmpeg with optional
     WAV audio mux and ffprobe verification.
  2. Promoted OAM analysis (`decode_oam`, `analyze_oam_frame`):
     - OAM hole / priority overlap bug on Link (promoted from `phase_check.py`
       `holeprobe`, augmented with pixel-diff / silhouette hole verification).
     - OAM overflow: >128 entries, `$0AA0/$0AA1` (`MAINGFX`/`BGSET1`) mid-room
       clobber guard, `$0A20..$0A9F` vs packed `$0A00..$0A1F` mismatch, SNES
       PPU Range Over (>32 sprites/scanline) & Time Over (>34 8x8 slivers/line).
  3. Automated video/frame pixel-inspection debugger (`VideoPixelInspector`):
     (1) OAM hole / priority bugs overlapping Link (+ pixel verification)
     (2) OAM overflow & scanline hardware limits
     (3) Boss / tracked sprite viewport clipping, HUD occlusion, & X-MSB wrap
     (4) Floating NPC / follower detection (Z > 0, feet-to-ground / shadow gap,
         missing shadow OAM / pixel shadow beneath feet)
     (5) Palette corruption (CGRAM/OAM OOB + pixel blowout), black/blank frames,
         frozen frame streaks, and stuck HDMA vertical column bars.
  4. Outputs `pixel_audit.json`, `pixel_audit.md`, and annotated anomaly
     contact-sheet PNGs (`anomaly_contact_sheet_NN.png`) with color-coded boxes,
     scanline markers, and per-tile diagnostics.

Offline-safe: zero emulator required for frame/video auditing and unit tests.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Sequence

from PIL import Image, ImageDraw

NATIVE_WIDTH = 256
NATIVE_HEIGHT = 224
DEFAULT_VIDEO_SCALE = 3       # 3x nearest-neighbor -> 768x672
DEFAULT_VIDEO_FPS = 60
DEFAULT_HUD_HEIGHT = 40       # Oracle HUD hearts/rupees/items occupy y = 0..39

# SNES PPU hardware limits per scanline & ALTTP OAM region cursor bounds
SNES_MAX_OAM_ENTRIES = 128
SNES_MAX_SPRITES_PER_SCANLINE = 32
SNES_MAX_SLIVERS_PER_SCANLINE = 34
OAM_REGION_B_CURSOR_ADDR = 0x7E0FE2   # u16 byte offset in $0800..$09FF (safe <= 0x0200)
OAM_REGION_C_CURSOR_ADDR = 0x7E0FE4   # u16 byte offset in $0800..$082F (safe <= 0x0030)
OAM_REGION_B_LIMIT = 0x0200
OAM_REGION_C_LIMIT = 0x0030

# Common ALTTP / Oracle shadow OAM tile indices (drop shadow, small/large shadow)
DEFAULT_SHADOW_TILES = frozenset({0x28, 0x38, 0x6C, 0x6E, 0x26, 0x36})

# Color coding for annotated contact sheets (RGB)
SEVERITY_COLORS = {
    "oam_hole": (255, 48, 48),
    "oam_overflow": (255, 80, 32),
    "viewport_clip": (255, 165, 0),
    "hud_occlusion": (255, 130, 0),
    "oam_x_wrap": (255, 110, 60),
    "floating_npc": (235, 64, 255),
    "missing_shadow": (200, 96, 255),
    "palette_corrupt": (255, 230, 40),
    "black_frame": (180, 180, 180),
    "frozen_frame": (120, 200, 255),
    "stuck_hdma_column": (0, 240, 240),
}


def _tool(name: str) -> str:
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"


def _signed16(val: int) -> int:
    val &= 0xFFFF
    return val - 0x10000 if val & 0x8000 else val


def _rect_intersect(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def _clamp_bbox(bbox: tuple[int, int, int, int], w: int = NATIVE_WIDTH, h: int = NATIVE_HEIGHT) -> tuple[int, int, int, int]:
    x0 = max(0, min(w, int(bbox[0])))
    y0 = max(0, min(h, int(bbox[1])))
    x1 = max(x0, min(w, int(bbox[2])))
    y1 = max(y0, min(h, int(bbox[3])))
    return (x0, y0, x1, y1)


def _to_rgb_image(image: Image.Image | bytes | bytearray | Path | str) -> Image.Image:
    if isinstance(image, Image.Image):
        return image.convert("RGB")
    if isinstance(image, (bytes, bytearray)):
        return Image.open(io.BytesIO(image)).convert("RGB")
    if isinstance(image, (str, Path)):
        return Image.open(Path(image)).convert("RGB")
    raise TypeError(f"unsupported image type: {type(image).__name__}")


def _rgb_luma(rgb: tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


# ---------------------------------------------------------------------------
# Video export & ffprobe verification (crisp 3x nearest-neighbor 768x672@60)
# ---------------------------------------------------------------------------

def probe_video(video_path: str | Path) -> dict[str, Any]:
    """Inspect a video file with ffprobe and return structured stream info."""
    path = Path(video_path)
    if not path.is_file():
        raise FileNotFoundError(f"video file not found: {path}")
    ffprobe = _tool("ffprobe")
    out = subprocess.run(
        [
            ffprobe, "-v", "error", "-count_frames",
            "-show_entries",
            "stream=codec_type,codec_name,pix_fmt,width,height,nb_read_frames,avg_frame_rate,r_frame_rate,duration,sample_rate,channels",
            "-show_entries", "format=duration,size",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    payload = json.loads(out.stdout)
    streams = payload.get("streams", [])
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if vstream is None:
        return {"path": str(path), "playable": False, "error": "no video stream"}
    fps_str = vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "0/1"
    try:
        fps = float(Fraction(fps_str))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    nb_frames = int(vstream.get("nb_read_frames") or 0)
    duration = float(vstream.get("duration") or payload.get("format", {}).get("duration") or 0.0)
    return {
        "path": str(path),
        "playable": nb_frames > 0 and int(vstream.get("width", 0)) > 0 and int(vstream.get("height", 0)) > 0,
        "codec": vstream.get("codec_name"),
        "pix_fmt": vstream.get("pix_fmt"),
        "width": int(vstream.get("width", 0)),
        "height": int(vstream.get("height", 0)),
        "fps": round(fps, 3),
        "fps_fraction": fps_str,
        "nb_frames": nb_frames,
        "duration_s": round(duration, 4),
        "size_bytes": path.stat().st_size,
        "has_audio": astream is not None,
        "audio_codec": astream.get("codec_name") if astream else None,
        "audio_sample_rate": int(astream["sample_rate"]) if astream and astream.get("sample_rate") else None,
    }


def _build_scale_vf(scale: int) -> str:
    scale = max(1, int(scale))
    if scale == 1:
        return "format=yuv420p"
    return f"scale=iw*{scale}:ih*{scale}:flags=neighbor,format=yuv420p"


def export_mp4_from_frames(
    frames: str | Path | Sequence[str | Path | bytes | bytearray | Image.Image],
    out_mp4: str | Path,
    *,
    fps: int = DEFAULT_VIDEO_FPS,
    scale: int = DEFAULT_VIDEO_SCALE,
    wav_path: str | Path | None = None,
    crf: int = 16,
    preset: str = "medium",
    overwrite: bool = True,
    verify: bool = True,
) -> dict[str, Any]:
    """Encode PNG/PIL frames to a crisp nearest-neighbor MP4 (default 3x 768x672 @ 60fps)."""
    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"output MP4 already exists: {out_path}")

    ffmpeg = _tool("ffmpeg")
    vf = _build_scale_vf(scale)

    frame_items: list[Path | bytes | Image.Image] = []
    if isinstance(frames, (str, Path)):
        fdir = Path(frames)
        if not fdir.is_dir():
            raise FileNotFoundError(f"frames directory not found: {fdir}")
        frame_items = sorted(p for p in fdir.iterdir() if p.suffix.lower() == ".png" and p.is_file())
    else:
        frame_items = list(frames)

    if not frame_items:
        raise ValueError("export_mp4_from_frames requires at least one frame")

    # Stream PNGs into ffmpeg via image2pipe so arbitrary filenames & in-memory blobs both work seamlessly
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-y" if overwrite else "-n",
        "-f", "image2pipe", "-vcodec", "png", "-framerate", str(fps), "-i", "-",
    ]
    if wav_path is not None and Path(wav_path).is_file():
        cmd.extend(["-i", str(wav_path), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest"])
    else:
        cmd.extend(["-map", "0:v:0", "-an"])

    cmd.extend([
        "-vf", vf,
        "-r", str(fps),
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-movflags", "+faststart",
        str(out_path),
    ])

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for item in frame_items:
            if isinstance(item, (str, Path)):
                blob = Path(item).read_bytes()
            elif isinstance(item, Image.Image):
                buf = io.BytesIO()
                item.convert("RGB").save(buf, format="PNG")
                blob = buf.getvalue()
            elif isinstance(item, (bytes, bytearray)):
                blob = bytes(item)
            else:
                raise TypeError(f"unsupported frame item: {type(item).__name__}")
            proc.stdin.write(blob)
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=600)
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed rc={rc}: {stderr.strip()}")
    finally:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                try:
                    pipe.close()
                except OSError:
                    pass
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    report: dict[str, Any] = {
        "mp4": str(out_path),
        "input_frames": len(frame_items),
        "fps": fps,
        "scale": scale,
        "route": "png-pipe-mp4",
        "audio": bool(wav_path is not None and Path(wav_path).is_file()),
        "mp4_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "export_command": cmd,
    }
    if verify:
        info = probe_video(out_path)
        report["probe"] = info
        report["mp4_size"] = f"{info['width']}x{info['height']}"
        report["nb_frames"] = info["nb_frames"]
        report["duration_s"] = info["duration_s"]
    return report


def transcode_avi_to_mp4(
    avi_path: str | Path,
    out_mp4: str | Path,
    *,
    wav_path: str | Path | None = None,
    scale: int = DEFAULT_VIDEO_SCALE,
    crf: int = 16,
    preset: str = "medium",
    overwrite: bool = True,
    verify: bool = True,
) -> dict[str, Any]:
    """Transcode a native Mesen2 AVI (+ optional WAV) to crisp nearest-neighbor MP4."""
    avi = Path(avi_path)
    if not avi.is_file():
        raise FileNotFoundError(f"AVI not found: {avi}")
    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _tool("ffmpeg")
    vf = _build_scale_vf(scale)

    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y" if overwrite else "-n", "-i", str(avi)]
    if wav_path is not None and Path(wav_path).is_file():
        cmd.extend(["-i", str(wav_path), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    else:
        cmd.extend(["-map", "0:v:0", "-map", "0:a?"])
    cmd.extend([
        "-vf", vf,
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-movflags", "+faststart",
        str(out_path),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg transcode failed rc={res.returncode}: {res.stderr.strip()}")
    report: dict[str, Any] = {
        "mp4": str(out_path),
        "avi": str(avi),
        "scale": scale,
        "route": "avi-transcode-mp4",
        "mp4_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "export_command": cmd,
    }
    if verify:
        info = probe_video(out_path)
        report["probe"] = info
        report["mp4_size"] = f"{info['width']}x{info['height']}"
        report["nb_frames"] = info["nb_frames"]
        report["duration_s"] = info["duration_s"]
    return report


class StreamingVideoRecorder:
    """Real-time ffmpeg stdin pipe recorder for Mesen2 frame-by-frame captures.

    Streams PNG screenshots (or PIL Images) directly into ffmpeg at 60fps with
    3x nearest-neighbor scaling (768x672), avoiding tens of thousands of temp
    PNG files during long boss-fight & ending captures while optionally dumping
    PNGs to `save_png_dir` for offline debugging.
    """

    def __init__(
        self,
        out_mp4: str | Path,
        *,
        fps: int = DEFAULT_VIDEO_FPS,
        scale: int = DEFAULT_VIDEO_SCALE,
        crf: int = 16,
        preset: str = "medium",
        save_png_dir: str | Path | None = None,
        overwrite: bool = True,
    ) -> None:
        self.out_mp4 = Path(out_mp4)
        self.fps = int(fps)
        self.scale = int(scale)
        self.crf = int(crf)
        self.preset = preset
        self.save_png_dir = Path(save_png_dir) if save_png_dir is not None else None
        self.overwrite = overwrite
        self._proc: subprocess.Popen[bytes] | None = None
        self.count = 0
        self.first_frame: int | None = None
        self.active = False
        self.report: dict[str, Any] = {}
        self._cmd: list[str] = []

    def start(self, _session: Any = None) -> None:
        if self.active:
            return
        self.out_mp4.parent.mkdir(parents=True, exist_ok=True)
        if self.out_mp4.exists() and not self.overwrite:
            raise FileExistsError(f"output MP4 already exists: {self.out_mp4}")
        if self.save_png_dir is not None:
            self.save_png_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg = _tool("ffmpeg")
        self._cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-y" if self.overwrite else "-n",
            "-f", "image2pipe", "-vcodec", "png", "-framerate", str(self.fps), "-i", "-",
            "-an",
            "-vf", _build_scale_vf(self.scale),
            "-r", str(self.fps),
            "-c:v", "libx264", "-preset", self.preset, "-crf", str(self.crf),
            "-movflags", "+faststart",
            str(self.out_mp4),
        ]
        self._proc = subprocess.Popen(self._cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.active = True

    def write_frame(self, frame_png_or_img: bytes | bytearray | Image.Image, *, emu_frame: int | None = None) -> bytes:
        if not self.active or self._proc is None or self._proc.stdin is None:
            raise RuntimeError("StreamingVideoRecorder is not started")
        if isinstance(frame_png_or_img, Image.Image):
            buf = io.BytesIO()
            frame_png_or_img.convert("RGB").save(buf, format="PNG")
            blob = buf.getvalue()
        else:
            blob = bytes(frame_png_or_img)
        if not blob:
            raise RuntimeError("empty frame passed to StreamingVideoRecorder")
        self._proc.stdin.write(blob)
        if self.save_png_dir is not None:
            (self.save_png_dir / f"frame_{self.count:06d}.png").write_bytes(blob)
        if self.first_frame is None and emu_frame is not None:
            self.first_frame = emu_frame
        self.count += 1
        return blob

    def capture(self, bridge: Any, frame: int) -> bytes:
        """SceneSession Recorder-compatible hook: grabs SCREENSHOT from bridge."""
        shot = bridge.screenshot()
        if not shot:
            raise RuntimeError(f"SCREENSHOT failed at emulated frame {frame}")
        return self.write_frame(shot, emu_frame=frame)

    def stop(self, _session: Any = None) -> None:
        if not self.active:
            return
        self.active = False
        if self._proc is not None:
            if self._proc.stdin is not None and not self._proc.stdin.closed:
                try:
                    self._proc.stdin.close()
                except OSError:
                    pass
            stderr = self._proc.stderr.read().decode("utf-8", errors="replace") if self._proc.stderr else ""
            rc = self._proc.wait(timeout=300)
            for pipe in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                if pipe is not None and not pipe.closed:
                    try:
                        pipe.close()
                    except OSError:
                        pass
            self._proc = None
            if rc != 0 and self.count > 0:
                raise RuntimeError(f"StreamingVideoRecorder ffmpeg exited rc={rc}: {stderr.strip()}")

    def finish(self, *, verify: bool = True) -> dict[str, Any]:
        self.stop()
        if self.count == 0:
            raise RuntimeError("StreamingVideoRecorder captured 0 frames")
        info = probe_video(self.out_mp4) if verify else {}
        self.report = {
            "mp4": str(self.out_mp4),
            "audio": False,
            "route": "streaming-png-mp4",
            "captured_frames": self.count,
            "first_frame": self.first_frame,
            "fps": self.fps,
            "scale": self.scale,
            "mp4_sha256": hashlib.sha256(self.out_mp4.read_bytes()).hexdigest(),
            "mp4_size": f"{info.get('width', NATIVE_WIDTH * self.scale)}x{info.get('height', NATIVE_HEIGHT * self.scale)}",
            "probe": info,
            "export_command": self._cmd,
        }
        return self.report


# ---------------------------------------------------------------------------
# OAM decoding & promoted holeprobe + overflow / scanline limit analyzer
# ---------------------------------------------------------------------------

def _oam_region(index: int) -> str:
    """ALTTP $0DBA9E OAM region label for slot index 0..127."""
    # ALTTP OAM buffer ($0800..$09FF) per OAM_ResetRegionBases ($0DBA9E):
    #   slots 0..11    ($0800..$082F): Region C (top priority / HUD / items)
    #   slots 12..91   ($0830..$096F): Region A (sprites / bosses)
    #   slots 92..115  ($0970..$09CF): Link / sword / shield / ancilla
    #   slots 116..127 ($09D0..$09FF): Region B (behind Link)
    if index < 12:
        return "C"
    if index < 92:
        return "A"
    if index < 116:
        return "Link"
    return "B"


@dataclass(frozen=True)
class OamEntry:
    index: int
    x: int              # signed 9-bit screen X (-256..255)
    y: int              # raw 8-bit screen Y (0..255)
    tile: int           # 8-bit tile index
    props: int          # vhoopppc attribute byte
    palette: int        # 0..7 OBJ palette
    priority: int       # 0..3 OAM priority
    hflip: bool
    vflip: bool
    name_table: int     # bit 0 of props (0 = $0000 Link/common, 1 = $1000 sprites)
    large: bool         # True = 16x16, False = 8x8
    size: int           # 16 or 8
    x_msb: bool
    visible: bool
    region: str
    ext_mismatch: bool = False

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        y_top = self.y - 256 if self.y >= 0xF0 else self.y
        return (self.x, y_top, self.x + self.size, y_top + self.size)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "x": self.x,
            "y": self.y,
            "tile": f"0x{self.tile:02X}",
            "props": f"0x{self.props:02X}",
            "palette": self.palette,
            "priority": self.priority,
            "name_table": self.name_table,
            "size": self.size,
            "x_msb": self.x_msb,
            "visible": self.visible,
            "region": self.region,
        }


def decode_oam(
    raw_oam: bytes | bytearray | Sequence[dict[str, Any]],
    oam_ext: bytes | bytearray | None = None,
) -> list[OamEntry]:
    """Decode 544B SnesSpriteRam, 512B low OAM (+ optional 128B $0A20 ext), or entry dicts."""
    if isinstance(raw_oam, (bytes, bytearray)):
        if len(raw_oam) not in (512, 544):
            raise ValueError(f"OAM buffer must be 512 or 544 bytes, got {len(raw_oam)}")
        has_packed_hi = len(raw_oam) == 544
        has_ext = oam_ext is not None and len(oam_ext) >= 128
        entries: list[OamEntry] = []
        for i in range(128):
            raw_x, y, tile, props = raw_oam[i * 4 : i * 4 + 4]
            packed_bits = (raw_oam[512 + (i >> 2)] >> ((i & 3) * 2)) & 0x03 if has_packed_hi else 0
            ext_bits = (oam_ext[i] & 0x03) if has_ext else packed_bits
            bits = packed_bits if has_packed_hi else ext_bits
            ext_mismatch = bool(has_packed_hi and has_ext and (packed_bits != ext_bits))
            x_msb = bool(bits & 0x01)
            large = bool(bits & 0x02)
            size = 16 if large else 8
            sx = raw_x - 256 if x_msb else raw_x
            # SNES hides sprites in Y = $E0..$EF (and 8x8 sprites in $F0..$F7);
            # 16x16 sprites at Y >= $F1 wrap onto top scanlines 0..14.
            visible = (y < 0xE0) or (large and y >= 0xF1)
            if sx <= -size or sx >= NATIVE_WIDTH:
                visible = False
            entries.append(
                OamEntry(
                    index=i,
                    x=sx,
                    y=y,
                    tile=tile,
                    props=props,
                    palette=(props >> 1) & 0x07,
                    priority=(props >> 4) & 0x03,
                    hflip=bool(props & 0x40),
                    vflip=bool(props & 0x80),
                    name_table=props & 0x01,
                    large=large,
                    size=size,
                    x_msb=x_msb,
                    visible=visible,
                    region=_oam_region(i),
                    ext_mismatch=ext_mismatch,
                )
            )
        return entries

    if isinstance(raw_oam, (list, tuple)):
        entries = []
        for idx, item in enumerate(raw_oam):
            if isinstance(item, OamEntry):
                entries.append(item)
                continue
            i = int(item.get("index", idx))
            props = int(item.get("props", item.get("attr", 0)))
            x_msb = bool(item.get("x_msb", False))
            raw_x = int(item.get("x", 0))
            sx = raw_x - 256 if (x_msb and raw_x >= 0) else raw_x
            y = int(item.get("y", 0xF0)) & 0xFF
            large = bool(item.get("large", int(item.get("size", 8)) == 16))
            size = 16 if large else 8
            visible = bool(item.get("visible", (y < 0xE0) or (large and y >= 0xF1)))
            if sx <= -size or sx >= NATIVE_WIDTH:
                visible = False
            entries.append(
                OamEntry(
                    index=i,
                    x=sx,
                    y=y,
                    tile=int(item.get("tile", 0)),
                    props=props,
                    palette=int(item.get("palette", (props >> 1) & 0x07)),
                    priority=int(item.get("priority", (props >> 4) & 0x03)),
                    hflip=bool(props & 0x40),
                    vflip=bool(props & 0x80),
                    name_table=int(item.get("name_table", props & 0x01)),
                    large=large,
                    size=size,
                    x_msb=x_msb,
                    visible=visible,
                    region=_oam_region(i),
                )
            )
        return entries

    raise TypeError(f"unsupported OAM type: {type(raw_oam).__name__}")


def _identify_link_oam(entries: list[OamEntry], link_screen_xy: tuple[int, int] | None = None) -> list[OamEntry]:
    """Identify Link's visible OAM entries (promoted from phase_check.py holeprobe)."""
    visible = [e for e in entries if e.visible]
    if link_screen_xy is not None:
        lx, ly = link_screen_xy
        # Link's body is ~16x24 around (lx, ly); allow modest tolerance for cape/sword/shield offsets
        box = (lx - 12, ly - 8, lx + 28, ly + 32)
        near_nt0 = [
            e for e in visible
            if e.name_table == 0 and e.tile < 0x80 and _rect_intersect(e.bbox, box) is not None
        ]
        if near_nt0:
            return near_nt0
    return [e for e in visible if e.name_table == 0 and e.tile < 0x80]


def analyze_oam_frame(
    raw_oam: bytes | bytearray | Sequence[dict[str, Any] | OamEntry],
    *,
    oam_ext: bytes | bytearray | None = None,
    link_screen_xy: tuple[int, int] | None = None,
    link_iframes: int = 0,
    bgset1: int | None = None,
    prev_bgset1: int | None = None,
    maingfx: int | None = None,
    prev_maingfx: int | None = None,
    oam_region_b_cursor: int | None = None,
    oam_region_c_cursor: int | None = None,
    same_room: bool = True,
    max_oam_entries: int = SNES_MAX_OAM_ENTRIES,
) -> dict[str, Any]:
    """Full OAM audit: holeprobe priority risks, overflow, $0AA1 clobber, & per-scanline limits."""
    entries = decode_oam(raw_oam, oam_ext=oam_ext)
    visible = [e for e in entries if e.visible]
    link_entries = _identify_link_oam(entries, link_screen_xy)

    # 1. Promoted HOLEPROBE: non-Link sprite overlapping Link with lower OAM index & lower priority (< 2)
    hole_risks: list[dict[str, Any]] = []
    if link_entries:
        link_indices = {e.index for e in link_entries}
        for e in visible:
            if e.index in link_indices:
                continue
            # Sprite sheet ($1000, name_table==1) OR any non-Link entry overlapping Link
            for le in link_entries:
                inter = _rect_intersect(e.bbox, le.bbox)
                if inter is None:
                    continue
                if e.index < le.index and e.priority < le.priority and e.priority < 2:
                    hole_risks.append({
                        "offender_index": e.index,
                        "offender_tile": f"0x{e.tile:02X}",
                        "offender_priority": e.priority,
                        "offender_props": f"0x{e.props:02X}",
                        "offender_bbox": list(e.bbox),
                        "link_index": le.index,
                        "link_priority": le.priority,
                        "link_bbox": list(le.bbox),
                        "overlap_bbox": list(_clamp_bbox(inter)),
                    })
                    break

    # 2. Per-scanline hardware Range Over (>32 sprites) and Time Over (>34 8x8 tile slivers)
    line_sprites: list[list[int]] = [[] for _ in range(NATIVE_HEIGHT)]
    line_slivers = [0] * NATIVE_HEIGHT
    for e in visible:
        x0, y0, x1, y1 = e.bbox
        # Count visible 8x8 tile columns for this sprite on screen
        col_left = max(0, x0)
        col_right = min(NATIVE_WIDTH, x1)
        if col_right <= col_left:
            continue
        slivers = 2 if e.large else 1
        y_start = max(0, y0)
        y_end = min(NATIVE_HEIGHT, y1)
        for sy in range(y_start, y_end):
            line_sprites[sy].append(e.index)
            line_slivers[sy] += slivers

    range_over: list[dict[str, Any]] = []
    time_over: list[dict[str, Any]] = []
    max_spr_line = 0
    max_spr_y = 0
    max_slv_line = 0
    max_slv_y = 0
    for sy in range(NATIVE_HEIGHT):
        sc = len(line_sprites[sy])
        slv = line_slivers[sy]
        if sc > max_spr_line:
            max_spr_line = sc
            max_spr_y = sy
        if slv > max_slv_line:
            max_slv_line = slv
            max_slv_y = sy
        if sc > SNES_MAX_SPRITES_PER_SCANLINE:
            range_over.append({"scanline": sy, "sprites": sc, "indices": line_sprites[sy][:40]})
        if slv > SNES_MAX_SLIVERS_PER_SCANLINE:
            time_over.append({"scanline": sy, "slivers": slv, "sprites": sc})

    # 3. High-table mismatch ($0A20..$0A9F vs $0A00..$0A1F) & $0AA0/$0AA1 clobber guard
    ext_mismatches = [e.index for e in entries if e.ext_mismatch and e.visible]
    overflow_0aa1 = False
    overflow_0aa1_reason = ""
    if same_room:
        if prev_bgset1 is not None and bgset1 is not None and bgset1 != prev_bgset1:
            overflow_0aa1 = True
            overflow_0aa1_reason = f"$0AA1 BGSET1 mutated mid-room ({prev_bgset1:#04x} -> {bgset1:#04x})"
        if prev_maingfx is not None and maingfx is not None and maingfx != prev_maingfx:
            overflow_0aa1 = True
            extra = f"$0AA0 MAINGFX mutated mid-room ({prev_maingfx:#04x} -> {maingfx:#04x})"
            overflow_0aa1_reason = f"{overflow_0aa1_reason}; {extra}" if overflow_0aa1_reason else extra

    count_overflow = len(entries) > max_oam_entries or len(visible) > max_oam_entries
    region_overflow_reasons: list[str] = []
    if oam_region_b_cursor is not None and oam_region_b_cursor > OAM_REGION_B_LIMIT:
        region_overflow_reasons.append(
            f"OAM Region B cursor $0FE2={oam_region_b_cursor:#06x} > {OAM_REGION_B_LIMIT:#06x} (spills into $0A00/$0AA1)"
        )
    if oam_region_c_cursor is not None and oam_region_c_cursor > OAM_REGION_C_LIMIT:
        region_overflow_reasons.append(
            f"OAM Region C cursor $0FE4={oam_region_c_cursor:#06x} > {OAM_REGION_C_LIMIT:#06x} (spills into Region A)"
        )

    return {
        "total_entries": len(entries),
        "visible_count": len(visible),
        "link_count": len(link_entries),
        "link_iframes": link_iframes,
        "hole_risks": hole_risks,
        "count_overflow": count_overflow,
        "overflow_0aa1": overflow_0aa1,
        "overflow_0aa1_reason": overflow_0aa1_reason,
        "region_overflow_reasons": region_overflow_reasons,
        "ext_mismatches": ext_mismatches,
        "scanline_max_sprites": max_spr_line,
        "scanline_max_sprites_y": max_spr_y,
        "scanline_max_slivers": max_slv_line,
        "scanline_max_slivers_y": max_slv_y,
        "range_over_scanlines": range_over,
        "time_over_scanlines": time_over,
        "entries": entries,
        "link_entries": link_entries,
    }


# ---------------------------------------------------------------------------
# Automated Video / Frame Pixel-Inspection Debugger
# ---------------------------------------------------------------------------

@dataclass
class PixelAnomaly:
    frame_index: int
    kind: str
    severity: str       # "error" | "warning"
    message: str
    bbox: tuple[int, int, int, int] | None = None
    phase: str = ""
    label: str = ""
    emu_frame: int | None = None
    frame_path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_index": self.frame_index,
            "emu_frame": self.emu_frame,
            "phase": self.phase,
            "label": self.label,
            "kind": self.kind,
            "severity": self.severity,
            "message": self.message,
            "bbox": list(self.bbox) if self.bbox is not None else None,
            "frame_path": self.frame_path,
            "details": self.details,
        }


@dataclass
class _StoredFrame:
    frame_index: int
    emu_frame: int | None
    phase: str
    label: str
    image: Image.Image
    anomalies: list[PixelAnomaly] = field(default_factory=list)


class VideoPixelInspector:
    """Multi-detector video & frame pixel-inspection debugger with contact-sheet emitter."""

    def __init__(
        self,
        *,
        hud_height: int = DEFAULT_HUD_HEIGHT,
        viewport: tuple[int, int, int, int] = (0, 0, NATIVE_WIDTH, NATIVE_HEIGHT),
        black_threshold: int = 12,
        max_black_scanlines: int = 0,
        max_frozen_frames: int = 60,
        max_float_gap_px: int = 4,
        stuck_hdma_min_frames: int = 12,
        stuck_hdma_min_width: int = 6,
        stuck_hdma_edge_delta: float = 28.0,
        stuck_hdma_col_std_max: float = 10.0,
        palette_blowout_ratio: float = 0.92,
        max_stored_anomaly_frames: int = 64,
    ) -> None:
        self.hud_height = int(hud_height)
        self.viewport = viewport
        self.black_threshold = int(black_threshold)
        self.max_black_scanlines = int(max_black_scanlines)
        self.max_frozen_frames = int(max_frozen_frames)
        self.max_float_gap_px = int(max_float_gap_px)
        self.stuck_hdma_min_frames = int(stuck_hdma_min_frames)
        self.stuck_hdma_min_width = int(stuck_hdma_min_width)
        self.stuck_hdma_edge_delta = float(stuck_hdma_edge_delta)
        self.stuck_hdma_col_std_max = float(stuck_hdma_col_std_max)
        self.palette_blowout_ratio = float(palette_blowout_ratio)
        self.max_stored_anomaly_frames = int(max_stored_anomaly_frames)

        self.frames_inspected = 0
        self.anomalies: list[PixelAnomaly] = []
        self._stored_frames: dict[int, _StoredFrame] = {}
        self._milestones: list[tuple[str, Image.Image, str]] = []

        # Cross-frame state
        self._prev_room: int | None = None
        self._prev_module: int | None = None
        self._prev_bgset1: int | None = None
        self._prev_maingfx: int | None = None
        self._prev_frame_hash: str | None = None
        self._frozen_streak = 0
        self._frozen_reported_for_streak = False
        self._hdma_bar_streaks: dict[tuple[int, int], int] = {}

    def add_milestone(self, name: str, image: Image.Image | bytes | bytearray | Path | str, subtitle: str = "") -> None:
        """Bookmark a clean milestone frame for optional summary contact sheets."""
        self._milestones.append((name, _to_rgb_image(image), subtitle))

    def _emit(
        self,
        frame_anomalies: list[PixelAnomaly],
        *,
        frame_index: int,
        kind: str,
        severity: str,
        message: str,
        bbox: tuple[int, int, int, int] | None = None,
        phase: str = "",
        label: str = "",
        emu_frame: int | None = None,
        frame_path: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> PixelAnomaly:
        a = PixelAnomaly(
            frame_index=frame_index,
            kind=kind,
            severity=severity,
            message=message,
            bbox=bbox,
            phase=phase,
            label=label,
            emu_frame=emu_frame,
            frame_path=frame_path,
            details=details or {},
        )
        frame_anomalies.append(a)
        self.anomalies.append(a)
        return a

    # --- Detector 1: OAM hole / priority overlap + pixel punch-through verification ---

    def _check_oam_holes(
        self,
        img: Image.Image,
        oam_info: dict[str, Any],
        *,
        baseline_image: Image.Image | None,
        frame_index: int,
        phase: str,
        label: str,
        emu_frame: int | None,
        frame_path: str | None,
        out: list[PixelAnomaly],
    ) -> None:
        risks = oam_info.get("hole_risks") or []
        if not risks:
            return
        w, h = img.size
        px = img.load()
        base_px = baseline_image.load() if baseline_image is not None and baseline_image.size == img.size else None

        for risk in risks:
            x0, y0, x1, y1 = _clamp_bbox(tuple(risk["overlap_bbox"]), w, h)
            diff_pixels = 0
            bg_match_pixels = 0
            total_pixels = max(1, (x1 - x0) * (y1 - y0))

            if base_px is not None:
                for yy in range(y0, y1):
                    for xx in range(x0, x1):
                        c1 = px[xx, yy]
                        c2 = base_px[xx, yy]
                        if abs(c1[0] - c2[0]) + abs(c1[1] - c2[1]) + abs(c1[2] - c2[2]) > 24:
                            diff_pixels += 1
            else:
                # Sample border pixels immediately outside Link's bbox to estimate background color
                lx0, ly0, lx1, ly1 = _clamp_bbox(tuple(risk["link_bbox"]), w, h)
                border_samples: list[tuple[int, int, int]] = []
                for bx in range(max(0, lx0 - 2), min(w, lx1 + 2)):
                    if ly0 - 2 >= 0:
                        border_samples.append(px[bx, ly0 - 2])
                    if ly1 + 1 < h:
                        border_samples.append(px[bx, ly1 + 1])
                if border_samples:
                    bg_color = Counter(border_samples).most_common(1)[0][0]
                    for yy in range(y0, y1):
                        for xx in range(x0, x1):
                            c = px[xx, yy]
                            if abs(c[0] - bg_color[0]) + abs(c[1] - bg_color[1]) + abs(c[2] - bg_color[2]) <= 12:
                                bg_match_pixels += 1

            pixel_confirmed = (diff_pixels >= max(4, total_pixels // 8)) or (
                base_px is None and bg_match_pixels >= max(6, total_pixels // 3)
            )
            details = {
                **risk,
                "overlap_pixels": total_pixels,
                "pixel_diff_count": diff_pixels,
                "bg_punchthrough_pixels": bg_match_pixels,
                "pixel_confirmed": pixel_confirmed,
            }
            msg = (
                f"OAM hole over Link: OAM[{risk['offender_index']}] tile {risk['offender_tile']} "
                f"(prio={risk['offender_priority']}) < Link OAM[{risk['link_index']}] (prio={risk['link_priority']})"
            )
            if pixel_confirmed:
                msg += f" [pixel-confirmed: {diff_pixels or bg_match_pixels}/{total_pixels} px]"
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_hole",
                severity="error",
                message=msg,
                bbox=(x0, y0, x1, y1),
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details=details,
            )

    # --- Detector 2: OAM overflow & SNES scanline hardware limits ---

    def _check_oam_overflow(
        self,
        oam_info: dict[str, Any],
        *,
        frame_index: int,
        phase: str,
        label: str,
        emu_frame: int | None,
        frame_path: str | None,
        out: list[PixelAnomaly],
    ) -> None:
        if oam_info["count_overflow"]:
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="error",
                message=f"OAM count overflow: {oam_info['visible_count']}/{SNES_MAX_OAM_ENTRIES} entries",
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"visible_count": oam_info["visible_count"], "total_entries": oam_info["total_entries"]},
            )
        if oam_info["overflow_0aa1"]:
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="error",
                message=f"OAM high-table overflow / GFX header clobber: {oam_info['overflow_0aa1_reason']}",
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"reason": oam_info["overflow_0aa1_reason"], "visible_count": oam_info["visible_count"]},
            )
        for reg_reason in oam_info.get("region_overflow_reasons") or ():
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="error",
                message=reg_reason,
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"reason": reg_reason, "visible_count": oam_info["visible_count"]},
            )
        if oam_info["ext_mismatches"]:
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="warning",
                message=f"$0A20 high-table mismatch on {len(oam_info['ext_mismatches'])} visible OAM slots",
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"slots": oam_info["ext_mismatches"][:32]},
            )
        if oam_info["range_over_scanlines"]:
            worst = max(oam_info["range_over_scanlines"], key=lambda r: r["sprites"])
            y = worst["scanline"]
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="error",
                message=(
                    f"SNES Range Over: {worst['sprites']} sprites (>32) on scanline y={y} "
                    f"({len(oam_info['range_over_scanlines'])} lines affected)"
                ),
                bbox=(0, max(0, y - 1), NATIVE_WIDTH, min(NATIVE_HEIGHT, y + 2)),
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"worst": worst, "affected_scanlines": len(oam_info["range_over_scanlines"])},
            )
        elif oam_info["time_over_scanlines"]:
            worst = max(oam_info["time_over_scanlines"], key=lambda r: r["slivers"])
            y = worst["scanline"]
            self._emit(
                out,
                frame_index=frame_index,
                kind="oam_overflow",
                severity="error",
                message=(
                    f"SNES Time Over: {worst['slivers']} 8x8 tile slivers (>34) on scanline y={y} "
                    f"({len(oam_info['time_over_scanlines'])} lines affected)"
                ),
                bbox=(0, max(0, y - 1), NATIVE_WIDTH, min(NATIVE_HEIGHT, y + 2)),
                phase=phase,
                label=label,
                emu_frame=emu_frame,
                frame_path=frame_path,
                details={"worst": worst, "affected_scanlines": len(oam_info["time_over_scanlines"])},
            )

    # --- Detector 3: Boss / Sprite viewport clipping, HUD occlusion, & X-MSB wrap ---

    def _check_viewport_and_hud(
        self,
        oam_info: dict[str, Any] | None,
        wram: dict[str, Any],
        boss_targets: Sequence[dict[str, Any]] | None,
        *,
        frame_index: int,
        phase: str,
        label: str,
        emu_frame: int | None,
        frame_path: str | None,
        out: list[PixelAnomaly],
    ) -> None:
        vx0, vy0, vx1, vy1 = self.viewport
        hud_y = int(wram.get("hud_height", self.hud_height))
        cam_x = wram.get("cam_x")
        cam_y = wram.get("cam_y")

        targets = list(boss_targets or [])
        if not targets and isinstance(wram.get("boss_targets"), list):
            targets = list(wram["boss_targets"])

        for tgt in targets:
            name = str(tgt.get("name", "boss"))
            if "bbox" in tgt and tgt["bbox"] is not None:
                x0, y0, x1, y1 = [int(v) for v in tgt["bbox"]]
            else:
                sx = tgt.get("sx")
                sy = tgt.get("sy")
                if sx is None and tgt.get("x") is not None and cam_x is not None:
                    sx = _signed16(int(tgt["x"]) - int(cam_x))
                if sy is None and tgt.get("y") is not None and cam_y is not None:
                    sy = _signed16(int(tgt["y"]) - int(cam_y))
                if sx is None or sy is None:
                    continue
                tw = int(tgt.get("w", 32))
                th = int(tgt.get("h", 32))
                x0, y0, x1, y1 = int(sx), int(sy), int(sx) + tw, int(sy) + th

            clipped_edges: list[str] = []
            if x0 < vx0:
                clipped_edges.append("left")
            if x1 > vx1:
                clipped_edges.append("right")
            if y0 < vy0:
                clipped_edges.append("top")
            if y1 > vy1:
                clipped_edges.append("bottom")

            if clipped_edges and tgt.get("allow_offscreen", False) is False:
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="viewport_clip",
                    severity="error",
                    message=f"{name} clipped outside viewport ({','.join(clipped_edges)}): bbox={[x0, y0, x1, y1]}",
                    bbox=_clamp_bbox((x0, y0, x1, y1)),
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"target": name, "raw_bbox": [x0, y0, x1, y1], "edges": clipped_edges},
                )

            if y0 < hud_y and y1 > 0 and tgt.get("allow_hud_overlap", False) is False:
                hud_box = _clamp_bbox((x0, max(0, y0), x1, min(hud_y, y1)))
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="hud_occlusion",
                    severity="error",
                    message=f"{name} overlaps HUD band (y<{hud_y}): bbox={[x0, y0, x1, y1]}",
                    bbox=hud_box,
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"target": name, "raw_bbox": [x0, y0, x1, y1], "hud_height": hud_y},
                )

        # Also check sprite OAM X-MSB wrap bugs when world sprite coords + OAM are both present
        if oam_info is not None and cam_x is not None and isinstance(wram.get("sprites"), list):
            visible_oam: list[OamEntry] = [e for e in oam_info["entries"] if e.visible]
            for spr in wram["sprites"]:
                if spr.get("x") is None or spr.get("y") is None:
                    continue
                exp_sx = _signed16(int(spr["x"]) - int(cam_x))
                exp_sy = _signed16(int(spr["y"]) - int(cam_y or 0))
                if not (-32 <= exp_sx < 0 or NATIVE_WIDTH <= exp_sx < NATIVE_WIDTH + 32):
                    continue
                # Classic missing X-MSB bug puts a sprite at exp_sx = -8 onto screen at (exp_sx & 0xFF) = 248!
                wrapped_x = exp_sx & 0xFF
                for e in visible_oam:
                    if e.name_table != 1:
                        continue
                    if abs(e.x - wrapped_x) <= 8 and abs(e.y - (exp_sy & 0xFF)) <= 16 and not e.x_msb:
                        self._emit(
                            out,
                            frame_index=frame_index,
                            kind="oam_x_wrap",
                            severity="error",
                            message=(
                                f"Sprite slot {spr.get('slot', '?')} X-MSB wraparound: expected sx={exp_sx}, "
                                f"OAM[{e.index}] drawn at x={e.x} without X-MSB"
                            ),
                            bbox=_clamp_bbox(e.bbox),
                            phase=phase,
                            label=label,
                            emu_frame=emu_frame,
                            frame_path=frame_path,
                            details={"sprite": spr, "oam": e.to_dict(), "expected_sx": exp_sx},
                        )
                        break

    # --- Detector 4: Floating NPC / Follower & Missing Shadow ---

    def _check_floating_npcs(
        self,
        img: Image.Image,
        oam_info: dict[str, Any] | None,
        wram: dict[str, Any],
        npc_targets: Sequence[dict[str, Any]] | None,
        *,
        frame_index: int,
        phase: str,
        label: str,
        emu_frame: int | None,
        frame_path: str | None,
        out: list[PixelAnomaly],
    ) -> None:
        targets = list(npc_targets or [])
        if not targets and isinstance(wram.get("npc_targets"), list):
            targets = list(wram["npc_targets"])
        if not targets:
            return

        w, h = img.size
        px = img.load()
        cam_x = wram.get("cam_x")
        cam_y = wram.get("cam_y")
        visible_oam: list[OamEntry] = [e for e in oam_info["entries"] if e.visible] if oam_info else []

        for npc in targets:
            name = str(npc.get("name", "npc"))
            expect_grounded = bool(npc.get("expect_grounded", True))
            require_shadow = bool(npc.get("require_shadow", True))
            shadow_tiles = frozenset(npc.get("shadow_tiles", DEFAULT_SHADOW_TILES))

            sx = npc.get("sx")
            sy = npc.get("sy")
            if sx is None and npc.get("x") is not None and cam_x is not None:
                sx = _signed16(int(npc["x"]) - int(cam_x))
            if sy is None and npc.get("y") is not None and cam_y is not None:
                sy = _signed16(int(npc["y"]) - int(cam_y))
            if sx is None or sy is None:
                continue
            sx, sy = int(sx), int(sy)
            nw = int(npc.get("w", 16))
            nh = int(npc.get("h", 24))
            z = int(npc.get("z", 0))
            feet_y = sy + nh
            npc_box = _clamp_bbox((sx, sy, sx + nw, feet_y), w, h)

            # 4a) Explicit Z-height nonzero while expected grounded
            if expect_grounded and z > 0 and z < 0xF0:
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="floating_npc",
                    severity="error",
                    message=f"{name} floating while expected grounded: Z={z}px at screen ({sx},{sy})",
                    bbox=npc_box,
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"npc": name, "z": z, "screen_xy": [sx, sy]},
                )

            # 4b) Shadow OAM presence & gap beneath feet
            shadow_oam: OamEntry | None = None
            if visible_oam:
                candidates = []
                for e in visible_oam:
                    ex0, ey0, ex1, ey1 = e.bbox
                    # Must horizontally overlap the NPC column
                    if ex1 < sx - 4 or ex0 > sx + nw + 4:
                        continue
                    # Must sit near or below the NPC feet
                    if ey0 < feet_y - 10 or ey0 > feet_y + 24:
                        continue
                    is_shadow_tile = e.tile in shadow_tiles or (not e.large and ey0 >= feet_y - 6)
                    if is_shadow_tile:
                        candidates.append(e)
                if candidates:
                    # Pick closest to feet_y
                    shadow_oam = min(candidates, key=lambda e: abs(e.bbox[1] - feet_y))

            # Pixel check for darkened shadow band strictly beneath feet (y = feet_y..feet_y+4)
            pixel_shadow_present = False
            if 0 <= sx < w and 0 <= feet_y < h:
                band_y0 = max(0, feet_y)
                band_y1 = min(h, feet_y + 4)
                left_ref_x = max(0, sx - 6)
                right_ref_x = min(w - 1, sx + nw + 5)
                under_lumas: list[float] = []
                ref_lumas: list[float] = []
                for yy in range(band_y0, band_y1):
                    ref_lumas.append(_rgb_luma(px[left_ref_x, yy]))
                    ref_lumas.append(_rgb_luma(px[right_ref_x, yy]))
                    for xx in range(max(0, sx + 2), min(w, sx + nw - 2)):
                        under_lumas.append(_rgb_luma(px[xx, yy]))
                if under_lumas and ref_lumas:
                    mean_ref = sum(ref_lumas) / len(ref_lumas)
                    min_under = min(under_lumas)
                    mean_under = sum(under_lumas) / len(under_lumas)
                    # Ground shadow darkens floor noticeably below sprite feet
                    if (mean_ref - mean_under) >= 18.0 or (mean_ref - min_under) >= 32.0:
                        pixel_shadow_present = True

            if require_shadow and expect_grounded:
                if oam_info is not None and shadow_oam is None and not pixel_shadow_present:
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="missing_shadow",
                        severity="error",
                        message=f"{name} missing ground shadow beneath feet at ({sx},{feet_y})",
                        bbox=_clamp_bbox((sx - 2, max(0, feet_y - 4), sx + nw + 2, min(h, feet_y + 8)), w, h),
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={"npc": name, "feet_xy": [sx, feet_y], "pixel_shadow": pixel_shadow_present},
                    )
                elif oam_info is None and not pixel_shadow_present:
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="missing_shadow",
                        severity="warning",
                        message=f"{name} shows no visible ground shadow pixels beneath ({sx},{feet_y})",
                        bbox=_clamp_bbox((sx - 2, max(0, feet_y - 4), sx + nw + 2, min(h, feet_y + 8)), w, h),
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={"npc": name, "feet_xy": [sx, feet_y]},
                    )

            # 4c) Gap between sprite feet and shadow OAM
            if expect_grounded and shadow_oam is not None:
                gap = shadow_oam.bbox[1] - feet_y
                if gap > self.max_float_gap_px:
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="floating_npc",
                        severity="error",
                        message=f"{name} floating {gap}px above shadow OAM[{shadow_oam.index}] (limit {self.max_float_gap_px}px)",
                        bbox=_clamp_bbox((sx, sy, sx + nw, shadow_oam.bbox[3]), w, h),
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={"npc": name, "gap_px": gap, "feet_y": feet_y, "shadow_y": shadow_oam.bbox[1]},
                    )

            # 4d) Pixel-level feet-to-ground gap when `ground_y` is known
            ground_y = npc.get("ground_y")
            if expect_grounded and ground_y is not None:
                gy = max(0, min(h - 1, int(ground_y)))
                # Estimate floor color just beside NPC at ground_y
                floor_samples: list[tuple[int, int, int]] = []
                for rx in (max(0, sx - 6), max(0, sx - 3), min(w - 1, sx + nw + 3), min(w - 1, sx + nw + 6)):
                    floor_samples.append(px[rx, gy])
                floor_rgb = Counter(floor_samples).most_common(1)[0][0]
                # Scan upward from ground_y to find lowest non-floor sprite pixel in NPC column
                lowest_sprite_y: int | None = None
                for yy in range(gy, max(0, sy - 1), -1):
                    row_hits = 0
                    for xx in range(max(0, sx + 1), min(w, sx + nw - 1)):
                        c = px[xx, yy]
                        if abs(c[0] - floor_rgb[0]) + abs(c[1] - floor_rgb[1]) + abs(c[2] - floor_rgb[2]) > 24:
                            row_hits += 1
                    if row_hits >= 2:
                        lowest_sprite_y = yy
                        break
                if lowest_sprite_y is not None:
                    px_gap = gy - lowest_sprite_y
                    if px_gap > self.max_float_gap_px:
                        self._emit(
                            out,
                            frame_index=frame_index,
                            kind="floating_npc",
                            severity="error",
                            message=f"{name} pixels float {px_gap}px above ground_y={gy} (lowest sprite px y={lowest_sprite_y})",
                            bbox=_clamp_bbox((sx, sy, sx + nw, gy + 1), w, h),
                            phase=phase,
                            label=label,
                            emu_frame=emu_frame,
                            frame_path=frame_path,
                            details={
                                "npc": name,
                                "pixel_gap_px": px_gap,
                                "ground_y": gy,
                                "lowest_sprite_y": lowest_sprite_y,
                            },
                        )

    # --- Detector 5: Palette corruption, black/frozen frames, & stuck HDMA column bars ---

    def _check_palette_black_frozen_hdma(
        self,
        img: Image.Image,
        oam_info: dict[str, Any] | None,
        cgram: bytes | bytearray | Sequence[int] | None,
        wram: dict[str, Any],
        *,
        frame_index: int,
        phase: str,
        label: str,
        emu_frame: int | None,
        frame_path: str | None,
        out: list[PixelAnomaly],
    ) -> None:
        w, h = img.size
        raw_rgb = img.tobytes()
        stride = w * 3
        module = wram.get("module")
        submodule = wram.get("submodule")
        brightness = wram.get("brightness")
        in_transition = (submodule is not None and int(submodule) != 0) or (brightness is not None and int(brightness) == 0)

        # 5a) Black / leading black scanline bar detector
        if not in_transition:
            leading_dark = 0
            for y in range(h):
                row = raw_rgb[y * stride : (y + 1) * stride]
                if max(row) <= self.black_threshold:
                    leading_dark += 1
                else:
                    break
            if leading_dark == h:
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="black_frame",
                    severity="error",
                    message=f"Entire {w}x{h} frame is black/blank",
                    bbox=(0, 0, w, h),
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"leading_black_scanlines": leading_dark, "all_black": True},
                )
            elif leading_dark > self.max_black_scanlines:
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="black_frame",
                    severity="error",
                    message=f"{leading_dark} leading black scanlines exceed limit {self.max_black_scanlines}",
                    bbox=(0, 0, w, leading_dark),
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"leading_black_scanlines": leading_dark, "all_black": False},
                )
            else:
                # Detect interior mid-frame black bands strictly between lit rows
                last_lit = h - 1
                while last_lit >= leading_dark and max(raw_rgb[last_lit * stride : (last_lit + 1) * stride]) <= self.black_threshold:
                    last_lit -= 1
                mid_max = 0
                mid_y = -1
                run = 0
                run_y = -1
                for y in range(leading_dark, last_lit + 1):
                    if max(raw_rgb[y * stride : (y + 1) * stride]) <= self.black_threshold:
                        if run == 0:
                            run_y = y
                        run += 1
                        if run > mid_max:
                            mid_max = run
                            mid_y = run_y
                    else:
                        run = 0
                if mid_max > max(2, self.max_black_scanlines):
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="black_frame",
                        severity="error",
                        message=f"Mid-frame black band of {mid_max} scanlines at y={mid_y}",
                        bbox=(0, mid_y, w, mid_max),
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={
                            "leading_black_scanlines": leading_dark,
                            "midframe_black_band_max_rows": mid_max,
                            "midframe_black_band_y": mid_y,
                            "all_black": False,
                        },
                    )

        # 5b) Frozen frame streak detection (hashes gameplay area below HUD)
        hud_y = min(h, int(wram.get("hud_height", self.hud_height)))
        play_bytes = raw_rgb[hud_y * stride :] if hud_y < h else raw_rgb
        frame_hash = hashlib.md5(play_bytes).hexdigest()
        if frame_hash == self._prev_frame_hash:
            self._frozen_streak += 1
            if self._frozen_streak >= self.max_frozen_frames and not self._frozen_reported_for_streak:
                self._frozen_reported_for_streak = True
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="frozen_frame",
                    severity="error",
                    message=f"Frozen display detected: {self._frozen_streak + 1} identical consecutive frames",
                    bbox=(0, hud_y, w, h),
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"frozen_streak": self._frozen_streak + 1, "limit": self.max_frozen_frames},
                )
        else:
            self._prev_frame_hash = frame_hash
            self._frozen_streak = 0
            self._frozen_reported_for_streak = False

        # 5c) Palette corruption: CGRAM/OAM validation + pixel blowout check
        if cgram is not None:
            if isinstance(cgram, (bytes, bytearray)):
                cwords = [int.from_bytes(cgram[i : i + 2], "little") for i in range(0, len(cgram) - 1, 2)]
            else:
                cwords = [int(v) for v in cgram]
            bad_words = [i for i, cw in enumerate(cwords) if not (0 <= cw <= 0x7FFF)]
            if bad_words:
                self._emit(
                    out,
                    frame_index=frame_index,
                    kind="palette_corrupt",
                    severity="error",
                    message=f"CGRAM contains {len(bad_words)} invalid 15-bit words (first idx {bad_words[0]})",
                    phase=phase,
                    label=label,
                    emu_frame=emu_frame,
                    frame_path=frame_path,
                    details={"bad_indices": bad_words[:16]},
                )
            elif oam_info is not None and len(cwords) in (128, 256):
                obj_base = 128 if len(cwords) == 256 else 0
                blank_pals: set[int] = set()
                for e in oam_info["entries"]:
                    if not e.visible:
                        continue
                    slot = cwords[obj_base + e.palette * 16 : obj_base + (e.palette + 1) * 16]
                    if len(slot) == 16 and not any(w_val != 0 for w_val in slot[1:]):
                        blank_pals.add(e.palette)
                if blank_pals:
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="palette_corrupt",
                        severity="error",
                        message=f"Visible sprites reference all-zero CGRAM OBJ palettes: {sorted(blank_pals)}",
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={"blank_obj_palettes": sorted(blank_pals)},
                    )

        # Single-color non-black blowout check (e.g. broken palette wash / solid magenta / solid white)
        if not in_transition and h > hud_y:
            step = 4
            sampled: list[tuple[int, int, int]] = []
            px = img.load()
            for yy in range(hud_y, h, step):
                for xx in range(0, w, step):
                    sampled.append(px[xx, yy])
            if sampled:
                dom_color, dom_count = Counter(sampled).most_common(1)[0]
                ratio = dom_count / len(sampled)
                if ratio >= self.palette_blowout_ratio and max(dom_color) > self.black_threshold:
                    # Only flag bright/saturated flat fills (e.g. blown palette / pure magenta / white wash)
                    is_flat_blowout = (
                        (dom_color[0] >= 240 and dom_color[1] >= 240 and dom_color[2] >= 240)
                        or (dom_color[0] >= 220 and dom_color[2] >= 220 and dom_color[1] <= 30)
                        or (max(dom_color) - min(dom_color) >= 180 and max(dom_color) >= 220)
                    )
                    if is_flat_blowout:
                        self._emit(
                            out,
                            frame_index=frame_index,
                            kind="palette_corrupt",
                            severity="error",
                            message=(
                                f"Screen palette blowout: {ratio * 100:.1f}% of playfield is flat RGB{dom_color}"
                            ),
                            bbox=(0, hud_y, w, h),
                            phase=phase,
                            label=label,
                            emu_frame=emu_frame,
                            frame_path=frame_path,
                            details={"dominant_rgb": list(dom_color), "ratio": round(ratio, 4)},
                        )

        # 5d) Stuck HDMA vertical column bar detection
        # Detects sharp-edged, vertically uniform column strips spanning >=85% of playfield height.
        allow_hdma_column = bool(wram.get("allow_hdma_column", False))
        if not in_transition and not allow_hdma_column and h - hud_y >= 48:
            bars = self._detect_vertical_column_bars(img, hud_y)
            next_streaks: dict[tuple[int, int], int] = {}
            hdma_expected_off = wram.get("hdmaen") == 0 or wram.get("eclipse_active") is False
            for bar in bars:
                key = (bar["x0"] // 2, bar["x1"] // 2)
                streak = self._hdma_bar_streaks.get(key, 0) + 1
                next_streaks[key] = streak
                if hdma_expected_off or streak >= self.stuck_hdma_min_frames:
                    self._emit(
                        out,
                        frame_index=frame_index,
                        kind="stuck_hdma_column",
                        severity="error",
                        message=(
                            f"Stuck HDMA vertical column bar at x={bar['x0']}..{bar['x1']} "
                            f"(width={bar['width']}px, edge_delta={bar['edge_delta']:.1f}, streak={streak}f)"
                        ),
                        bbox=(bar["x0"], hud_y, bar["x1"], h),
                        phase=phase,
                        label=label,
                        emu_frame=emu_frame,
                        frame_path=frame_path,
                        details={**bar, "streak": streak, "hdma_expected_off": hdma_expected_off},
                    )
            self._hdma_bar_streaks = next_streaks
        else:
            self._hdma_bar_streaks.clear()

    def _detect_vertical_column_bars(self, img: Image.Image, y_start: int) -> list[dict[str, Any]]:
        """Find vertically uniform, sharp-edged full-height column bars in playfield."""
        w, h = img.size
        px = img.load()
        ys = list(range(y_start, h, 2))
        n_y = len(ys)
        if n_y < 16:
            return []

        col_mean: list[float] = [0.0] * w
        col_std: list[float] = [0.0] * w
        for x in range(w):
            vals = [_rgb_luma(px[x, y]) for y in ys]
            mean = sum(vals) / n_y
            var = sum((v - mean) ** 2 for v in vals) / n_y
            col_mean[x] = mean
            col_std[x] = math.sqrt(var)

        # Find contiguous runs of abnormally vertically-uniform columns
        bars: list[dict[str, Any]] = []
        x = 1
        while x < w - 1:
            if col_std[x] <= self.stuck_hdma_col_std_max:
                start = x
                while x < w - 1 and col_std[x] <= self.stuck_hdma_col_std_max and abs(col_mean[x] - col_mean[start]) <= 12.0:
                    x += 1
                end = x
                width = end - start
                if self.stuck_hdma_min_width <= width <= w // 2:
                    left_edge = abs(col_mean[start] - col_mean[max(0, start - 2)])
                    right_edge = abs(col_mean[end - 1] - col_mean[min(w - 1, end + 1)])
                    edge_delta = min(left_edge, right_edge)
                    if edge_delta >= self.stuck_hdma_edge_delta:
                        bars.append({
                            "x0": start,
                            "x1": end,
                            "width": width,
                            "mean_luma": round(sum(col_mean[start:end]) / width, 1),
                            "max_col_std": round(max(col_std[start:end]), 2),
                            "edge_delta": round(edge_delta, 1),
                        })
            else:
                x += 1
        return bars

    def inspect_frame(
        self,
        frame_index: int,
        image: Image.Image | bytes | bytearray | Path | str,
        *,
        oam: bytes | bytearray | Sequence[dict[str, Any] | OamEntry] | None = None,
        oam_ext: bytes | bytearray | None = None,
        cgram: bytes | bytearray | Sequence[int] | None = None,
        wram: dict[str, Any] | None = None,
        hud: dict[str, Any] | None = None,
        baseline_image: Image.Image | bytes | bytearray | Path | str | None = None,
        npc_targets: Sequence[dict[str, Any]] | None = None,
        boss_targets: Sequence[dict[str, Any]] | None = None,
        phase: str = "",
        label: str = "",
        emu_frame: int | None = None,
        frame_path: str | None = None,
    ) -> list[PixelAnomaly]:
        """Run all pixel & telemetry detectors on one frame; returns anomalies found."""
        img = _to_rgb_image(image)
        base_img = _to_rgb_image(baseline_image) if baseline_image is not None else None
        wram_d = dict(wram or {})
        self.frames_inspected += 1

        room = wram_d.get("room")
        module = wram_d.get("module")
        same_room = (
            self._prev_room is not None
            and room is not None
            and room == self._prev_room
            and module == self._prev_module
        )

        link_screen_xy: tuple[int, int] | None = None
        if wram_d.get("link_sx") is not None and wram_d.get("link_sy") is not None:
            link_screen_xy = (int(wram_d["link_sx"]), int(wram_d["link_sy"]))
        elif (
            wram_d.get("link_x") is not None
            and wram_d.get("link_y") is not None
            and wram_d.get("cam_x") is not None
            and wram_d.get("cam_y") is not None
        ):
            link_screen_xy = (
                _signed16(int(wram_d["link_x"]) - int(wram_d["cam_x"])),
                _signed16(int(wram_d["link_y"]) - int(wram_d["cam_y"])),
            )

        oam_info: dict[str, Any] | None = None
        if oam is not None:
            oam_info = analyze_oam_frame(
                oam,
                oam_ext=oam_ext,
                link_screen_xy=link_screen_xy,
                link_iframes=int(wram_d.get("link_iframes", 0)),
                bgset1=wram_d.get("bgset1"),
                prev_bgset1=self._prev_bgset1,
                maingfx=wram_d.get("maingfx"),
                prev_maingfx=self._prev_maingfx,
                oam_region_b_cursor=wram_d.get("oam_region_b_cursor"),
                oam_region_c_cursor=wram_d.get("oam_region_c_cursor"),
                same_room=same_room,
            )

        frame_anomalies: list[PixelAnomaly] = []

        if hud and hud.get("idle_gameplay"):
            # Outside the menu $0202 is the active Y selection. Older recorder
            # rows have this field but do not include the persistent Y byte.
            y_field = "saved_y" if "saved_y" in wram_d else "equipped_y"
            x_item = wram_d.get("saved_x")
            if (wram_d.get("binding_version") == 1 and type(x_item) is int
                    and 0 < x_item <= 0xFF and x_item == wram_d.get(y_field)):
                self._emit(frame_anomalies, frame_index=frame_index,
                           kind="duplicate_item_binding", severity="error",
                           message=f"X and Y both hold logical item ${x_item:02X}",
                           phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path,
                           details={"logical_item": x_item, "y_field": y_field})
            for button, halves in hud["slots"].items():
                for half, sample in halves.items():
                    if sample["source_hex"] != sample["uploaded_hex"]:
                        self._emit(frame_anomalies, frame_index=frame_index,
                                   kind="hud_item_tilemap_mismatch", severity="error",
                                   message=f"{button} {half} HUD tilemap differs from the idle upload buffer",
                                   bbox=tuple(sample["bbox"]), phase=phase, label=label,
                                   emu_frame=emu_frame, frame_path=frame_path, details=sample)

        if oam_info is not None:
            self._check_oam_holes(
                img, oam_info, baseline_image=base_img, frame_index=frame_index,
                phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path, out=frame_anomalies,
            )
            self._check_oam_overflow(
                oam_info, frame_index=frame_index,
                phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path, out=frame_anomalies,
            )

        self._check_viewport_and_hud(
            oam_info, wram_d, boss_targets, frame_index=frame_index,
            phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path, out=frame_anomalies,
        )

        self._check_floating_npcs(
            img, oam_info, wram_d, npc_targets, frame_index=frame_index,
            phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path, out=frame_anomalies,
        )

        self._check_palette_black_frozen_hdma(
            img, oam_info, cgram, wram_d, frame_index=frame_index,
            phase=phase, label=label, emu_frame=emu_frame, frame_path=frame_path, out=frame_anomalies,
        )

        # Update cross-frame room/GFX trackers
        if room is not None:
            self._prev_room = room
        if module is not None:
            self._prev_module = module
        if wram_d.get("bgset1") is not None:
            self._prev_bgset1 = int(wram_d["bgset1"])
        if wram_d.get("maingfx") is not None:
            self._prev_maingfx = int(wram_d["maingfx"])

        # Retain anomalous frame image for annotated contact sheets
        if frame_anomalies and len(self._stored_frames) < self.max_stored_anomaly_frames:
            slot = self._stored_frames.get(frame_index)
            if slot is None:
                slot = _StoredFrame(
                    frame_index=frame_index,
                    emu_frame=emu_frame,
                    phase=phase,
                    label=label,
                    image=img.copy(),
                )
                self._stored_frames[frame_index] = slot
            slot.anomalies.extend(frame_anomalies)

        return frame_anomalies

    def inspect_session_frame(
        self,
        session: Any,
        *,
        frame_index: int,
        shot_png: bytes | None = None,
        label: str = "",
        npc_targets: Sequence[dict[str, Any]] | None = None,
        boss_targets: Sequence[dict[str, Any]] | None = None,
        read_cgram: bool = False,
    ) -> list[PixelAnomaly]:
        """Inspect current paused `SceneSession` frame using live screenshot + OAM + WRAM."""
        blob = shot_png if shot_png is not None else session.b.screenshot()
        if not blob:
            return []
        oam = session.b.read_block(0, 544, "SnesSpriteRam")
        cgram = session.b.read_block(0, 512, "SnesCgRam") if read_cgram else None
        low = session.block(0x7E0000, 0x100)
        word = lambda o: low[o] | (low[o + 1] << 8)  # noqa: E731
        gfx_hdr = session.block(0x7E0AA0, 2)
        oam_cursors = session.block(OAM_REGION_B_CURSOR_ADDR, 4)
        iframes = session.r8(0x7E031F)
        wram = {
            "module": low[0x10],
            "submodule": low[0x11],
            "brightness": low[0x13],
            "indoors": low[0x1B],
            "room": word(0xA0),
            "link_x": word(0x22),
            "link_y": word(0x20),
            "link_z": low[0x24],
            "link_iframes": iframes,
            "cam_x": word(0xE2),
            "cam_y": word(0xE8),
            "maingfx": gfx_hdr[0],
            "bgset1": gfx_hdr[1],
            "oam_region_b_cursor": oam_cursors[0] | (oam_cursors[1] << 8),
            "oam_region_c_cursor": oam_cursors[2] | (oam_cursors[3] << 8),
        }
        return self.inspect_frame(
            frame_index,
            blob,
            oam=bytes(oam) if oam else None,
            cgram=bytes(cgram) if cgram else None,
            wram=wram,
            npc_targets=npc_targets,
            boss_targets=boss_targets,
            phase=getattr(session, "phase", ""),
            label=label,
            emu_frame=getattr(session, "frame_count", None),
        )

    def render_anomaly_contact_sheets(
        self,
        out_dir: str | Path,
        *,
        cols: int = 3,
        max_per_sheet: int = 12,
        tile_scale: int = 1,
        prefix: str = "anomaly_contact_sheet",
    ) -> list[Path]:
        """Render annotated PNG contact sheets highlighting every detected anomaly."""
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        stored = [self._stored_frames[k] for k in sorted(self._stored_frames)]
        if not stored:
            return []

        paths: list[Path] = []
        tw = NATIVE_WIDTH * max(1, int(tile_scale))
        th = NATIVE_HEIGHT * max(1, int(tile_scale))
        header_h = 34
        pad = 8

        for sheet_idx in range(0, len(stored), max_per_sheet):
            chunk = stored[sheet_idx : sheet_idx + max_per_sheet]
            n_cols = min(cols, len(chunk))
            n_rows = math.ceil(len(chunk) / n_cols)
            canvas_w = pad + n_cols * (tw + pad)
            canvas_h = pad + n_rows * (th + header_h + pad)
            sheet = Image.new("RGB", (canvas_w, canvas_h), (18, 20, 28))
            draw = ImageDraw.Draw(sheet)

            for idx, item in enumerate(chunk):
                r, c = divmod(idx, n_cols)
                ox = pad + c * (tw + pad)
                oy = pad + r * (th + header_h + pad)

                frame_img = item.image.resize((tw, th), Image.Resampling.NEAREST) if tile_scale > 1 else item.image.copy()
                fdraw = ImageDraw.Draw(frame_img)

                # Draw color-coded anomaly overlays on the frame
                for anom in item.anomalies:
                    color = SEVERITY_COLORS.get(anom.kind, (255, 64, 64))
                    if anom.bbox is not None:
                        x0, y0, x1, y1 = [int(v * tile_scale) for v in anom.bbox]
                        x1 = max(x0 + 1, min(tw - 1, x1))
                        y1 = max(y0 + 1, min(th - 1, y1))
                        fdraw.rectangle([x0, y0, x1, y1], outline=color, width=2)
                        # Small tag badge above/inside box
                        tag_y = max(0, y0 - 11)
                        tag_text = anom.kind.upper()
                        fdraw.rectangle([x0, tag_y, min(tw - 1, x0 + len(tag_text) * 6 + 4), tag_y + 10], fill=color)
                        fdraw.text((x0 + 2, tag_y + 1), tag_text, fill=(0, 0, 0))

                # Header bar above frame tile
                primary = item.anomalies[0]
                badge_color = SEVERITY_COLORS.get(primary.kind, (255, 64, 64))
                draw.rectangle([ox, oy, ox + tw, oy + header_h], fill=(32, 36, 48))
                draw.rectangle([ox, oy, ox + 5, oy + header_h], fill=badge_color)
                kinds = ",".join(sorted({a.kind for a in item.anomalies}))
                title = f"#{item.frame_index}"
                if item.emu_frame is not None:
                    title += f" (f{item.emu_frame})"
                if item.label or item.phase:
                    title += f" {item.label or item.phase}"
                draw.text((ox + 9, oy + 3), title[:38], fill=(240, 244, 255))
                draw.text((ox + 9, oy + 17), f"{kinds}: {primary.message}"[:42], fill=badge_color)

                sheet.paste(frame_img, (ox, oy + header_h))
                draw.rectangle([ox, oy, ox + tw, oy + header_h + th], outline=(70, 78, 96), width=1)

            out_path = target / f"{prefix}_{sheet_idx // max_per_sheet:02d}.png"
            sheet.save(out_path, format="PNG")
            paths.append(out_path)
        return paths

    def render_milestone_contact_sheet(
        self,
        out_path: str | Path,
        *,
        cols: int = 3,
        tile_scale: int = 1,
    ) -> Path | None:
        """Render a clean summary contact sheet of bookmarked milestone stills."""
        if not self._milestones:
            return None
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tw = NATIVE_WIDTH * max(1, int(tile_scale))
        th = NATIVE_HEIGHT * max(1, int(tile_scale))
        header_h = 26
        pad = 8
        n_cols = min(cols, len(self._milestones))
        n_rows = math.ceil(len(self._milestones) / n_cols)
        sheet = Image.new("RGB", (pad + n_cols * (tw + pad), pad + n_rows * (th + header_h + pad)), (18, 22, 30))
        draw = ImageDraw.Draw(sheet)
        for idx, (name, img, subtitle) in enumerate(self._milestones):
            r, c = divmod(idx, n_cols)
            ox = pad + c * (tw + pad)
            oy = pad + r * (th + header_h + pad)
            tile = img.resize((tw, th), Image.Resampling.NEAREST) if tile_scale > 1 else img
            draw.rectangle([ox, oy, ox + tw, oy + header_h], fill=(32, 42, 54))
            text = f"{idx:02d} {name}" + (f" | {subtitle}" if subtitle else "")
            draw.text((ox + 6, oy + 6), text[:40], fill=(220, 245, 255))
            sheet.paste(tile, (ox, oy + header_h))
            draw.rectangle([ox, oy, ox + tw, oy + header_h + th], outline=(80, 100, 120), width=1)
        sheet.save(target, format="PNG")
        return target

    def report(self, *, contact_sheets: Sequence[str | Path] | None = None) -> dict[str, Any]:
        """Build JSON-serializable `pixel_audit.json` payload."""
        by_kind = Counter(a.kind for a in self.anomalies)
        by_severity = Counter(a.severity for a in self.anomalies)
        error_count = by_severity.get("error", 0)
        warning_count = by_severity.get("warning", 0)
        return {
            "version": 1,
            "passed": error_count == 0,
            "summary": {
                "frames_inspected": self.frames_inspected,
                "total_anomalies": len(self.anomalies),
                "errors": error_count,
                "warnings": warning_count,
                "anomalous_frames": len({a.frame_index for a in self.anomalies}),
                "by_kind": dict(sorted(by_kind.items())),
            },
            "contact_sheets": [str(p) for p in (contact_sheets or [])],
            "anomalies": [a.to_dict() for a in self.anomalies],
        }

    def render_markdown(self, *, contact_sheets: Sequence[str | Path] | None = None) -> str:
        rep = self.report(contact_sheets=contact_sheets)
        s = rep["summary"]
        lines = [
            "# Video Pixel-Inspection Audit",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Status | {'PASS' if rep['passed'] else 'FAIL'} |",
            f"| Frames inspected | {s['frames_inspected']} |",
            f"| Errors / Warnings | {s['errors']} / {s['warnings']} ({s['anomalous_frames']} frames) |",
            "",
        ]
        if s["by_kind"]:
            lines.extend(["## Anomalies by Kind", "", "| Kind | Count |", "|---|---:|"])
            for k, v in s["by_kind"].items():
                lines.append(f"| `{k}` | {v} |")
            lines.append("")
        if rep["anomalies"]:
            lines.extend([
                "## Findings (first 30)",
                "",
                "| Frame | Phase | Kind | Severity | Message |",
                "|---:|---|---|---|---|",
            ])
            for a in rep["anomalies"][:30]:
                lines.append(f"| {a['frame_index']} | `{a['phase'] or '-'}` | `{a['kind']}` | {a['severity']} | {a['message']} |")
            lines.append("")
        if rep["contact_sheets"]:
            lines.append("## Contact Sheets\n")
            for p in rep["contact_sheets"]:
                lines.append(f"- `{p}`")
            lines.append("")
        return "\n".join(lines)

    def write_reports(
        self,
        out_dir: str | Path,
        *,
        json_name: str = "pixel_audit.json",
        md_name: str = "pixel_audit.md",
        render_sheets: bool = True,
        sheet_cols: int = 3,
    ) -> dict[str, Any]:
        """Write `pixel_audit.json`, `pixel_audit.md`, and annotated anomaly contact sheets."""
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        sheets = self.render_anomaly_contact_sheets(target, cols=sheet_cols) if render_sheets else []
        milestone_sheet = self.render_milestone_contact_sheet(target / "milestone_contact_sheet.png", cols=sheet_cols)
        rep = self.report(contact_sheets=sheets)
        if milestone_sheet is not None:
            rep["milestone_contact_sheet"] = str(milestone_sheet)
        json_path = target / json_name
        md_path = target / md_name
        json_path.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        md_path.write_text(self.render_markdown(contact_sheets=sheets), encoding="utf-8")
        rep["json_path"] = str(json_path)
        rep["md_path"] = str(md_path)
        return rep


class TelemetryRecorder:
    """Lightweight JSONL writer for paired OAM + WRAM snapshots during native AVI runs.

    Avoids per-frame `SCREENSHOT` socket overhead across 4000-5500 frame captures:
    record compact OAM/WRAM snapshots while Mesen records native 256x224 AVI+WAV,
    then join them offline via `audit_video_with_telemetry(avi, jsonl, out_dir)`.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("w", encoding="utf-8")
        self.count = 0

    def close(self) -> None:
        if self._fh and not self._fh.closed:
            self._fh.close()

    def __enter__(self) -> "TelemetryRecorder":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def write_snapshot(
        self,
        *,
        video_frame: int | None = None,
        emu_frame: int | None = None,
        phase: str = "",
        label: str = "",
        oam: bytes | bytearray | None = None,
        oam_ext: bytes | bytearray | None = None,
        cgram: bytes | bytearray | None = None,
        wram: dict[str, Any] | None = None,
        hud: dict[str, Any] | None = None,
        npc_targets: Sequence[dict[str, Any]] | None = None,
        boss_targets: Sequence[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        row: dict[str, Any] = {
            "video_frame": video_frame,
            "emu_frame": emu_frame,
            "phase": phase,
            "label": label,
            "wram": dict(wram or {}),
        }
        if hud is not None:
            row["hud"] = hud
        if oam is not None:
            row["oam_b64"] = base64.b64encode(bytes(oam)).decode("ascii")
        if oam_ext is not None:
            row["oam_ext_b64"] = base64.b64encode(bytes(oam_ext)).decode("ascii")
        if cgram is not None:
            row["cgram_b64"] = base64.b64encode(bytes(cgram)).decode("ascii")
        if npc_targets:
            row["npc_targets"] = list(npc_targets)
        if boss_targets:
            row["boss_targets"] = list(boss_targets)
        self._fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        self.count += 1
        return row

    def sample_lakesnes_hud(self, runtime: Any, *, buttons: str, label: str = "") -> dict[str, Any]:
        """Observe the current LakeSnes frame after a recorded controller step.

        Call once per hardware frame for an activation or transfer window. A row
        describes the current upload buffer and destination, which can legitimately
        differ during a staged upload. Keep the input tape and the source PNGs.
        """
        scene = runtime.scene_dump()
        ppu = scene["ppu"]
        low = scene["wram"]
        save = scene["save"]
        dest = int.from_bytes(low[0x219:0x21B], "little")
        hud_buffer = runtime.read_wram_block(0x7EC700, 0xBA)
        image = Image.frombytes("RGBA", (256, 224), scene["rgba"])
        slots = {}
        # Menu/menu_hud_codex.asm and menu_hud.asm use columns 24/27 in
        # HUD row 1. The second tile row is 32 words below the first.
        for button, col in (("X", 24), ("Y", 27)):
            halves = {}
            for name, row in (("top", 1), ("bottom", 2)):
                offset = row * 32 + col
                address = (dest + offset) & 0x7FFF
                source = hud_buffer[2 * offset:2 * offset + 4]
                uploaded = scene["vram"][2 * address:2 * address + 4]
                # Fixed on-screen rectangle of the normal two-slot HUD. Keep
                # these pixels even on transitions: PPU scroll can move the HUD.
                x = col * 8
                y = 23 + 8 * (row - 1)
                box = (x, y, x + 16, y + 8)
                halves[name] = dict(vram_word=address, source_hex=source.hex(),
                                    uploaded_hex=uploaded.hex(), matches=source == uploaded,
                                    bbox=box, rgba_sha256=hashlib.sha256(image.crop(box).tobytes()).hexdigest())
            slots[button] = halves
        wram = dict(module=low[0x10], submodule=low[0x11], brightness=low[0x13],
                    room=int.from_bytes(low[0xA0:0xA2], "little"), area=low[0x8A],
                    link_z=low[0x24], link_state=low[0x5D], jump_timer=low[0x46],
                    binding_version=save[0x3B9], saved_y=save[0x3BA], saved_x=save[0x3BB],
                    equipped_y=low[0x202],
                    action=low[0x2B5], action_button=low[0x2B6],
                    ancilla_types=list(low[0xC4A:0xC54]), hud_stage=low[0x23A],
                    hud_update=low[0x16])
        idle_gameplay = (low[0x10] in (7, 9, 11) and low[0x11] == 0 and low[0x13] == 15
                         and low[0x16] == 0 and low[0x23A] == 0 and dest == 0x6040
                         and ppu["brightness"] == 15 and not ppu["forced_blank"]
                         and ppu["bg_tilemap_adr"][2] == 0x6000 and ppu["tm"] & 4 != 0)
        hud = dict(rom_sha256=runtime.rom_sha256, buttons=buttons, slots=slots, idle_gameplay=idle_gameplay,
                   ppu=ppu, viewport_rgba_sha256=hashlib.sha256(scene["rgba"]).hexdigest())
        return self.write_snapshot(emu_frame=runtime.frames_run, label=label, wram=wram,
                                   oam=scene["oam"], cgram=scene["cgram"], hud=hud)

    def sample_session(
        self,
        session: Any,
        *,
        video_frame: int | None = None,
        phase: str | None = None,
        label: str = "",
        include_oam: bool = True,
        include_cgram: bool = False,
        npc_targets: Sequence[dict[str, Any]] | None = None,
        boss_targets: Sequence[dict[str, Any]] | None = None,
        extra_wram: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Batch-read low WRAM + $0AA0/$0AA1 + $0FE2/$0FE4 + optional OAM/CGRAM."""
        low = session.block(0x7E0000, 0x100)
        word = lambda o: low[o] | (low[o + 1] << 8)  # noqa: E731
        gfx_hdr = session.block(0x7E0AA0, 2)
        oam_cursors = session.block(OAM_REGION_B_CURSOR_ADDR, 4)
        iframes = session.r8(0x7E031F)
        wram: dict[str, Any] = {
            "module": low[0x10],
            "submodule": low[0x11],
            "brightness": low[0x13],
            "indoors": low[0x1B],
            "room": word(0xA0),
            "area": low[0x8A],
            "link_x": word(0x22),
            "link_y": word(0x20),
            "link_z": low[0x24],
            "link_dir": low[0x2F],
            "link_iframes": iframes,
            "cam_x": word(0xE2),
            "cam_y": word(0xE8),
            "maingfx": gfx_hdr[0],
            "bgset1": gfx_hdr[1],
            "oam_region_b_cursor": oam_cursors[0] | (oam_cursors[1] << 8),
            "oam_region_c_cursor": oam_cursors[2] | (oam_cursors[3] << 8),
        }
        if extra_wram:
            wram.update(extra_wram)
        oam = bytes(session.b.read_block(0, 544, "SnesSpriteRam")) if include_oam else None
        cgram = bytes(session.b.read_block(0, 512, "SnesCgRam")) if include_cgram else None
        return self.write_snapshot(
            video_frame=video_frame,
            emu_frame=getattr(session, "frame_count", None),
            phase=phase if phase is not None else getattr(session, "phase", ""),
            label=label,
            oam=oam,
            cgram=cgram,
            wram=wram,
            npc_targets=npc_targets,
            boss_targets=boss_targets,
        )


def load_telemetry_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Load paired OAM/WRAM telemetry rows from JSONL."""
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def audit_video_with_telemetry(
    video_path: str | Path,
    telemetry: str | Path | Sequence[dict[str, Any]] | None,
    out_dir: str | Path,
    *,
    sample_every: int = 1,
    first_emu_frame: int | None = None,
    max_frames: int | None = None,
    inspector: VideoPixelInspector | None = None,
) -> dict[str, Any]:
    """Stream frames from native 256x224 AVI (or MP4) and join with OAM/WRAM telemetry.

    Each telemetry row is matched by `video_frame` when present, or else by
    `emu_frame - first_emu_frame` (defaulting `first_emu_frame` to the earliest
    recorded `emu_frame` in `telemetry`). Frames with telemetry run ALL 5 OAM +
    pixel detectors; untagged frames still run pixel-level detectors when sampled.
    """
    vpath = Path(video_path)
    if not vpath.is_file():
        raise FileNotFoundError(f"video file not found: {vpath}")
    insp = inspector or VideoPixelInspector()

    rows: list[dict[str, Any]] = []
    if isinstance(telemetry, (str, Path)):
        rows = load_telemetry_jsonl(telemetry)
    elif telemetry is not None:
        rows = list(telemetry)

    by_vframe: dict[int, dict[str, Any]] = {}
    if rows:
        base_emu = first_emu_frame
        if base_emu is None:
            emu_vals = [int(r["emu_frame"]) for r in rows if r.get("emu_frame") is not None]
            base_emu = min(emu_vals) if emu_vals else 0
        for row in rows:
            vf = row.get("video_frame")
            if vf is None and row.get("emu_frame") is not None:
                vf = int(row["emu_frame"]) - int(base_emu)
            if vf is not None and int(vf) >= 0:
                by_vframe[int(vf)] = row

    ffmpeg = _tool("ffmpeg")
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(vpath),
        "-vf", f"scale={NATIVE_WIDTH}:{NATIVE_HEIGHT}:flags=neighbor",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    frame_bytes = NATIVE_WIDTH * NATIVE_HEIGHT * 3
    # stderr goes to a temp file (never an unread PIPE, which can deadlock).
    stderr_file = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr_file)
    assert proc.stdout is not None
    idx = 0
    matched = 0
    reached_eof = False
    trailing_bytes = 0
    # Carry forward transition/context WRAM fields across untagged intermediate frames
    # when telemetry_every > 1 so fades/door-scrolls/beams do not fire false positives.
    _CARRY_KEYS = ("module", "submodule", "brightness", "allow_hdma_column", "hud_height", "room", "area")
    last_context: dict[str, Any] = {}
    last_phase: str = ""
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                reached_eof = True
                trailing_bytes = len(buf)
                break
            row = by_vframe.get(idx)
            if row is not None:
                row_wram = row.get("wram") or {}
                for ck in _CARRY_KEYS:
                    if ck in row_wram:
                        last_context[ck] = row_wram[ck]
                if row.get("phase"):
                    last_phase = str(row["phase"])
            should_inspect = (row is not None) or (idx % max(1, sample_every) == 0)
            if should_inspect:
                img = Image.frombytes("RGB", (NATIVE_WIDTH, NATIVE_HEIGHT), buf)
                if row is not None:
                    matched += 1
                    oam = base64.b64decode(row["oam_b64"]) if row.get("oam_b64") else row.get("oam")
                    oam_ext = base64.b64decode(row["oam_ext_b64"]) if row.get("oam_ext_b64") else row.get("oam_ext")
                    cgram = base64.b64decode(row["cgram_b64"]) if row.get("cgram_b64") else row.get("cgram")
                    insp.inspect_frame(
                        idx,
                        img,
                        oam=oam,
                        oam_ext=oam_ext,
                        cgram=cgram,
                        wram=row.get("wram"), hud=row.get("hud"),
                        npc_targets=row.get("npc_targets"),
                        boss_targets=row.get("boss_targets"),
                        phase=str(row.get("phase", "")),
                        label=str(row.get("label", "")),
                        emu_frame=row.get("emu_frame"),
                    )
                else:
                    insp.inspect_frame(
                        idx,
                        img,
                        wram=dict(last_context) if last_context else None,
                        phase=last_phase or "video",
                    )
            idx += 1
            if max_frames is not None and idx >= max_frames:
                break
    finally:
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                try:
                    pipe.close()
                except OSError:
                    pass
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=30)
        stderr_file.seek(0)
        ffmpeg_stderr = stderr_file.read().decode("utf-8", "replace").strip()
        stderr_file.close()

    # A video that was never (fully) decoded is a failed audit, never a pass.
    decode_errors: list[str] = []
    if reached_eof and proc.returncode != 0:
        decode_errors.append(f"ffmpeg exited {proc.returncode}: {ffmpeg_stderr[-500:] or '(no stderr)'}")
    if trailing_bytes:
        decode_errors.append(f"truncated final frame ({trailing_bytes} of {frame_bytes} bytes)")
    if idx == 0:
        decode_errors.append("0 video frames decoded")
    if rows and matched == 0:
        decode_errors.append(f"telemetry given ({len(rows)} rows) but 0 frames matched")

    rep = insp.write_reports(out_dir)
    rep["video_frames_decoded"] = idx
    rep["telemetry_frames_matched"] = matched
    rep["decode_errors"] = decode_errors
    if decode_errors:
        rep["passed"] = False
        json_path = Path(rep["json_path"])
        on_disk = json.loads(json_path.read_text(encoding="utf-8"))
        on_disk.update(passed=False, decode_errors=decode_errors,
                       video_frames_decoded=idx, telemetry_frames_matched=matched)
        json_path.write_text(json.dumps(on_disk, indent=2) + "\n", encoding="utf-8")
    return rep


def audit_video_file(
    video_path: str | Path,
    out_dir: str | Path,
    *,
    sample_every: int = 1,
    max_frames: int | None = None,
    inspector: VideoPixelInspector | None = None,
) -> dict[str, Any]:
    """Extract frames from an MP4/AVI via ffmpeg (downscaled to 256x224) and run pixel inspection."""
    return audit_video_with_telemetry(
        video_path,
        None,
        out_dir,
        sample_every=sample_every,
        max_frames=max_frames,
        inspector=inspector,
    )


def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export 3x 768x672 MP4 videos and run pixel-inspection audits.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    enc = sub.add_parser("encode", help="encode a directory of PNG frames to crisp 3x 768x672 @ 60fps MP4")
    enc.add_argument("frames_dir", type=Path)
    enc.add_argument("out_mp4", type=Path)
    enc.add_argument("--fps", type=int, default=DEFAULT_VIDEO_FPS)
    enc.add_argument("--scale", type=int, default=DEFAULT_VIDEO_SCALE)
    enc.add_argument("--wav", type=Path, default=None)

    aud = sub.add_parser("audit-video", help="run pixel-inspection audit on an MP4/AVI video")
    aud.add_argument("video", type=Path)
    aud.add_argument("--out", type=Path, required=True)
    aud.add_argument("--telemetry", type=Path, default=None, help="paired OAM/WRAM telemetry JSONL")
    aud.add_argument("--first-emu-frame", type=int, default=None)
    aud.add_argument("--sample-every", type=int, default=1)
    aud.add_argument("--max-frames", type=int, default=None)

    prb = sub.add_parser("probe", help="run ffprobe summary on a video file")
    prb.add_argument("video", type=Path)

    args = ap.parse_args(argv)
    if args.cmd == "encode":
        rep = export_mp4_from_frames(args.frames_dir, args.out_mp4, fps=args.fps, scale=args.scale, wav_path=args.wav)
        print(json.dumps(rep, indent=2))
        return 0
    if args.cmd == "probe":
        print(json.dumps(probe_video(args.video), indent=2))
        return 0
    rep = audit_video_with_telemetry(
        args.video,
        args.telemetry,
        args.out,
        sample_every=args.sample_every,
        first_emu_frame=args.first_emu_frame,
        max_frames=args.max_frames,
    )
    print(json.dumps({"passed": rep["passed"], "summary": rep["summary"], "json_path": rep["json_path"],
                      "decode_errors": rep.get("decode_errors", [])}, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
