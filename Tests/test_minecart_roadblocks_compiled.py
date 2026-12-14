"""Exercise the passenger stop tiles and per-wheel rubble probes on a built ROM."""
import argparse
import re
import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_d6_chu_gate_97_compiled import native_run  # noqa: E402


def check_stop(f, direction, tile):
    """Use a coasting cart to exercise the normal stop without resetting Link."""
    slot = 5
    f.cpu.db = 0x31
    f.cpu.x = slot
    f.spr('SprAction', direction + 2, slot)
    f.spr('SprMiscB', direction, slot)
    f.spr('SprMiscD', 0, slot)
    f.spr('SprMiscG', 2, slot)
    f.spr('SprSubtype', 10, slot)
    f.put(f.addr('SPRTILE'), tile)
    native_run(f, f.addr('CheckForStopTiles'))
    expected = tile == (0xB7, 0xBA, 0xB8, 0xB9)[direction]
    assert f.cpu.c == expected, (direction, tile, expected)
    facing = (direction + 2) % 4 if expected else direction
    assert f.spr('SprMiscB', slot=slot) == facing
    assert f.spr('SprAction', slot=slot) == (1 - direction % 2 if expected else direction + 2)


def check_roadblocks(f, direction, plane, wheel):
    """Follow one lane in 3px steps, with different object slots at two crossings."""
    vx, vy = ((0, -1), (1, 0), (0, 1), (-1, 0))[direction]
    # Each obstruction touches one wheel only. Swap wheels at the second rock.
    def cell(distance, side):
        x = 24 + vx * distance + abs(vy) * side
        y = 24 + vy * distance + abs(vx) * side
        return 0x7F2000 + plane * 0x1000 + y * 64 + x

    first = cell(4, wheel)
    second = cell(9, 1 - wheel)
    slot = 5
    f.cpu.db = 0x31
    f.cpu.x = slot
    f.put(0x1B, 1)
    f.spr('SprAction', direction + 2, slot)
    f.spr('SprFloor', plane, slot)

    def contact(distance_px):
        f.word(f.addr('SprCachedX'), 192 + vx * distance_px)
        f.word(f.addr('SprCachedY'), 192 + vy * distance_px)
        native_run(f, f.addr('LooseRubble_CartAhead'), long_return=True)
        assert f.cpu.x == slot and f.cpu.mf and f.cpu.xf
        return f.cpu.c

    def first_hit():
        return next((n for n in range(0, 100, 3) if contact(n)), None)

    # A tagged collision tile on the other floor shares the interactive slot table.
    for target, tag in ((first, 0x72), (second, 0x7F)):
        f.put(target ^ 0x1000, tag)
    f.word(0x0504, 0x5051)
    f.word(0x051E, 0x5051)
    assert first_hit() is None
    f.put(first, 0x72)
    f.put(second, 0x7F)
    hit1 = first_hit()
    assert hit1 is not None and 0 < hit1 < 40, (direction, plane, wheel, hit1)
    f.word(0x0504, 0x5050)  # First punch cracks the rock.
    assert first_hit() == hit1
    f.word(0x0504, 0x3030)
    rail = 0xB0 if vx else 0xB1
    f.put(first, rail)
    hit2 = first_hit()
    assert hit2 is not None and hit2 - hit1 in (39, 42), (hit1, hit2)
    f.word(0x051E, 0x5050)
    assert first_hit() == hit2
    f.word(0x051E, 0x3030)
    f.put(second, rail)
    assert first_hit() is None
    # Other interactive objects can own the same collision IDs.
    f.put(first, 0x72)
    f.word(0x0504, 0x1010)
    assert first_hit() is None
    for addr in (first, second, first ^ 0x1000, second ^ 0x1000):
        f.put(addr, 0)


