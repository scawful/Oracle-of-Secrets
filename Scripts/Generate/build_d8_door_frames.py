#!/usr/bin/env python3
"""
Generate Dungeons/Data/mc_kits/d8_spire_marble/spire_door_frames.json and render
a visual preview sheet of all 29 D8 Spire Marble Minish Cap door frames before assembly.
"""
import json
from pathlib import Path
from PIL import Image, ImageDraw

REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-arc-integrated-20261126")
EDIT_DIR = REPO / "Data/graphics/editable/mc_kits/d8_spire_marble"
GLACIA_JSON = REPO / "Dungeons/Data/mc_kits/glacia_estate_timber/estate_door_frames.json"
OUT_JSON = REPO / "Dungeons/Data/mc_kits/d8_spire_marble/spire_door_frames.json"
PREVIEW_PNG = Path("/Users/scawful/.gemini/antigravity/brain/107800d3-0f0d-458f-91d7-ec5ac73a148c/scratch/d8_spire_door_preview.png")


def flip_h(w: str) -> str:
    if w == "FFFF":
        return "FFFF"
    return f"{int(w, 16) ^ 0x4000:04X}"


def flip_v(w: str) -> str:
    if w == "FFFF":
        return "FFFF"
    return f"{int(w, 16) ^ 0x8000:04X}"


def flip_rows_v(grid: list[list[str]]) -> list[list[str]]:
    return [[flip_v(c) for c in row] for row in reversed(grid)]


def flip_cols_h(grid: list[list[str]]) -> list[list[str]]:
    return [[flip_h(c) for c in reversed(row)] for row in grid]


def flat(grid: list[list[str]]) -> list[str]:
    return [c for row in grid for c in row]


def build_stamps():
    # N/S outer flanking fluted marble columns (Slot 5 $F1: $150 cap, $160 upper shaft, $140 lower, $170 plinth)
    L0, L1, L2, L3 = "2950", "0960", "0940", "0970"
    R0, R1, R2, R3 = flip_h(L0), flip_h(L1), flip_h(L2), flip_h(L3)

    # W/E outer flanking fluted marble beams (Slot 5 $F1: $151 outer -> $171 inner plinth)
    WT = ["2951", "0961", "0941", "0971"]
    WB = [flip_v(x) for x in WT]

    # Sealed/Blasted N wall borders match D8 001 marble masonry ($D440/$5441/$9442/$9443 Pal5)
    SL0, SL1, SL2, SL3 = "D440", "5441", "9442", "9443"
    SR0, SR1, SR2, SR3 = "9444", "1445", "D446", "9443"

    n_grids = {
        "Passage_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0888", "0889", "4889", "4888", R1],
            [L2, "0808", "09EF", "09EF", "4808", R2],
            [L3, "0818", "FFFF", "FFFF", "4818", R3],
        ],
        "Shutter_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0888", "0889", "4889", "4888", R1],
            [L2, "0824", "0825", "4825", "4824", R2],
            [L3, "0834", "0835", "4835", "4834", R3],
        ],
        "Movingshutter_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0888", "0889", "4889", "4888", R1],
            [L2, "0824", "0835", "4835", "4824", R2],
            [L3, "0834", "FFFF", "FFFF", "4834", R3],
        ],
        "Key_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0882", "0883", "4883", "4882", R1],
            [L2, "0800", "0802", "4802", "4800", R2],
            [L3, "0810", "0812", "4812", "4810", R3],
        ],
        "Movingkey_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0882", "0883", "4883", "4882", R1],
            [L2, "0800", "0812", "4812", "4800", R2],
            [L3, "0810", "FFFF", "FFFF", "4810", R3],
        ],
        "Bigkey_N": [
            [L0, "2890", "2891", "6891", "6890", R0],
            [L1, "0882", "0883", "4883", "4882", R1],
            [L2, "0800", "0801", "4801", "4800", R2],
            [L3, "0810", "0811", "4811", "4810", R3],
        ],
        "Sealed_N": [
            [SL0, "2890", "2891", "6891", "6890", SR0],
            [SL1, "0896", "088C", "088D", "4896", SR1],
            [SL2, "0896", "088E", "088F", "4896", SR2],
            [SL3, "08A2", "08A3", "48A3", "48A2", SR3],
        ],
        "Blasted_N": [
            [SL0, "2890", "2891", "6891", "6890", SR0],
            [SL1, "0896", "088C", "088D", "4896", SR1],
            [SL2, "0896", "09EF", "09EF", "4896", SR2],
            [SL3, "08A2", "FFFF", "FFFF", "48A2", SR3],
        ],
    }

    stamps = {}
    for k, g in n_grids.items():
        stamps[f"SpireArt_{k}"] = {"width": 6, "height": 4, "words": flat(g)}
        if k != "Bigkey_N":
            sk = k[:-2] + "_S"
            stamps[f"SpireArt_{sk}"] = {"width": 6, "height": 4, "words": flat(flip_rows_v(g))}

    # W/E Sealed wall borders match D8 0061 West Wall masonry ($D447/$9448/$5449/$544A + $544B/$144C/$144D/$544A)
    SW_TOP = ["D447", "9448", "5449", "544A"]
    SW_BOT = ["544B", "144C", "144D", "544A"]

    w_grids = {
        "Passage_W": [
            WT,
            ["288A", "0809", "080A", "081A"],
            ["288B", "09EF", "09EF", "FFFF"],
            ["A88B", "09EF", "09EF", "FFFF"],
            ["A88A", "8809", "880A", "881A"],
            WB,
        ],
        "Shutter_W": [
            WT,
            ["288A", "0826", "0827", "0827"],
            ["288B", "0826", "0836", "0837"],
            ["A88B", "8826", "8836", "8837"],
            ["A88A", "8826", "8827", "8827"],
            WB,
        ],
        "Movingshutter_W": [
            WT,
            ["288A", "0826", "0827", "0827"],
            ["288B", "0826", "0837", "FFFF"],
            ["A88B", "8826", "8837", "FFFF"],
            ["A88A", "8826", "8827", "8827"],
            WB,
        ],
        "Key_W": [
            WT,
            ["2884", "0803", "0804", "0804"],
            ["2885", "0803", "0805", "0806"],
            ["A885", "8803", "0813", "0814"],
            ["A884", "8803", "8804", "8804"],
            WB,
        ],
        "Movingkey_W": [
            WT,
            ["2884", "0803", "0804", "0804"],
            ["2885", "0803", "0806", "FFFF"],
            ["A885", "8803", "0814", "FFFF"],
            ["A884", "8803", "8804", "8804"],
            WB,
        ],
        "Sealed_W": [
            SW_TOP,
            ["2892", "0898", "08A4", "08A4"],
            ["2893", "08BC", "08BE", "08A4"],
            ["A893", "08BD", "08BF", "08A5"],
            ["A892", "0899", "08A5", "08A5"],
            SW_BOT,
        ],
        "Blasted_W": [
            SW_TOP,
            ["2892", "0898", "08A4", "08A4"],
            ["2893", "08BC", "09EF", "FFFF"],
            ["A893", "08BD", "09EF", "FFFF"],
            ["A892", "0899", "08A5", "08A5"],
            SW_BOT,
        ],
    }

    for k, g in w_grids.items():
        stamps[f"SpireArt_{k}"] = {"width": 4, "height": 6, "words": flat(g)}
        ek = k[:-2] + "_E"
        stamps[f"SpireArt_{ek}"] = {"width": 4, "height": 6, "words": flat(flip_cols_h(g))}

    return stamps


