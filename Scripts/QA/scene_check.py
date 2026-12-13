#!/usr/bin/env python3
"""Native scene capture and check: is what the player sees on screen right?

One capture step for every playtest lane. At chosen frames it takes the raw
256x224 picture together with VRAM, CGRAM, OAM, the PPU registers and WRAM from
the same paused frame (LakeSnes or Mesen2-OOS), then checks:

1. capture   nearest-neighbour 2x/3x PNGs (never smoothed); the label strip
             names the cart SHA, frame, room/area and Link's position.
2. oam       drawn OAM entries outside x 0..255 / y 24..216 (AGENTS.md rule 4)
             or under the HUD; live sprite slots that are on screen but draw no
             OAM; placed room/area sprites (z3ed list) on screen but not loaded.
3. pixels    each drawn OAM tile is decoded from VRAM (4bpp) with its CGRAM
             row. Per Page-1 slot the VRAM contents are matched against every
             ROM sprite sheet. A live sprite whose rule needs slot X sheet S
             while VRAM holds Y is `wrong_sheet` (the dungeon_sprite_art "needs
             slot X, loaded Y" class, checked at runtime). A drawn tile that
             differs from the loaded sheet in some rows only is `half_loaded`;
             blank VRAM under a drawn tile whose sheet has art is
             `unloaded_tile`; a drawn tile whose used colours are all black in
             its CGRAM row is `palette_row_black`; a live sprite whose OAM never
             uses its $0F50 palette row is `palette_row_mismatch`.
4. viewport  the subject (Link, or --subject SPRITE_ID) inside the visible and
             safe frames; live sprites cut by the screen edge.
5. sheet     <=4 panels, >=768 px wide: the full frame at 3x boxed by
             severity plus up to three 6x crops on findings; findings.json.

Never writes a ROM: carts are read as bytes; LakeSnes runs them in memory.
Only controller input reaches the console during `capture` (the driver's
write helpers are replaced, as in the lanes' pilot.py drivers).

  scene_check.py capture --rom CART --state STATE.bin [--tape TAPE.json] --at 0,120 --out DIR
  scene_check.py capture --rom CART --sram SAVE.srm --boot --tape TAPE.json --at 900 --out DIR
  scene_check.py analyze DIR/f000120.scene.gz [--rom CART] [--out DIR]
  scene_check.py selftest

Run `capture` under `native_session.py run --lane lakesnes` so the input
receipt is recorded (see Scripts/QA/CAMPAIGN.md "Check a scene").
Exit codes: 0 no error findings, 1 error findings, 2 usage/input problem.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]
for _p in (QA_DIR, REPO_ROOT / "Scripts" / "Tools", REPO_ROOT / "Scripts" / "Build"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

from video_pixel_inspector import OamEntry, decode_oam  # noqa: E402

SCHEMA = "oos.scene-check.v1"
W, H = 256, 224
VISIBLE = (0, 24, 256, 216)     # AGENTS.md rule 4: OAM 0..255 x 24..216
SAFE = (16, 40, 240, 200)       # subject inset: one 16 px tile from each edge
HUD_BOTTOM = 24
DEFAULT_OBSEL_BASE = 0x4000     # ALTTP OBSEL=$02: OBJ base word $4000, page 1 at $5000
DEFAULT_OBSEL_PAGE1 = 0x5000

# WRAM ($7E0000-$7E1FFF) fields
MODULE, SUBMODULE, INDOORS = 0x10, 0x11, 0x1B
LINK_Y, LINK_X, LINK_Z = 0x20, 0x22, 0x24
AREA, ROOM = 0x8A, 0xA0
CAM_X, CAM_Y = 0xE2, 0xE8
SPRSET1 = 0x0AA3
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_STATE, SPR_ID, SPR_SUB, SPR_OAMCOUNT = 0x0DD0, 0x0E20, 0x0E30, 0x0E40
SPR_PROPS, SPR_Z, SPR_LAYER = 0x0F50, 0x0F70, 0x0F20
SAVE_BASE = 0x7EF000            # SRAM mirror copied for labels ($7EF000-$7EF4FF)

SEV_RANK = {"error": 0, "warn": 1, "info": 2}
SEV_COLOR = {"error": (255, 40, 40), "warn": (255, 200, 0), "info": (80, 200, 255)}


# --------------------------------------------------------------------------- dump

@dataclass
class SceneDump:
    """Everything one paused frame shows, from one backend, in one file."""

    rgba: bytes                       # 256*224*4
    vram: bytes                       # 64 KiB
    cgram: bytes                      # 512 B (256 BGR555 words, little endian)
    oam: bytes                        # 544 B (512 low + 32 high)
    wram: bytes                       # $7E0000-$7E1FFF
    save: bytes = b""                 # $7EF000-$7EF4FF
    ppu: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def u8(self, addr: int) -> int:
        return self.wram[addr]

    def u16(self, addr: int) -> int:
        return self.wram[addr] | (self.wram[addr + 1] << 8)

    def to_bytes(self) -> bytes:
        doc = {"schema": SCHEMA, "meta": self.meta, "ppu": self.ppu}
        for key in ("rgba", "vram", "cgram", "oam", "wram", "save"):
            doc[key] = base64.b64encode(getattr(self, key)).decode()
        return gzip.compress(json.dumps(doc).encode(), mtime=0)

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.to_bytes())
        return path

    @classmethod
    def read(cls, path: Path) -> "SceneDump":
        return cls.from_bytes(Path(path).read_bytes())

    @classmethod
    def from_bytes(cls, data: bytes) -> "SceneDump":
        doc = json.loads(gzip.decompress(data))
        if doc.get("schema") != SCHEMA:
            raise ValueError(f"Not a {SCHEMA} dump")
        raw = {k: base64.b64decode(doc[k]) for k in ("rgba", "vram", "cgram", "oam", "wram", "save")}
        return cls(ppu=doc.get("ppu", {}), meta=doc.get("meta", {}), **raw)

    def image(self) -> Image.Image:
        return Image.frombytes("RGBA", (W, H), self.rgba).convert("RGB")


def capture_lakesnes(rt: Any, meta: dict[str, Any]) -> SceneDump:
    """Read one paused LakeSnes frame (LakeSnesRuntime.scene_dump hook)."""
    raw = rt.scene_dump()
    meta = dict(meta, backend="lakesnes", cart_sha256=hashlib.sha256(rt.rom_bytes).hexdigest())
    return SceneDump(meta=meta, **raw)


def capture_mesen(bridge: Any, png: bytes, meta: dict[str, Any]) -> SceneDump:
    """Read one paused Mesen2-OOS frame through the socket bridge.

    `png` is the bridge screenshot of the same paused frame. Mesen exposes no
    OBSEL register here, so the ALTTP default ($4000/$5000) is recorded.
    """
    def block(memtype: str, addr: int, length: int) -> bytes:
        out = b""
        while len(out) < length:
            n = min(0x8000, length - len(out))
            out += bytes(bridge.read_block(addr + len(out), n, memtype))
        return out

    img = Image.open(io.BytesIO(png)).convert("RGBA")
    img = _normalize_mesen_frame(img)
    wram = block("wram", 0, 0x2000)
    save = block("wram", SAVE_BASE - 0x7E0000, 0x500)
    oam = block("oam", 0, 544)
    return SceneDump(
        rgba=img.tobytes(), vram=block("vram", 0, 0x10000), cgram=block("cgram", 0, 512),
        oam=oam, wram=wram, save=save,
        ppu={"obj_tile_adr1": DEFAULT_OBSEL_BASE, "obj_tile_adr2": DEFAULT_OBSEL_PAGE1, "source": "alttp-default"},
        meta=dict(meta, backend="mesen2-oos"),
    )


def _normalize_mesen_frame(img: Image.Image) -> Image.Image:
    w, h = img.size
    if (w, h) == (W, H):
        return img
    if w % W == 0 and h % H == 0 and w // W == h // H:
        return img.resize((W, H), Image.NEAREST)
    if w == W and h in (239, 240):          # overscan frame: picture rows 1..224
        return img.crop((0, 1, W, 1 + H)) if h == 239 else img.crop((0, 8, W, 8 + H))
    if w == 2 * W and h in (478, 480):
        return _normalize_mesen_frame(img.resize((W, h // 2), Image.NEAREST))
    raise ValueError(f"unexpected Mesen frame size {w}x{h}")


# --------------------------------------------------------------------------- decode

def decode_vram_tile(vram: bytes, word_addr: int) -> tuple[int, ...]:
    """4bpp 8x8 tile at a VRAM word address -> 64 colour indexes (0..15)."""
    base = (word_addr & 0x7FFF) * 2
    b = vram[base:base + 32]
    if len(b) < 32:
        b = (vram + vram)[base:base + 32]
    px = []
    for y in range(8):
        p0, p1, p2, p3 = b[2 * y], b[2 * y + 1], b[16 + 2 * y], b[17 + 2 * y]
        for x in range(8):
            s = 7 - x
            px.append(((p0 >> s) & 1) | (((p1 >> s) & 1) << 1) | (((p2 >> s) & 1) << 2) | (((p3 >> s) & 1) << 3))
    return tuple(px)


def canon3(px: Iterable[int]) -> tuple[int, ...]:
    """3bpp view of a 4bpp tile (ALTTP loads 3bpp sheets with bit 3 = 0 or = any)."""
    return tuple(v & 7 for v in px)


def bgr555(word: int) -> tuple[int, int, int]:
    r, g, b = word & 0x1F, (word >> 5) & 0x1F, (word >> 10) & 0x1F
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))


def cgram_word(cgram: bytes, index: int) -> int:
    return cgram[index * 2] | (cgram[index * 2 + 1] << 8)


def obj_tile_word(ppu: dict[str, Any], tile: int, name_table: int) -> int:
    base = int(ppu.get("obj_tile_adr1", DEFAULT_OBSEL_BASE))
    page1 = int(ppu.get("obj_tile_adr2", DEFAULT_OBSEL_PAGE1))
    return ((page1 if name_table else base) + tile * 16) & 0x7FFF


def entry_tiles(e: OamEntry) -> list[tuple[int, int, int]]:
    """(tile number, screen x, screen y) of each 8x8 in an OAM entry, flips applied to layout."""
    ytop = e.y - 256 if e.y >= 0xF0 else e.y
    n = 2 if e.large else 1
    out = []
    for r in range(n):
        for c in range(n):
            col = (n - 1 - c) if e.hflip else c
            row = (n - 1 - r) if e.vflip else r
            tile = ((e.tile & 0xF0) + row * 16 + ((e.tile + col) & 0x0F)) & 0xFF
            out.append((tile, e.x + c * 8, ytop + r * 8))
    return out


def flip(px: tuple[int, ...], h: bool, v: bool) -> tuple[int, ...]:
    if not h and not v:
        return px
    out = [0] * 64
    for y in range(8):
        for x in range(8):
            out[y * 8 + x] = px[(7 - y if v else y) * 8 + (7 - x if h else x)]
    return tuple(out)


# --------------------------------------------------------------------------- ROM sheets

class SheetIndex:
    """3bpp sprite sheets of one cart, for matching VRAM slot contents."""

    def __init__(self, rom: bytes):
        import scene_intent_common as sic
        self.rom = rom
        self.sheets: dict[int, list[tuple[int, ...]]] = {}
        for sid, chars in sic.decode_sheet_chars(rom).items():
            if sic.bpp_of_sheet(sid) == 3 and len(chars) >= 64:
                self.sheets[sid] = [tuple(c) for c in chars[:64]]
        self.by_char: dict[tuple[int, ...], set[tuple[int, int]]] = {}
        for sid, chars in self.sheets.items():
            for i, c in enumerate(chars):
                if any(c):
                    self.by_char.setdefault(c, set()).add((sid, i))

    def blockset(self, spriteset: int) -> list[int]:
        off = 0x005B57 + spriteset * 4  # SheetsTable_AA3 ($00:DB57)
        raw = self.rom[off:off + 4]
        return [(b + 0x73) if b else 0 for b in raw]

    def slot_holds(self, chars: list[tuple[int, ...]]) -> tuple[int | None, int, int]:
        """Best ROM sheet for 64 VRAM chars: (sheet, matching non-blank chars, non-blank chars)."""
        nonblank = sum(1 for c in chars if any(c))
        best, score = None, 0
        for sid, sheet in self.sheets.items():
            s = sum(1 for a, b in zip(chars, sheet) if any(a) and a == b)
            if s > score:
                best, score = sid, s
        return best, score, nonblank


# --------------------------------------------------------------------------- analysis

@dataclass
class Finding:
    check: str
    kind: str
    severity: str
    message: str
    bbox: list[int] | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"check": self.check, "kind": self.kind, "severity": self.severity,
                "message": self.message, "bbox": self.bbox, "details": self.details}


def _signed16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


def _intersect(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(a, b) -> bool:
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def scene_context(d: SceneDump) -> dict[str, Any]:
    cam_x, cam_y = d.u16(CAM_X), d.u16(CAM_Y)
    lx, ly = d.u16(LINK_X), d.u16(LINK_Y)
    indoors = bool(d.u8(INDOORS))
    ctx = {
        "module": d.u8(MODULE), "submodule": d.u8(SUBMODULE), "indoors": indoors,
        "room": d.u16(ROOM) if indoors else None, "area": None if indoors else d.u8(AREA),
        "link_world": [lx, ly], "link_screen": [_signed16((lx - cam_x) & 0xFFFF), _signed16((ly - cam_y) & 0xFFFF)],
        "link_z": _signed16(d.u16(LINK_Z)), "camera": [cam_x, cam_y], "spriteset": d.u8(SPRSET1),
    }
    ctx["where"] = f"room ${ctx['room']:03X}" if indoors else f"area ${ctx['area']:02X}"
    return ctx


def live_sprites(d: SceneDump, ctx: dict[str, Any]) -> list[dict[str, Any]]:
    cam_x, cam_y = ctx["camera"]
    out = []
    for k in range(16):
        state = d.u8(SPR_STATE + k)
        if state == 0:
            continue
        x = d.u8(SPR_X + k) | (d.u8(SPR_XH + k) << 8)
        y = d.u8(SPR_Y + k) | (d.u8(SPR_YH + k) << 8)
        z = d.u8(SPR_Z + k)
        sx = _signed16((x - cam_x) & 0xFFFF)
        sy = _signed16((y - cam_y - z) & 0xFFFF)
        out.append({"slot": k, "id": d.u8(SPR_ID + k), "subtype": d.u8(SPR_SUB + k), "state": state,
                    "x": x, "y": y, "z": z, "sx": sx, "sy": sy, "palette": (d.u8(SPR_PROPS + k) >> 1) & 7,
                    "oam_count": d.u8(SPR_OAMCOUNT + k) & 0x1F, "box": [sx - 8, sy - 16, sx + 24, sy + 24]})
    return out


_REGISTRY: list[Any] = []


def _sprite_name(sid: int, sub: int = 0) -> str:
    try:
        import oracle_sprite_registry as osr
        if not _REGISTRY:
            _REGISTRY.append(osr.load_oracle_sprite_registry())
        rec = osr.resolve_oracle_sprite(_REGISTRY[0], sid, subtype=sub) or {}
        for key in ("oracle_name", "display_name", "name", "vanilla_name"):
            if rec.get(key):
                return str(rec[key])
    except Exception:
        pass
    return f"sprite ${sid:02X}"


def drawn_entries(d: SceneDump) -> list[OamEntry]:
    return [e for e in decode_oam(d.oam) if e.visible]


def _declared_invisible(s: dict[str, Any], invisible: frozenset) -> bool:
    for sid, sub, xy in invisible:
        if sid != s["id"] or (sub is not None and sub != s["subtype"]):
            continue
        if xy is None or (abs(xy[0] - s["x"]) <= 16 and abs(xy[1] - s["y"]) <= 16):
            return True
    return False


def check_oam(d: SceneDump, ctx, sprites, entries, placed=None, invisible=frozenset()) -> list[Finding]:
    out: list[Finding] = []
    for e in entries:
        box = list(e.bbox)
        if not _intersect(box, (0, 0, W, H)):
            continue
        if not _inside(box, VISIBLE):
            edges = [n for n, bad in (("left", box[0] < 0), ("top", box[1] < VISIBLE[1]),
                                      ("right", box[2] > W), ("bottom", box[3] > VISIBLE[3])) if bad]
            hud = box[1] < HUD_BOTTOM
            out.append(Finding("oam", "under_hud" if hud and edges == ["top"] else "oam_outside_visible", "warn",
                               f"OAM[{e.index}] tile ${e.tile:02X} at ({e.x},{box[1]}) leaves the visible frame "
                               f"({','.join(edges)})", [max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])],
                               {"oam": e.to_dict(), "edges": edges}))
    page1 = [e for e in entries if e.name_table == 1]
    for s in sprites:
        on_screen = _intersect(s["box"], VISIBLE) and _inside([s["sx"], s["sy"], s["sx"] + 16, s["sy"] + 16], (0, 0, W, H))
        if not on_screen:
            continue
        near = [e for e in page1 if _intersect(e.bbox, s["box"])]
        near0 = [e for e in entries if e.name_table == 0 and e.tile >= 0x80 and _intersect(e.bbox, s["box"])]
        if not near and not near0:
            if _declared_invisible(s, invisible):
                out.append(Finding("oam", "not_drawn_expected", "info",
                                   f"slot {s['slot']} ${s['id']:02X}.{s['subtype']} draws nothing (declared invisible)",
                                   _clip(s["box"]), {"sprite": s}))
                continue
            out.append(Finding("oam", "not_drawn", "warn",
                               f"slot {s['slot']} {_sprite_name(s['id'], s['subtype'])} (${s['id']:02X}) is on screen "
                               f"at ({s['sx']},{s['sy']}) but draws no OAM", _clip(s["box"]), {"sprite": s}))
    for p in placed or []:
        sx, sy = p["sx"], p["sy"]
        if not _inside([sx, sy, sx + 16, sy + 16], VISIBLE):
            continue
        if any(abs(s["x"] - p["x"]) <= 24 and abs(s["y"] - p["y"]) <= 24 for s in sprites):
            continue
        if any(_intersect(e.bbox, [sx - 4, sy - 8, sx + 20, sy + 20]) for e in page1):
            continue
        out.append(Finding("oam", "placed_not_loaded", "info",
                           f"placed {p.get('name', '')} (${p['id']:02X}) at ({sx},{sy}) has no live slot or OAM "
                           f"(killed, flagged, phase-gated or not spawned)", _clip([sx, sy, sx + 16, sy + 16]), {"placed": p}))
    return out


def _clip(b):
    x0, y0 = min(max(0, b[0]), W - 1), min(max(0, b[1]), H - 1)
    return [x0, y0, max(x0 + 1, min(W, b[2])), max(y0 + 1, min(H, b[3]))]


def check_pixels(d: SceneDump, ctx, sprites, entries, index: SheetIndex | None) -> tuple[list[Finding], dict[str, Any]]:
    out: list[Finding] = []
    info: dict[str, Any] = {"slots": [], "tiles_checked": 0}
    vram, cgram, ppu = d.vram, d.cgram, d.ppu
    page1 = int(ppu.get("obj_tile_adr2", DEFAULT_OBSEL_PAGE1))
    slot_chars = [[canon3(decode_vram_tile(vram, page1 + (s * 64 + i) * 16)) for i in range(64)] for s in range(4)]
    expected = index.blockset(ctx["spriteset"]) if index else [None] * 4
    holds: list[int | None] = [None] * 4
    for s in range(4):
        row = {"slot": s, "blockset_sheet": expected[s]}
        if index:
            best, score, nonblank = index.slot_holds(slot_chars[s])
            holds[s] = best if score >= max(4, nonblank // 4) else None
            row.update({"vram_sheet": holds[s], "match": score, "nonblank": nonblank})
            if holds[s] is not None and expected[s] and holds[s] != expected[s]:
                out.append(Finding("pixels", "slot_override", "info",
                                   f"slot {s}: blockset ${ctx['spriteset']:02X} lists sheet ${expected[s]:02X}, "
                                   f"VRAM holds ${holds[s]:02X} ({score}/{nonblank} chars): runtime sheet swap", None,
                                   {"slot": s, "blockset_sheet": expected[s], "vram_sheet": holds[s]}))
        info["slots"].append(row)

    # wrong sheet for a live sprite (runtime form of "needs slot X, loaded Y")
    if index:
        try:
            import check_sprite_sheet_compat as cssc
        except Exception:  # pragma: no cover - optional rule table
            cssc = None
        scope = "dungeon" if ctx["indoors"] else "ow"
        context_id = ctx["room"] if ctx["indoors"] else ctx["area"]
        for s in sprites:
            if cssc is None:
                break
            try:
                req = cssc._resolve_sprite_requirement(s["id"], scope, context_id, -1, ctx["spriteset"],
                                                       [x or 0 for x in expected], {})
            except Exception:
                req = None
            if not req or req[1] < 0:
                continue
            label, slot, allowed, alt = req
            if holds[slot] in allowed or (alt and holds[alt[0]] in alt[1]):
                continue
            if not _intersect(s["box"], (0, 0, W, H)):
                continue
            uses = {tile >> 6 for e in entries if e.name_table == 1 and _intersect(e.bbox, s["box"])
                    for tile, _x, _y in entry_tiles(e)}
            if slot not in uses:
                continue  # draws nothing from the slot its rule names (custom stream, BG art or off)
            if holds[slot] is None and info["slots"][slot]["nonblank"] >= 16:
                kind, sev = "custom_slot", "info"
                msg = (f"{label} (${s['id']:02X}) needs slot {slot} sheet {'/'.join(f'${a:02X}' for a in sorted(allowed))}; "
                       f"VRAM slot {slot} holds art that matches no ROM 3bpp sheet (runtime stream?)")
            else:
                kind, sev = "wrong_sheet", "error"
                loaded = holds[slot]
                msg = (f"{label} (${s['id']:02X}) needs slot {slot} {'/'.join(f'${a:02X}' for a in sorted(allowed))}, "
                       f"loaded {('$%02X' % loaded) if loaded is not None else 'blank'}")
            out.append(Finding("pixels", kind, sev, msg, _clip(s["box"]),
                               {"sprite": s, "required_slot": slot, "allowed": sorted(allowed), "vram_sheet": holds[slot]}))

    # per drawn tile
    seen: set[tuple[int, int, int]] = set()
    for e in entries:
        for tile, tx, ty in entry_tiles(e):
            if not _intersect([tx, ty, tx + 8, ty + 8], (0, 0, W, H)):
                continue
            px = decode_vram_tile(vram, obj_tile_word(ppu, tile, e.name_table))
            info["tiles_checked"] += 1
            used = sorted({v for v in px if v})
            pal_base = 128 + e.palette * 16
            if used and all(cgram_word(cgram, pal_base + v) == 0 for v in used):
                out.append(Finding("pixels", "palette_row_black", "error",
                                   f"OAM[{e.index}] tile ${tile:02X} uses OBJ palette {e.palette}; every colour it uses is "
                                   f"black in CGRAM (row not loaded)", _clip([tx, ty, tx + 8, ty + 8]),
                                   {"oam": e.index, "palette": e.palette, "indexes": used}))
            if e.name_table != 1 or index is None:
                continue
            key = (tile, e.palette, e.index)
            if key in seen:
                continue
            seen.add(key)
            slot, ci = tile >> 6, tile & 0x3F
            sheet = holds[slot]
            if sheet is None:               # slot holds streamed/custom art: not judged against a ROM sheet
                info.setdefault("custom_slots_drawn", set()).add(slot)
                continue
            want = index.sheets[sheet][ci]
            have = canon3(px)
            if have == want or not any(want):
                continue
            bad_rows = [r for r in range(8) if have[r * 8:r * 8 + 8] != want[r * 8:r * 8 + 8]]
            rows_ok = 8 - len(bad_rows)
            raw_bad_blank = all(not any(px[r * 8:r * 8 + 8]) for r in bad_rows)
            if not any(have):
                kind, sev, why = "unloaded_tile", "error", "VRAM tile is blank"
            elif rows_ok >= 1 and raw_bad_blank:
                # the sheet's rows stop and the rest is blank: a transfer that ended short
                kind, sev, why = "half_loaded", "error", f"{rows_ok}/8 rows match, rows {bad_rows} blank"
            elif have in index.by_char:
                where = sorted(index.by_char[have])[:3]
                kind, sev, why = "foreign_tile", "warn", "matches " + ", ".join(f"sheet ${a:02X} char {b}" for a, b in where)
            else:
                continue  # custom/streamed art: not judged against a 3bpp sheet
            out.append(Finding("pixels", kind, sev,
                               f"OAM[{e.index}] tile ${tile:02X} (slot {slot}, sheet ${sheet:02X} char {ci}): {why}",
                               _clip([tx, ty, tx + 8, ty + 8]), {"oam": e.index, "tile": tile, "slot": slot, "sheet": sheet}))

    if "custom_slots_drawn" in info:
        info["custom_slots_drawn"] = sorted(info["custom_slots_drawn"])
        out.append(Finding("pixels", "custom_slot", "info",
                           f"slots {info['custom_slots_drawn']} hold art that matches no ROM 3bpp sheet (runtime stream); "
                           f"drawn tiles there are checked for palette and visibility only", None,
                           {"slots": info["custom_slots_drawn"]}))

    # palette row per live sprite
    for s in sprites:
        near = [e for e in entries if e.name_table == 1 and _intersect(e.bbox, s["box"])]
        if len(near) >= 2 and not any(e.palette == s["palette"] for e in near):
            pals = sorted({e.palette for e in near})
            out.append(Finding("pixels", "palette_row_mismatch", "info",
                               f"slot {s['slot']} {_sprite_name(s['id'], s['subtype'])} (${s['id']:02X}) asks for OBJ palette "
                               f"{s['palette']} ($0F50) but its OAM uses {pals}", _clip(_union([list(e.bbox) for e in near])),
                               {"sprite": s, "oam_palettes": pals}))
    return out, info


def frame_matches_vram(d: SceneDump, entries: list[OamEntry]) -> dict[str, Any]:
    """Opaque OBJ pixels predicted from VRAM+CGRAM vs the picture (proves the PNG is this frame)."""
    img = d.image().load()
    total = hit = 0
    # colour math (CGADSUB bit 4) blends OBJ palettes 4..7 only: those pixels are not raw CGRAM colours
    obj_math = bool(int(d.ppu.get("cgadsub", 0)) & 0x10)
    skipped = 0
    for e in sorted(entries, key=lambda e: e.index)[:64]:
        if obj_math and e.palette >= 4:
            skipped += 1
            continue
        for tile, tx, ty in entry_tiles(e):
            px = flip(decode_vram_tile(d.vram, obj_tile_word(d.ppu, tile, e.name_table)), e.hflip, e.vflip)
            for i, v in enumerate(px):
                x, y = tx + i % 8, ty + i // 8
                if not v or not (0 <= x < W and 0 <= y < H):
                    continue
                total += 1
                rgb = bgr555(cgram_word(d.cgram, 128 + e.palette * 16 + v))
                if all(abs(a - b) <= 8 for a, b in zip(img[x, y], rgb)):
                    hit += 1
    return {"opaque_obj_pixels": total, "match": hit, "ratio": round(hit / total, 3) if total else None,
            "obj_color_math": obj_math, "entries_skipped_color_math": skipped}


def check_viewport(d: SceneDump, ctx, sprites, entries, subject: int | None) -> list[Finding]:
    out: list[Finding] = []
    if subject is None:
        sx, sy = ctx["link_screen"]
        name, box = "Link", [sx, sy, sx + 16, sy + 24]
    else:
        hits = [s for s in sprites if s["id"] == subject]
        if not hits:
            return [Finding("viewport", "subject_missing", "error", f"subject sprite ${subject:02X} is not in any live slot")]
        s = hits[0]
        own = [list(e.bbox) for e in entries if e.name_table == 1 and _intersect(e.bbox, s["box"])]
        name, box = _sprite_name(subject, s["subtype"]), (_union(own) if own else [s["sx"], s["sy"], s["sx"] + 16, s["sy"] + 16])
    if not _inside(box, VISIBLE):
        out.append(Finding("viewport", "subject_outside_visible", "error",
                           f"{name} at {box} is outside the visible frame {list(VISIBLE)}", _clip(box)))
    elif not _inside(box, SAFE):
        out.append(Finding("viewport", "subject_outside_safe", "warn",
                           f"{name} at {box} is inside the picture but outside the safe frame {list(SAFE)}", _clip(box)))
    else:
        out.append(Finding("viewport", "subject_ok", "info", f"{name} at {box} is inside the safe frame", _clip(box)))
    for s in sprites:
        own = [list(e.bbox) for e in entries if e.name_table == 1 and _intersect(e.bbox, s["box"])]
        if not own:
            continue
        u = _union(own)
        if _intersect(u, (0, 0, W, H)) and not _inside(u, (0, 0, W, H)):
            out.append(Finding("viewport", "cut_off", "warn",
                               f"slot {s['slot']} {_sprite_name(s['id'], s['subtype'])} (${s['id']:02X}) is cut by the screen edge: {u}",
                               _clip(u), {"sprite": s}))
    return out


def placed_sprites(rom_path: Path | None, ctx) -> list[dict[str, Any]]:
    """Room/area sprite list from z3ed (read-only), in screen coordinates."""
    if rom_path is None:
        return []
    try:
        import scene_intent_common as sic
        z3ed = sic.find_z3ed_bin(None)
        if z3ed is None:
            return []
        if ctx["indoors"]:
            data, _err = sic.run_z3ed_json(z3ed, ["dungeon-list-sprites", "--rom", str(rom_path),
                                                  "--room", f"0x{ctx['room']:X}", "--format", "json"])
        else:
            data, _err = sic.run_z3ed_json(z3ed, ["overworld-list-sprites", "--rom", str(rom_path),
                                                  "--screen", f"0x{ctx['area']:X}", "--format", "json"])
    except Exception:
        return []
    rows = []
    if isinstance(data, dict) and len(data) == 1 and isinstance(next(iter(data.values())), dict):
        data = next(iter(data.values()))     # {"Overworld Sprites": {...}} / {"Dungeon Room Sprites": {...}}
    items = data.get("sprites", []) if isinstance(data, dict) else (data or [])
    cam_x, cam_y = ctx["camera"]
    lx, ly = ctx["link_world"]
    seen = set()
    for it in items:
        try:
            sid = int(str(it.get("sprite_id", it.get("id"))), 0)
            if "position" in it:                         # overworld: world pixels "(x,y)"
                wx, wy = (int(v) for v in str(it["position"]).strip("()").split(","))
            else:                                        # dungeon: 16 px cells inside Link's room
                wx = (lx & ~0x1FF) + int(it.get("x")) * 16
                wy = (ly & ~0x1FF) + int(it.get("y")) * 16
        except (TypeError, ValueError, AttributeError):
            continue
        if (sid, wx, wy) in seen:
            continue
        seen.add((sid, wx, wy))
        rows.append({"id": sid, "name": it.get("name", ""), "x": wx, "y": wy, "phase": it.get("phase"),
                     "sx": _signed16((wx - cam_x) & 0xFFFF), "sy": _signed16((wy - cam_y) & 0xFFFF)})
    return rows


def analyze(d: SceneDump, *, rom: bytes | None = None, rom_path: Path | None = None,
            subject: int | None = None, index: SheetIndex | None = None, placed: bool = True,
            invisible: frozenset = frozenset()) -> dict[str, Any]:
    if index is None and rom is not None:
        index = SheetIndex(rom)
    ctx = scene_context(d)
    sprites = live_sprites(d, ctx)
    entries = drawn_entries(d)
    findings = check_oam(d, ctx, sprites, entries, placed_sprites(rom_path, ctx) if placed else [], invisible)
    px, slot_info = check_pixels(d, ctx, sprites, entries, index)
    findings += px
    findings += check_viewport(d, ctx, sprites, entries, subject)
    findings.sort(key=lambda f: (SEV_RANK[f.severity], f.check, f.kind))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in SEV_RANK}
    return {
        "schema": SCHEMA, "meta": d.meta, "context": ctx,
        "oam": {"drawn": len(entries), "page1": sum(1 for e in entries if e.name_table == 1)},
        "sprites": [{k: v for k, v in s.items() if k != "box"} | {"name": _sprite_name(s["id"], s["subtype"])} for s in sprites],
        "slots": slot_info, "frame_vs_vram": frame_matches_vram(d, entries),
        "counts": counts, "findings": [f.to_dict() for f in findings],
    }


# --------------------------------------------------------------------------- render

def _font(size: int):
    for p in ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def label_lines(report: dict[str, Any]) -> list[str]:
    m, c = report["meta"], report["context"]
    sha = str(m.get("cart_sha256", "?"))[:12]
    return [f"cart {sha}  frame {m.get('frame', '?')}  {c['where']}  module ${c['module']:02X}.{c['submodule']:02X}",
            f"Link world ({c['link_world'][0]},{c['link_world'][1]})  screen ({c['link_screen'][0]},{c['link_screen'][1]})"
            f"  {m.get('provenance', '')} {m.get('backend', '')}"]


def label_line(report: dict[str, Any]) -> str:
    return "   ".join(label_lines(report))


def write_scaled(d: SceneDump, report: dict[str, Any], out_dir: Path, stem: str) -> dict[str, str]:
    """Nearest-neighbour 2x and 3x PNGs with the label strip (never smoothed)."""
    paths = {}
    base = d.image()
    for scale in (2, 3):
        img = base.resize((W * scale, H * scale), Image.NEAREST)
        size = 7 * scale
        strip = 2 * (size + 4) + 8
        canvas = Image.new("RGB", (img.width, img.height + strip), (16, 16, 24))
        canvas.paste(img, (0, 0))
        draw = ImageDraw.Draw(canvas)
        for i, line in enumerate(label_lines(report)):
            draw.text((6, img.height + 4 + i * (size + 4)), line, fill=(235, 235, 235), font=_font(size))
        p = out_dir / f"{stem}_{scale}x.png"
        canvas.save(p)
        paths[f"{scale}x"] = str(p)
    base.save(out_dir / f"{stem}_1x.png")
    paths["1x"] = str(out_dir / f"{stem}_1x.png")
    return paths


def _ratio_text(fv: dict[str, Any]) -> str:
    if fv.get("ratio") is None:
        return "n/a (OBJ colour math on palettes 4-7)" if fv.get("obj_color_math") else "n/a (no opaque OBJ pixels)"
    return f"{fv['match']}/{fv['opaque_obj_pixels']} = {fv['ratio']:.0%}"


def render_sheet(d: SceneDump, report: dict[str, Any], out_png: Path, title: str = "") -> Path:
    """<=4 panels, 768 px wide: full frame at 3x boxed, then up to three 6x crops on findings."""
    S = 3
    font, small = _font(18), _font(14)
    frame = d.image().resize((W * S, H * S), Image.NEAREST)
    dr = ImageDraw.Draw(frame)
    dr.rectangle([VISIBLE[0] * S, VISIBLE[1] * S, VISIBLE[2] * S - 1, VISIBLE[3] * S - 1], outline=(120, 120, 120))
    findings = [f for f in report["findings"] if f.get("bbox")]
    for n, f in enumerate(findings[:24]):
        b = f["bbox"]
        col = SEV_COLOR[f["severity"]]
        dr.rectangle([b[0] * S - 2, b[1] * S - 2, b[2] * S + 1, b[3] * S + 1], outline=col, width=3)
        dr.text((b[0] * S, max(0, b[1] * S - 18)), str(n + 1), fill=col, font=small)
    panels = [("frame 3x", frame)]
    crops = [f for f in findings if f["severity"] != "info"][:3] or [f for f in findings if f["kind"] == "subject_ok"][:1]
    for f in crops:
        b = f["bbox"]
        cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
        x0 = min(max(0, cx - 64), W - 128)
        y0 = min(max(0, cy - 20), H - 40)
        crop = d.image().crop((x0, y0, x0 + 128, y0 + 40)).resize((768, 240), Image.NEAREST)
        cd = ImageDraw.Draw(crop)
        r = [max(0, (b[0] - x0) * 6 - 2), max(0, (b[1] - y0) * 6 - 2),
             min(767, (b[2] - x0) * 6 + 1), min(239, (b[3] - y0) * 6 + 1)]
        if r[2] > r[0] and r[3] > r[1]:
            cd.rectangle(r, outline=SEV_COLOR[f["severity"]], width=3)
        panels.append((f"{findings.index(f) + 1}. {f['severity']} {f['kind']}: {f['message']}"[:110], crop))
    lines = [title or report["meta"].get("label", ""), *label_lines(report),
             "errors {error}  warnings {warn}  info {info}".format(**report["counts"]) +
             f"   OBJ pixels vs VRAM: {_ratio_text(report['frame_vs_vram'])}"]
    for n, f in enumerate(findings[:8]):
        lines.append(f"{n + 1}. [{f['severity']}] {f['kind']}: {f['message']}"[:120])
    head_h = 24 * len(lines) + 10
    total_h = head_h + sum(p.height + 28 for _, p in panels)
    sheet = Image.new("RGB", (768, total_h), (16, 16, 24))
    sd = ImageDraw.Draw(sheet)
    for i, line in enumerate(lines):
        sd.text((8, 6 + i * 24), line, fill=(235, 235, 235) if i else (255, 255, 255), font=font if i == 0 else small)
    y = head_h
    for cap, img in panels:
        sd.text((8, y + 6), cap, fill=(200, 200, 200), font=small)
        sheet.paste(img, (0, y + 26))
        y += img.height + 28
    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


def check_dump(d: SceneDump, out_dir: Path, *, rom_path: Path | None = None, subject: int | None = None,
               index: SheetIndex | None = None, stem: str | None = None, title: str = "", placed: bool = True,
               invisible: frozenset = frozenset()) -> dict[str, Any]:
    rom = Path(rom_path).read_bytes() if rom_path else None
    if rom is not None:
        sha = hashlib.sha256(rom).hexdigest()
        if d.meta.get("cart_sha256") and d.meta["cart_sha256"] != sha:
            raise SystemExit(f"--rom sha {sha[:12]} differs from the capture cart {d.meta['cart_sha256'][:12]}")
        d.meta.setdefault("cart_sha256", sha)
    report = analyze(d, rom=rom, rom_path=rom_path, subject=subject, index=index, placed=placed, invisible=invisible)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = stem or f"f{int(d.meta.get('frame', 0)):06d}"
    report["pngs"] = write_scaled(d, report, out_dir, stem)
    report["sheet"] = str(render_sheet(d, report, out_dir / f"{stem}_sheet.png", title))
    (out_dir / f"{stem}.findings.json").write_text(json.dumps(report, indent=1))
    return report


# --------------------------------------------------------------------------- capture CLI

def _load_tape(path: Path | None) -> list[str]:
    """Pilot tape ({"actions": [[n, "BTN+BTN"], ...]}) or route_tape v2 rows -> per-frame buttons."""
    if path is None:
        return []
    doc = json.loads(path.read_text())
    frames: list[str] = []
    if isinstance(doc, dict) and "actions" in doc:
        for n, btn in doc["actions"]:
            frames += [btn] * int(n)
        return frames
    if isinstance(doc, dict) and str(doc.get("schema", "")).startswith("oos.route-tape"):
        names = ["B", "Y", "SELECT", "START", "UP", "DOWN", "LEFT", "RIGHT", "A", "X", "L", "R"]
        for row in doc["steps"]:
            mask = row["t"] if isinstance(row, dict) else row[0]
            n = row.get("n", 1) if isinstance(row, dict) else 1
            frames += ["+".join(nm for i, nm in enumerate(names) if mask >> i & 1)] * int(n)
        return frames
    raise SystemExit(f"{path}: not a pilot tape or route tape")


def _invisible(items: list[str] | None) -> frozenset:
    """--invisible ID[:SUB][@X,Y]: a sprite that draws nothing by design (hex ID, world X,Y +-16 px)."""
    out = set()
    for item in items or []:
        head, _, at = item.partition("@")
        sid, _, sub = head.partition(":")
        xy = tuple(int(v, 0) for v in at.split(",")) if at else None
        out.add((int(sid, 16), int(sub, 0) if sub else None, xy))
    return frozenset(out)


def _deny(*_a, **_k):
    raise RuntimeError("scene_check capture is controller only")


def cmd_capture(args) -> int:
    import lakesnes_gauntlet as lg
    rom = Path(args.rom).read_bytes()
    sha = hashlib.sha256(rom).hexdigest()
    if args.rom_sha and args.rom_sha != sha:
        print(f"cart sha {sha} != --rom-sha {args.rom_sha}", file=sys.stderr)
        return 2
    tape = _load_tape(Path(args.tape) if args.tape else None)
    # frame 0 is the start state before anything is drawn: the earliest capture is frame 1
    at = sorted({max(1, int(x, 0)) for x in args.at.split(",")})
    out = Path(args.out)
    index = SheetIndex(rom)
    start = {"rom": str(args.rom)}
    with lg.LakeSnesRuntime(rom) as rt:
        if args.state:
            state_path = Path(args.state)
            savestate_guard.require_matching_savestate(
                state_path,
                rom_path=Path(args.rom),
                rom_sha256=sha,
            )
            blob = state_path.read_bytes()
            start.update(state=str(args.state), state_sha256=hashlib.sha256(blob).hexdigest())
            rt.load_state(blob, state_path=state_path)
        elif args.sram:
            blob = Path(args.sram).read_bytes()
            start.update(sram=str(args.sram), sram_sha256=hashlib.sha256(blob).hexdigest())
            if not rt.load_sram(blob):
                raise RuntimeError(
                    f"emulator rejected capture SRAM {args.sram} "
                    f"(load_sram returned False, size={len(blob)})"
                )
            rt.reset(hard=True)
            if args.boot:
                rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
        else:
            print("need --state or --sram", file=sys.stderr)
            return 2
        rt.w8 = rt.w16 = rt.apply_writes = rt.load_state = rt.load_sram = rt.reset = _deny
        frame, results, worst = 0, [], 0
        for target in at:
            while frame < target:
                rt.step(1, tape[frame].replace("+", ",").split(",") if frame < len(tape) and tape[frame] else "")
                frame += 1
            meta = {"frame": frame, "label": args.label or "", "start": start, "provenance": args.provenance,
                    "tape": str(args.tape) if args.tape else None}
            d = capture_lakesnes(rt, meta)
            stem = f"f{frame:06d}"
            d.write(out / f"{stem}.scene.gz")
            rep = check_dump(d, out, rom_path=Path(args.rom), subject=args.subject, index=index, stem=stem,
                             title=args.label or "", placed=not args.no_placed,
                             invisible=_invisible(args.invisible))
            results.append({"frame": frame, "sheet": rep["sheet"], "counts": rep["counts"], "where": rep["context"]["where"]})
            worst |= rep["counts"]["error"] > 0
            print(f"frame {frame}: {rep['context']['where']} errors {rep['counts']['error']} warn {rep['counts']['warn']} "
                  f"-> {rep['sheet']}", flush=True)
    (out / "scene_check.json").write_text(json.dumps({"schema": SCHEMA, "cart_sha256": sha, "captures": results}, indent=1))
    return 1 if worst else 0


def cmd_analyze(args) -> int:
    worst = 0
    index = SheetIndex(Path(args.rom).read_bytes()) if args.rom else None
    for p in args.dumps:
        d = SceneDump.read(Path(p))
        out = Path(args.out) if args.out else Path(p).parent
        stem = Path(p).name.replace(".scene.gz", "")
        rep = check_dump(d, out, rom_path=Path(args.rom) if args.rom else None, subject=args.subject,
                         index=index, stem=stem, title=args.label or d.meta.get("label", ""), placed=not args.no_placed,
                         invisible=_invisible(args.invisible))
        worst |= rep["counts"]["error"] > 0
        print(f"{p}: errors {rep['counts']['error']} warn {rep['counts']['warn']} -> {rep['sheet']}")
    return 1 if worst else 0


def cmd_selftest(_args) -> int:
    import unittest
    sys.path.insert(0, str(REPO_ROOT / "Tests"))
    suite = unittest.defaultTestLoader.loadTestsFromName("test_scene_check")
    return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1


def cmd_overworld_edges(args):
    if __package__:
        from .overworld_edges import review_dumps
    else:
        from overworld_edges import review_dumps

    report = review_dumps(args.dumps, args.run)
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        print(text, end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture", help="run a cart from a state or save, capture and check chosen frames")
    c.add_argument("--rom", required=True)
    c.add_argument("--rom-sha")
    c.add_argument("--state", help="LakeSnes state blob (pilot .bin / walk .state)")
    c.add_argument("--sram", help="8 KiB battery; cold boot")
    c.add_argument("--boot", action="store_true", help="after --sram, boot title -> file 1 by controller")
    c.add_argument("--tape", help="pilot tape JSON ({'actions': [[n, btn], ...]}) or route tape v2")
    c.add_argument("--at", default="1", help="frames after the start to capture (>=1: the first rendered frame), comma separated")
    c.add_argument("--out", required=True)
    c.add_argument("--label", default="")
    c.add_argument("--subject", type=lambda s: int(s, 0), help="sprite ID to frame instead of Link")
    c.add_argument("--provenance", default="unknown", choices=("natural", "fixture", "warp", "unknown"))
    c.add_argument("--invisible", action="append", help="ID[:SUB] (hex ID) that draws nothing by design, e.g. F2:4@1312,3264")
    c.add_argument("--no-placed", action="store_true", help="skip the z3ed placed-sprite list")
    c.set_defaults(fn=cmd_capture)
    a = sub.add_parser("analyze", help="check saved .scene.gz dumps")
    a.add_argument("dumps", nargs="+")
    a.add_argument("--rom")
    a.add_argument("--out")
    a.add_argument("--label", default="")
    a.add_argument("--subject", type=lambda s: int(s, 0))
    a.add_argument("--invisible", action="append", help="ID[:SUB] (hex ID) that draws nothing by design, e.g. F2:4@1312,3264")
    a.add_argument("--no-placed", action="store_true")
    a.set_defaults(fn=cmd_analyze)
    e = sub.add_parser("overworld-edges", help="review outdoor area changes in chronological .scene.gz samples")
    e.add_argument("dumps", nargs="+")
    e.add_argument("--run", type=Path, help="bind matching numbered fresh-play controller steps")
    e.add_argument("--out", type=Path, help="write the JSON report")
    e.set_defaults(fn=cmd_overworld_edges)
    s = sub.add_parser("selftest", help="run Tests/test_scene_check.py")
    s.set_defaults(fn=cmd_selftest)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