def check_return_to_roadblock(f, direction, plane):
    """Run sprite Main, unload, and run real room-sprite Prep in a different slot."""
    route = 10
    marker = f.addr('Minecart_RubbleParking') + 2 * route
    origin = (0x1370, 0x1310)
    vx, vy = ((0, -1), (1, 0), (0, 1), (-1, 0))[direction]
    # The front edge probes four pixels beyond the anchor going backwards
    # and sixteen going forwards. Put a tagged rock across its first wheel.
    probe_x = origin[0] + (16 if vx == 1 else -4 if vx == -1 else 4)
    probe_y = origin[1] + (16 if vy == 1 else -4 if vy == -1 else 4)
    collision = 0x7F2000 + plane * 0x1000 + ((probe_y % 512) // 8) * 64 + (probe_x % 512) // 8
    f.put(collision, 0x73)
    f.word(0x0506, 0x5051)
    f.word(marker, 0)
    f.word(0xA0, 0x99)
    f.put(0x1B, 1)
    f.put(0x35, 1)
    f.word(0x07EA, 5)
    f.put(0x07E8, route)
    f.cpu.db = 0x31

    def place(slot, x, y):
        f.cpu.x = slot
        for name, value in (('SprX', x), ('SprXH', x >> 8), ('SprY', y),
                            ('SprYH', y >> 8), ('SprState', 9), ('SprType', 0xA3),
                            ('SprSubtype', route), ('SprFloor', plane), ('SprMiscA', 0),
                            ('SprMiscG', 0), ('SprMiscB', 0), ('SprAction', 0)):
            f.spr(name, value, slot)
        f.word(f.addr('SprCachedX'), x)
        f.word(f.addr('SprCachedY'), y)

    place(5, *origin)
    f.spr('SprMiscB', direction, 5)
    f.spr('SprMiscC', (0, 3, 1, 2)[direction], 5)
    f.spr('SprAction', 2 + direction, 5)
    native_run(f, f.addr('Sprite_Minecart_Main'))
    assert f.get(0x35) == 0 and f.get(marker) == (0x80 | direction)
    assert f.get(marker + 1) == plane and f.get(0x0728 + 2 * route) == 0x99
    f.spr('SprState', 0, 5)

    def reload(room, coords):
        place(7, *coords)
        f.spr('SprFloor', 0, 7)  # the loaded sprite gets the saved rail plane
        f.word(0x048E, room)
        native_run(f, f.addr('Sprite_Minecart_Prep'), long_return=True)

    reload(0x89, (0x1270, 0x1110))
    assert f.spr('SprState', slot=7) == 0, 'another room duplicated the cart'
    f.word(0xA0, 0x89)  # still names the departing room during incoming Prep
    reload(0x99, (0x1350, 0x1380))
    assert f.spr('SprState', slot=7) == 9 and f.spr('SprFloor', slot=7) == plane
    for index, axis in enumerate(('X', 'Y')):
        coord = f.spr('Spr' + axis, slot=7) | (f.spr('Spr' + axis + 'H', slot=7) << 8)
        assert coord == origin[index], (axis, coord, origin)
    native_run(f, f.addr('Minecart_SetStartFromStopTile'))
    assert f.spr('SprMiscB', slot=7) == direction
    assert f.spr('SprAction', slot=7) == 1 - direction % 2
    # A second same-route anchor must not recreate the same saved cart twice.
    place(8, 0x1340, 0x1380)
    native_run(f, f.addr('Sprite_Minecart_Prep'), long_return=True)
    assert f.spr('SprState', slot=8) == 0
    f.cpu.x = 7
    f.word(0xA0, 0x99)
    native_run(f, f.addr('StopCart'))
    assert f.get(marker) == 0 and f.get(marker + 1) == 0
    f.spr('SprState', 0, 7)
    f.put(collision, 0)


def check_recall(f, at_destination):
    slot, route = 6, 13
    markers = f.addr('Minecart_RubbleParking')
    for name, value in (('SprState', 9), ('SprType', 0xA3), ('SprSubtype', route),
                        ('SprAction', 0), ('SprMiscG', 0),
                        ('SprX', 0xC0 if at_destination else 0x80), ('SprXH', 0x11),
                        ('SprY', 0xB0), ('SprYH', 0x1B),
                        ('SprFloor', 1)):
        f.spr(name, value, slot)
    f.word(markers + 2 * route, 0x183)
    f.word(markers + 2 * 10, 0x182)
    f.put(0x00, route)
    f.word(0x02, 0xD8)
    f.word(0x04, 0x11C0)
    f.word(0x06, 0x1BB0)
    f.put(0x08, 3)
    f.cpu.db = 0x2C
    native_run(f, f.addr('D6CartCircuit_CallSelected'))
    assert f.get(markers + 2 * route) == 0 and f.get(markers + 2 * route + 1) == 0
    assert f.get(markers + 2 * 10) == 0x82 and f.get(markers + 2 * 10 + 1) == 1
    assert f.get(0x0728 + 2 * route) == 0xD8
    assert f.spr('SprFloor', slot=slot) == 0
    f.cpu.x = slot
    f.cpu.db = 0x31
    native_run(f, f.addr('UpdateCachedCoords'))
    f.word(0x22, 0x11C0)
    f.word(0x20, 0x1BA5)
    f.put(0xEE, 0)
    f.put(0x35, 0)
    native_run(f, f.addr('CheckIfPlayerCanBoard'))
    assert f.cpu.c, 'Link cannot board the recalled cart on the dock floor'


def check_visit_reset(f):
    markers = f.addr('Minecart_RubbleParking')
    # ResetTrackVars replaces a HUD call. Only stub that unrelated display work.
    f.stubs[f.addr('RebuildHUD_Keys')] = 'RebuildHUD_Keys'
    for offset in range(64):
        f.put(markers + offset, 0xFF)
    native_run(f, f.addr('ResetTrackVars'), long_return=True)
    assert all(f.get(markers + offset) == 0 for offset in range(64))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('--symbols', required=True, type=Path)
    args = parser.parse_args()
    labels = {name: int(bank + offset, 16) for bank, offset, name in re.findall(
        r'^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$', args.symbols.read_text(), re.M)}
    f = Fixture(load_lakesnes_lib(cpu_cls=Cpu), args.rom.read_bytes(), labels)
    try:
        for direction in range(4):
            for tile in range(0xB7, 0xBB):
                check_stop(f, direction, tile)
            for plane in (0, 1):
                check_return_to_roadblock(f, direction, plane)
                for wheel in (0, 1):
                    check_roadblocks(f, direction, plane, wheel)
        for at_destination in (False, True):
            check_recall(f, at_destination)
        check_visit_reset(f)
        print('Passed 16 approach/stop combinations, 16 two-roadblock scenarios, '
              'eight parked-cart reloads, selective recall and dungeon visit reset.')
    finally:
        f.close()


if __name__ == '__main__':
    main()