def render_preview(stamps):
    s0 = Image.open(EDIT_DIR / "d8_spire_slot0_doors_EE.png").convert("RGB")
    s1 = Image.open(EDIT_DIR / "d8_spire_slot1_walls_EF.png").convert("RGB")
    s2 = Image.open(EDIT_DIR / "d8_spire_slot2_lintels_F0.png").convert("RGB")
    s5 = Image.open(EDIT_DIR / "d8_spire_slot5_surrounds_F1.png").convert("RGB")

    def get_tile(w_hex: str) -> Image.Image:
        if w_hex == "FFFF":
            return Image.new("RGB", (8, 8), (225, 224, 226))
        w = int(w_hex, 16)
        c = w & 0x3FF
        if c == 0x1EF:
            return Image.new("RGB", (8, 8), (16, 16, 36))
        if c < 0x40:
            sheet, loc = s0, c
        elif c < 0x80:
            sheet, loc = s1, c - 0x40
        elif c < 0xC0:
            sheet, loc = s2, c - 0x80
        elif 0x140 <= c < 0x180:
            sheet, loc = s5, c - 0x140
        else:
            return Image.new("RGB", (8, 8), (255, 0, 255))
        tx, ty = (loc & 0xF) * 8, (loc >> 4) * 8
        t = sheet.crop((tx, ty, tx + 8, ty + 8))
        if w & 0x4000:
            t = t.transpose(Image.FLIP_LEFT_RIGHT)
        if w & 0x8000:
            t = t.transpose(Image.FLIP_TOP_BOTTOM)
        return t

    names = sorted(stamps)
    cols = 4
    rows = (len(names) + cols - 1) // cols
    im = Image.new("RGB", (cols * 190 + 20, rows * 136 + 40), (18, 22, 34))
    dr = ImageDraw.Draw(im)
    dr.text((14, 10), "D8 Spire Marble (d8_spire_marble) Minish Cap Door Frames Preview (2x)", fill=(245, 248, 255))
    for i, name in enumerate(names):
        st = stamps[name]
        w, h = st["width"], st["height"]
        panel = Image.new("RGB", (w * 8, h * 8), (16, 16, 36))
        for y in range(h):
            for x in range(w):
                panel.paste(get_tile(st["words"][y * w + x]), (x * 8, y * 8))
        px = 14 + (i % cols) * 190
        py = 38 + (i // cols) * 136
        dr.text((px, py), name.replace("SpireArt_", ""), fill=(255, 220, 128))
        im.paste(panel.resize((w * 16, h * 16), Image.NEAREST), (px, py + 16))
    PREVIEW_PNG.parent.mkdir(parents=True, exist_ok=True)
    im.save(PREVIEW_PNG)
    print("WROTE preview:", PREVIEW_PNG)


def main():
    glacia = json.loads(GLACIA_JSON.read_text())
    native = {k: v.replace("EstateArt_", "SpireArt_") for k, v in glacia["native_patterns"].items()}
    stamps = build_stamps()
    out = {
        "format_version": 1,
        "material": "d8_spire_marble",
        "room_style": "88",
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": glacia["regular_faces"],
        "native_patterns": native,
        "stamps": stamps,
    }
    OUT_JSON.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("WROTE JSON:", OUT_JSON, "stamps:", len(stamps))
    render_preview(stamps)


if __name__ == "__main__":
    main()
