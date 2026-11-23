"""Stage the private Jabu quest on the measured Phase 2 candidate. Never edit the input."""
import argparse
import hashlib
import itertools
from functools import lru_cache
from PIL import Image
from pathlib import Path
import sys
import struct
import tempfile

import stage_abyss_layer1_rosters_20261122 as ow
import stage_dungeon_overhaul_20261123 as rooms
import stage_expanded_rooms_and_ent85 as entrances
import stage_upcoming_dungeons_20261123 as upcoming
import stage_sky_npc_placements as rosters
import stage_korok_cove_and_zora_watershed as terrain


DEFAULT_EXPECT_SHA = None
MAW_ENTRANCE = 0x9E


ART = Path(__file__).resolve().parents[2] / "Data/graphics/npcs"
ART_IDS = (*range(0x802, 0x81C), *range(0xDAB, 0xDB3), *range(0xEA8, 0xEB1))


def sanctuary_art(buf: bytearray, context, grid: list[list[int]], *, export=False) -> None:
    """Composite the original 96x64 poses over this sanctuary's actual reef cells."""
    sic = terrain.cos.sic
    rom = bytes(buf)
    used = {q & 0x3FF for row in grid for tile in row for q in context.tile16_table[tile]}
    sheets = sic.load_overworld_slot_chars(rom, 0x7A)
    native_palette = sic.decode_overworld_palette_128(rom, 0x7A)
    target_sheets = {slot: list(sheets[slot]) for slot in (3, 5)}
    cells = iter(slot * 64 + i for slot in target_sheets for i in range(64)
                 if slot * 64 + i not in used and context.ow_tt[slot * 64 + i] in (0, 1, 2))
    chars, words, ids = {}, {}, iter(ART_IDS)
    _, static = terrain.ctp.decode_all_maps_usage(bytes(buf))
    pins = terrain.ctp.collect_all_pins(bytes(buf))
    # The engine pin scanner can see our newly generated open-mouth table.
    # Check data ownership against the pre-change pinned manifest as well.
    reserved = set(static) | {key for key, value in pins.items()
                              if any("eon_jabu" not in user for user in value["users"])}
    if reserved.intersection(ART_IDS):
        raise ValueError(f"Jabu Tile16 allocation is occupied: {reserved.intersection(ART_IDS)}")

    img = Image.open(ART / "eon_jabu_maw.png")
    if img.mode != "RGBA" or img.size != (96, 128):
        raise ValueError("Expected two stacked 96x64 RGBA poses")
    body = (0x0C04, 0x048D, 0x0515, 0x05BC, 0x0E9F, 0x377F, 0x76AB)
    mouth = tuple(sic.rgb_to_bgr555(rgb) for rgb in
                  ((41,41,41), (148,49,107), (206,107,165), (173,90,16),
                   (255,181,90), (231,123,33), (33,0,24)))
    palette_rows = {
        6: body, 3: mouth,
        5: (0x3CEA, 0x59AB, 0x1800, 0x76AB, *body[:3]),
        7: (0x3CEA, 0x59AB, *body[:5]),
    }
    rgb_rows = {row: [(i + 1, sic.bgr555_to_rgb(word)) for i, word in enumerate(palette)]
                for row, palette in palette_rows.items()}
    # 3bpp zero is transparent on the SNES. Leave it available only for the
    # actual backdrop color, never as a substitute for a foreground shade.
    @lru_cache(None)
    def nearest(row, rgb):
        choices = [(sum((a-b)**2 for a,b in zip(rgb, color)), idx)
                   for idx, color in rgb_rows[row]]
        if rgb == native_palette[0]:
            choices.append((0, 0))
        return min(choices)

    poses = []
    for py in (0, 64):
        ids_for_pose = []
        for y in range(0, 64, 16):
            for x in range(0, 96, 16):
                quad = []
                original = context.tile16_table[grid[5+y//16][17+x//16]]
                underlay = sic.render_tile16_rgba(original, sheets, native_palette)
                for n, (dx, dy) in enumerate(((0,0), (8,0), (0,8), (8,8))):
                    fg = img.crop((x+dx, py+y+dy, x+dx+8, py+y+dy+8))
                    if fg.getchannel("A").getbbox() is None:
                        quad.append(original[n])
                        continue
                    bg = underlay.crop((dx, dy, dx+8, dy+8))
                    composite = Image.alpha_composite(bg, fg).convert("RGB")
                    pixels = [composite.getpixel((i, j)) for j in range(8) for i in range(8)]
                    row = min(palette_rows, key=lambda r: sum(nearest(r, p)[0] for p in pixels))
                    indices = tuple(nearest(row, p)[1] for p in pixels)
                    char, hf, vf = min((sic.flip_tile8(indices,h,v),h,v)
                                       for h,v in itertools.product((False,True),repeat=2))
                    if char not in chars:
                        index = next(cells)
                        chars[char] = index
                        target_sheets[index//64][index%64] = char
                    quad.append(chars[char] | row << 10 | hf << 14 | vf << 15)
                quad = tuple(quad)
                if quad not in words:
                    tid = next(ids)
                    words[quad] = tid
                    struct.pack_into("<4H", buf, sic.PC_MAP16_EXPANDED + 8 * tid, *quad)
                ids_for_pose.append(words[quad])
        poses.append(ids_for_pose)

    # Preserve the four native conch groups and carve away the placeholder arch.
    for y in range(9, 14):
        for x in range(18, 22):
            grid[y][x] = 0xAAB
    for i, closed in enumerate(poses[0]):
        grid[5 + i//6][17 + i%6] = closed
    moves = [(0x80*(5+i//6)+2*(17+i%6), opened) for i, opened in enumerate(poses[1])
             if opened != poses[0][i]]
    sys.path.insert(0, str(ART.parents[2] / "Scripts/Generate"))
    from build_courage_jungle_ow_art import _encode_3bpp_sheet
    from build_courage_jungle_ow_art import lz2
    def data(values):
        return "  dw " + ",".join(f"${v:04X}" for v in values) + "\n"
    generated = f"!JabuMawChanges = {len(moves)}\n"
    generated += f"!JabuLastColorOffset = {2 * (len(palette_rows)*7-1)}\n"
    generated += "EonJabu_ColorOffsets:\n" + data(2*(16*r+i) for r in palette_rows for i in range(9,16))
    generated += "EonJabu_Colors:\n" + data(v for vals in palette_rows.values() for v in vals)
    generated += "EonJabu_MawOffsets:\n" + data(x for x,_ in moves)
    generated += "EonJabu_MawTiles:\n" + data(v for _,v in moves)
    assets = {"eon_jabu_data.asm": generated.encode()}
    for slot, name in ((3, "eon_jabu_bg.lz2"), (5, "eon_jabu_bg5.lz2")):
        raw = _encode_3bpp_sheet(target_sheets[slot])
        packed = lz2.compress(raw)
        if lz2.decompress(packed, 0)[0] != raw:
            raise ValueError(f"Sheet {slot} failed to round trip")
        assets[name] = bytes(packed)
    for name, payload in assets.items():
        path = ART / name
        if export:
            path.write_bytes(payload)
        elif path.read_bytes() != payload:
            raise ValueError(f"Artwork and checked-in {name} differ")


def stage_village_terrain(buf: bytearray) -> None:
    native = rosters.native
    capacity, bank, records = native.read_native_directory(bytes(buf), experimental_page_tile16=True)
    context = terrain.cos.OverworldContext(bytes(buf))
    grids = {area: context.screen_grid(area) for area in (0x75, 0x7A, 0x7D)}
    sanctuary_art(buf, context, grids[0x7A])
    # Ground and conch coordinates from the Nov 20 underwater proposal.
    court = grids[0x75]
    for y in range(16, 25):
        for x in range(3, 29):
            court[y][x] = 0xAAB if 8 <= x <= 23 and 17 <= y <= 23 else 0xE0C
    for x, y in [(9, 18), (21, 18), (9, 21), (21, 21)]:
        court[y][x:x+2] = [0xE0A, 0xE0B]
        court[y+1][x:x+2] = [0xE12, 0xE13]
    reef = grids[0x7D]
    for x in range(12, 20, 2):
        reef[0][x:x+2] = [0xE08, 0xE09]
        reef[1][x:x+2] = [0xE10, 0xE11]

    terrain._write_watershed_map32_planes(buf, context, context.native_tables, grids)
    start = native.DIRECTORY_PC
    revision = struct.unpack_from("<H", buf, start + 8)[0]
    entries = [(key, address, rows) for key, (address, rows) in records.items()]
    buf[start:start + native.DIRECTORY_SIZE] = native._encode_native_directory(
        bytes(buf), entries, tail_actor_bank=bank, capacity=capacity, revision=revision)
    updated = terrain.cos.OverworldContext(bytes(buf))
    for area in range(context.capacity):
        expected = grids[area] if area in grids else context.screen_grid(area)
        if updated.screen_grid(area) != expected:
            raise ValueError(f"Unexpected terrain in area {area:02X}")


def add_village_residents(buf: bytearray, tables) -> None:
    # Preserve every existing day and night actor. The four nonempty lists
    # for these two maps occupy consecutive, independently owned ROM spans.
    # Reuse their own bytes plus the established overworld allocation pool.
    placements = {0x70: (0xB8, 16, 13), 0x73: (0xB8, 23, 15)}
    payloads = []
    original = []
    target_offsets = set()

    def encode(actors):
        return rosters.encode_ow_sprite_list(tuple((y, x, sid, "") for sid, x, y in actors))

    for area, actor in placements.items():
        for phase in range(3):
            offsets = [t + 2*area for t in tables[phase::3]]
            target_offsets.update(offsets)
            first, second = [struct.unpack_from("<H", buf, o)[0] for o in offsets]
            if first != second:
                raise ValueError("Village sprite roster mirrors differ")
            before = ow.read_ow_sprites_rom(buf, area, phase)
            start = first + 0x40000
            previous = encode(before)
            if buf[start:start+len(previous)] != previous:
                raise ValueError("Village roster did not round trip")
            if before:
                original.append((start, start+len(previous)))
            payloads.append((encode([*before, actor]), offsets))

    # Only the legacy/native aliases of our own rows may refer to those
    # bytes. Follow suffix list pointers too, including shared terminators.
    for i, table in enumerate(tables):
        for area in range(160 if i < 3 else 192):
            offset = table + 2*area
            if offset in target_offsets:
                continue
            ptr = struct.unpack_from("<H", buf, offset)[0]
            cursor = start = ptr + 0x40000
            if not 0x4C881 <= start < rosters.BANK09_OW_POOL_END:
                continue
            while cursor < rosters.BANK09_OW_POOL_END and buf[cursor] != 0xFF:
                cursor += 3
            if any(start < end and cursor+1 > begin for begin,end in original):
                raise ValueError(f"Village roster alias at {offset:06X}")

    spans = []
    for start,end in sorted(original):
        if spans and spans[-1][1] > start:
            raise ValueError("Overlapping village rosters")
        if spans and spans[-1][1] == start:
            spans[-1] = (spans[-1][0],end)
        else:
            spans.append((start,end))
    for payload, offsets in sorted(payloads, key=lambda row: -len(row[0])):
        candidates = [(end-start, i) for i,(start,end) in enumerate(spans)
                      if end-start >= len(payload)]
        if candidates:
            _, i = min(candidates)
            dest,end = spans[i]
            spans[i] = (dest+len(payload),end)
        else:
            dest = rosters.allocate_top_down_run(buf, rosters.BANK09_OW_POOL_START,
                rosters.BANK09_OW_POOL_END, len(payload), fill_byte=0xFF, margin_below=1)
        buf[dest:dest+len(payload)] = payload
        for offset in offsets:
            struct.pack_into("<H", buf, offset, rosters.pc_to_bank09_ptr(dest))


def stage(
    source: Path,
    output: Path,
    *,
    skip_jabu_rooms: bool = False,
    expect_sha256: str | None = DEFAULT_EXPECT_SHA,
) -> None:
    raw = source.read_bytes()
    if expect_sha256 is not None and hashlib.sha256(raw).hexdigest() != expect_sha256:
        raise ValueError(f"Expected SHA-256 {expect_sha256}, got {hashlib.sha256(raw).hexdigest()}")
    if raw[rooms.OOSR_META_PC : rooms.OOSR_META_PC + 4] != b"OOSR":
        raise ValueError("Input ROM must be OOSR-staged (expected 'OOSR' metadata at 0x07FE80)")
    if output.exists() or output.resolve() == source.resolve():
        raise ValueError("Choose a new output file")
    rooms._assert_safe_output_path(output)
    buf = bytearray(raw)

    # Check Maw entrance $9E is clear before touching rooms or pointers.
    for field, (base, width, empty) in entrances.ENT_ARRAYS.items():
        off = base + MAW_ENTRANCE * width
        if buf[off:off + width] != empty:
            raise ValueError(f"Maw entrance $9E already owns {field}")

    if skip_jabu_rooms:
        for rid in range(0x130, 0x135):
            hdr_ptr = struct.unpack_from("<H", buf, rooms.HEADER_PTR_TABLE_PC + rid * 2)[0]
            if hdr_ptr < 0x8000:
                raise ValueError(f"Expected Jabu room 0x{rid:03X} to be pre-staged with Bank $22 header")
        clen = struct.unpack_from("<H", buf, upcoming.CHEST_LEN_PC)[0]
        active_slots = (
            clen // 3
            if (0 < clen <= upcoming.CHEST_TABLE_RECORDS * 3 and clen % 3 == 0)
            else upcoming.CHEST_TABLE_RECORDS
        )
        has_byrna = any(
            struct.unpack_from("<HB", buf, upcoming.CHEST_TABLE_PC + s * 3) == (0x0134, 0x18)
            for s in range(active_slots)
        )
        if not has_byrna:
            raise ValueError("Expected active (0x0134, 0x18) Cane of Byrna chest when --skip-jabu-rooms is set")
    else:
        allocator = upcoming.Phase3Allocators(buf)
        if not allocator.chest_len_managed:
            # Legacy un-managed chest table fallback: preserve surplus duplicate reuse behavior.
            duplicates = [
                i for i in allocator.free_chest_indices
                if struct.unpack_from("<HB", buf, upcoming.CHEST_TABLE_PC + i * 3) == (0x124, 0x17)
            ]
            if len(duplicates) >= 2:
                allocator.free_chest_indices = [duplicates[-1]]
        upcoming.stage_jabu_rooms(allocator)
        allocator.finalize_chests()

    # Spike Cave previously held Byrna. Retain its chest as a red rupee
    # across active rows in both installed tables.
    clen = struct.unpack_from("<H", buf, upcoming.CHEST_LEN_PC)[0]
    active_slots = (
        clen // 3
        if (0 < clen <= upcoming.CHEST_TABLE_RECORDS * 3 and clen % 3 == 0)
        else upcoming.CHEST_TABLE_RECORDS
    )
    tables = [upcoming.CHEST_TABLE_PC]
    if buf[upcoming.OOSX_META_PC:upcoming.OOSX_META_PC + 4] == b"OOSX":
        tables.append(upcoming.OOSX_CHEST_TABLE_PC)
    for table in tables:
        for slot in range(active_slots):
            offset = table + slot * 3
            if struct.unpack_from("<HB", buf, offset) == (0x117, 0x18):
                buf[offset + 2] = 0x36

    # Same south-west doorway as the Wayward house, translated from room
    # grid (8,18) to (0,19), with Jabu's room blockset, OOSD dungeon $20, and native exit cache.
    spec = dict(entrances.ENT85_SPEC)
    spec.update(Room=struct.pack("<H", 0x130), Blockset=b"\x01", Dungeon=b"\x20", Exit=b"\x00\x00",
                ScrollEdge=bytes([0x27, 0x26, 0x27, 0x27, 0, 0, 0, 1]))
    for field in ("XScroll", "XPos"):
        spec[field] = struct.pack("<H", int.from_bytes(spec[field], "little") - 0x1000)
    for field in ("YScroll", "YPos"):
        spec[field] = struct.pack("<H", int.from_bytes(spec[field], "little") + 0x200)
    for field, (base, width, empty) in entrances.ENT_ARRAYS.items():
        off = base + MAW_ENTRANCE * width
        buf[off:off + width] = spec[field]

    # Put the sparkle next to the existing treasure, reachable from entrance
    # $3D's SE quadrant. The same room also contains entrance $55 to the west. The central aisle is clear.
    ptr = struct.unpack_from("<H", buf, rooms.SPRITE_PTR_TABLE_PC + 0x11E * 2)[0]
    sort, actors, _ = rooms.parse_sprite_list(buf, ptr)
    actors.append(rooms.SpriteEntry(24, 26, 0xB8, subtype=6))
    rooms.Bank09SpriteAllocator(buf).write_room_sprites(0x11E, sort, actors)

    # Change only the village maps in both installed OW pointer tables. Unrelated
    # maps on this historical source have mismatched mirrors, so a global
    # editor save would rewrite data beyond this quest.
    directory = rosters.native.read_native_directory(bytes(buf), experimental_page_tile16=True)
    tables = rosters.sprite_pointer_tables(directory)
    if len(tables) != 6:
        raise ValueError("Expected native and legacy overworld roster tables")
    existing = {}
    for phase in range(3):
        for area, actor in [(0x7D, (0xB8, 20, 8)), (0x7A, (0xB8, 19, 9)), (0x75, None)]:
            offsets = [table + 2 * area for table in tables[phase::3]]
            ptr, mirror = [struct.unpack_from("<H", buf, off)[0] for off in offsets]
            if ptr != mirror:
                raise ValueError(f"Sprite pointer mismatch at {area:02X} phase {phase}")
            before = ow.read_ow_sprites_rom(buf, area, phase)
            after = list(before)
            if area == 0x75:
                after = [a for a in after if a not in [(0xA2, 13, 18), (0x58, 56, 27)]]
            elif actor not in after:
                after.append(actor)
            if after == before:
                existing[tuple(after)] = ptr
                continue
            key = tuple(after)
            if key not in existing:
                payload = rosters.encode_ow_sprite_list(tuple((y,x,s,"") for s,x,y in after))
                dest = rosters.allocate_top_down_run(buf, rosters.BANK09_OW_POOL_START,
                    rosters.BANK09_OW_POOL_END, len(payload), fill_byte=0xFF, margin_below=1)
                buf[dest:dest+len(payload)] = payload
                existing[key] = rosters.pc_to_bank09_ptr(dest)
            for off in offsets:
                struct.pack_into("<H", buf, off, existing[key])
    add_village_residents(buf, tables)
    rosters.refresh_sprite_checksums(buf, [])
    stage_village_terrain(buf)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        image = Path(tmp) / "candidate.sfc"
        image.write_bytes(buf)
        output.hardlink_to(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--skip-jabu-rooms", action="store_true",
                        help="Skip staging 0x130..0x134 headers/objects when Phase 3 already staged them")
    parser.add_argument("--expect-sha256", default=DEFAULT_EXPECT_SHA,
                        help="Optional expected SHA-256 hex digest of source ROM")
    args = parser.parse_args()
    stage(
        args.source,
        args.output,
        skip_jabu_rooms=args.skip_jabu_rooms,
        expect_sha256=args.expect_sha256,
    )
