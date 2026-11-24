#!/usr/bin/env python3
"""Build independently importable Sea Zora overworld formations from editable donor pixels."""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "Data/graphics/sea_zora_domain"
PIXEL_INDICES = {3: (1, 2, 3, 4, 5, 6, 7), 4: (1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15)}


def write_json(path, value):
    path.write_text(json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n")


def color_word(rgb):
    red, green, blue = (component >> 3 for component in rgb)
    return red | green << 5 | blue << 10


def rgb(word):
    return tuple(((word >> shift & 31) << 3) | ((word >> shift & 31) >> 2) for shift in (0, 5, 10))


@lru_cache(maxsize=65536)
def match(color, row):
    return min((sum(weight * (a-b) ** 2 for weight, a, b in zip((3, 4, 2), color, rgb(word))), ix)
               for ix, word in enumerate(row))


def choose_row(tile, rows):
    weighted = Counter(color[:3] for color in tile if color[3])
    return min(rows, key=lambda r: sum(count * match(color, rows[r])[0] for color, count in weighted.items()))


def detailed_row(colors):
    # One opaque palette entry remains available for exact transparent-edge compositing.
    if len(colors) <= 13:
        return tuple(sorted(colors))
    samples = [rgb(color) for color, count in sorted(colors.items()) for _ in range(count)]
    strip = Image.new("RGB", (len(samples), 1))
    strip.putdata(samples)
    indexed = strip.quantize(13, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    palette = indexed.getpalette()
    return tuple(dict.fromkeys(color_word(palette[i:i+3]) for i in range(0, 39, 3)))


def encode(values, depth):
    out = bytearray(depth * 8)
    for y in range(8):
        for x in range(8):
            for plane in range(depth):
                offset = (plane // 2) * 16 + y * (2 if depth != 3 or plane < 2 else 1) + (plane & 1)
                out[offset] |= ((values[y*8+x] >> plane) & 1) << (7-x)
    return bytes(out)


def decode(raw, depth):
    values = []
    for y in range(8):
        for x in range(8):
            n = 0
            for plane in range(depth):
                offset = (plane // 2) * 16 + y * (2 if depth != 3 or plane < 2 else 1) + (plane & 1)
                n |= ((raw[offset] >> (7-x)) & 1) << plane
            values.append(n)
    return tuple(values)


def flipped(pixels, hflip, vflip):
    return tuple(pixels[(7-y if vflip else y)*8 + (7-x if hflip else x)] for y in range(8) for x in range(8))


def make_pack(folder, source, asset, colors, depth):
    folder.mkdir(parents=True, exist_ok=True)
    w, h = ((dimension + 15) // 16 for dimension in source.size)
    tiles = {}
    assignments = {}
    budgets = {name: Counter() for name in colors}
    for ty in range(h*2):
        for tx in range(w*2):
            pixels = tuple(source.crop((tx*8, ty*8, tx*8+8, ty*8+8)).getdata())
            if not any(p[3] for p in pixels):
                continue
            key = tx, ty
            row = choose_row(pixels, colors)
            tiles[key] = pixels
            assignments[key] = row
            budgets[row].update(color_word(p[:3]) for p in pixels if p[3])
    rows = colors if depth == 3 else {name: detailed_row(counter) for name, counter in budgets.items() if counter}
    resources, groups, logical_resources = {}, [], []
    tile_refs, dictionary = {}, {name: {} for name in rows}
    source_opaque = exact = rgb555_exact = squared_error = 0
    preview = Image.new("RGBA", (w*16, h*16))
    for (tx, ty), tile in tiles.items():
        name = assignments[tx, ty]
        table = rows[name]
        codes = []
        for ix, c in enumerate(tile):
            if c[3] == 0:
                codes.append(0)
                continue
            source_opaque += 1
            difference, pos = match(c[:3], table)
            mapped = rgb(table[pos])
            squared_error += difference
            exact += mapped == c[:3]
            rgb555_exact += color_word(c[:3]) == table[pos]
            codes.append(PIXEL_INDICES[depth][pos])
            preview.putpixel((tx*8+ix%8, ty*8+ix//8), (*mapped, 255))
        # Native H/V flags reuse asymmetric formations only when every source pixel agrees.
        canon, hf, vf = min((flipped(codes, h, v), h, v) for h in (False, True) for v in (False, True))
        chars = dictionary[name]
        glyph = chars.setdefault(canon, len(chars))
        tile_refs[tx, ty] = dict(logical_palette=name, logical_character=glyph, hflip=hf, vflip=vf)
    for name, glyphs in dictionary.items():
        if not glyphs:
            continue
        codes = list(glyphs)
        interchange = b"".join(encode(tile, 4) for tile in codes)
        storage = b"".join(encode(tile, depth) for tile in codes)
        for i, tile in enumerate(codes):
            assert decode(storage[i*depth*8:(i+1)*depth*8], depth) == tile
            assert decode(interchange[i*32:(i+1)*32], 4) == tile
        resource = name + ".yaze.4bpp.bin"
        (folder/resource).write_bytes(interchange)
        if depth == 3:
            assert all(not byte for i, byte in enumerate(interchange) if i%32 >=16 and i%2 == 1)
            (folder/(name+".snes.3bpp.bin")).write_bytes(storage)
        palettes = [None]*16
        for ix, word in zip(PIXEL_INDICES[depth], rows[name]):
            palettes[ix] = word
        (folder/(name+".pal")).write_bytes(b"".join((word or 0).to_bytes(2,"little") for word in palettes))
        groups.append({"logical_palette": name, "BGR555_words": palettes})
        resources[name] = {"path": resource,"byte_count":len(interchange),"sha256":hashlib.sha256(interchange).hexdigest(),"format":"snes4bpp"}
        logical_resources.append({"resource_id":name,"logical_palette":name,"characters":len(codes),"bytes":len(interchange)})
    grid = []
    for y in range(h):
        for x in range(w):
            quadrants = [tile_refs.get((x*2+q%2, y*2+q//2), {"transparent":True}) for q in range(4)]
            grid.append(dict(x=x,y=y,quadrants=quadrants))
    write_json(folder/"catalog.json",dict(schema_version=2,resources=resources,profiles={},bindings=[]))
    write_json(folder/"formation.json",dict(catalog="catalog.json",source_dimensions=[w*16,h*16],tile16_grid_size=[w,h],resources=logical_resources,palette_groups=groups,tile16_cells=grid))
    preview.save(folder/"preview.png",optimize=True)
    return {"formation":str(folder.name+"/formation.json"),"unique_characters":sum(len(chars) for chars in dictionary.values()),
            "source_opaque_pixels":source_opaque,"source_exact_rgb_pixels":exact,"source_exact_bgr555_pixels":rgb555_exact,
            "weighted_squared_color_error":squared_error,"art_bytes_without_interchange":sum(len(chars)*depth*8 for chars in dictionary.values())}


def generate(output):
    library=json.loads((LIBRARY/"library.json").read_text())
    entries = []
    for asset in library["assets"]:
        source=Image.open(LIBRARY/asset["editable_source"]).convert("RGBA")
        rows={name:tuple(color_word(bytes.fromhex(c[1:])) for c in library["palettes"][name]) for name in asset["palettes"]}
        dest=output/asset["id"]
        specs={"bg3":make_pack(dest/"bg3",source,asset,rows,3)}
        if any(len(set(color_word(c[:3]) for c in source.crop((x,y,x+8,y+8)).getdata() if c[3]))>7
               for y in range(0,source.height,8) for x in range(0,source.width,8)):
            specs["bg4"]=make_pack(dest/"bg4",source,asset,rows,4)
        entries.append({"id":asset["id"],"name":asset["name"],"variants":specs})
    write_json(output/"index.json",{"schema_version":1,"assets":entries})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    opts=parser.parse_args()
    dest=LIBRARY/"imports"
    if not opts.check:
        generate(dest)
        return
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        generate(root)
        def files(base):return {p.relative_to(base):p.read_bytes() for p in base.rglob("*") if p.is_file()}
        if files(root)!=files(dest):
            parser.exit(1,"Sea Zora source and generated import resources differ.\n")
    print("Sea Zora donor sources reproduce every import pack and logical formation.")


if __name__=="__main__":
    main()
