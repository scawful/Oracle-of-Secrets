"""Read the approved fish house's display pixels independently of its collision words."""
import json

def _colors(pattern, palette):
    pixels = []
    for y in range(8):
        planes = (pattern[y*2], pattern[y*2+1], pattern[16+y*2], pattern[17+y*2])
        for x in range(7, -1, -1):
            index = sum(((value >> x) & 1) << plane for plane, value in enumerate(planes))
            pixels.append(palette[index] if index else None)
    return tuple(pixels)

def load_fish_house(root, source, page_definitions):
    # The accepted R7 houses use page-local $089; the old one-house variant uses $EB1.
    if root is not None and tuple(page_definitions.get((0xA0, 0x89), ())) == (10484,) * 4:
        return _load_art(root / 'Data/graphics/sea_zora_domain/buildings/region-a0.json')
    # Screen, tile coordinate and entrance ID of expanded row $86.
    if (root is None or source[0x2F000A:0x2F000C] != b'\xa0\x00'
            or source[0x2F010A:0x2F010C] != b'\x96\x05' or source[0x2F0205] != 0x47):
        return {}
    if tuple(page_definitions.get((0xa0, 0xeb1), ())) != (10484, 10484, 10484, 10484):
        return {}
    path = root / 'Data/graphics/sea_zora_domain/buildings/fishing-village.json'
    return _load_art(path)

def load_silver_arch(root, page_definitions):
    """Recover the accepted R7 arch pixels on their saved semantic page rows."""
    if root is None or any(tuple(page_definitions.get((0x98, tile), ())) != (7604,) * 4
                           for tile in (0x80, 0xA1)):
        return {}
    return _load_art(root / 'Data/graphics/sea_zora_domain/buildings/region-90.json')

def _load_art(path):
    data = json.loads(path.read_text())
    raw = path.with_suffix('.4bpp').read_bytes()
    characters = data['characters']
    patterns = [raw[i:i+32] for i in range(0, len(raw), 32)]
    if len(characters) != len(patterns):
        raise ValueError(
            f"Character count mismatch in {path}: {len(characters)} characters vs {len(patterns)} tiles"
        )
    static = dict(zip(characters, patterns))
    animation = {int(k):tuple(bytes.fromhex(f) for f in frames) for k, frames in data['animated'].items()}
    result = {}
    for page, tiles in data['page_tiles'].items():
        for tile, display in tiles.items():
            for quadrant, word in enumerate(display):
                char = word & 1023
                row = (word >> 10 & 7) * 16
                patterns = animation[char] if char in animation else (static[char],)
                frames = tuple(_colors(pattern, data['palette'][row:row+16]) for pattern in patterns)
                result[int(page, 16), int(tile, 16), quadrant] = (
                    data['source_words'][page][tile][quadrant], word, frames)
    # The artist's six rows fit the native shore and every house quadrant.
    rows = [set(data['palette'][start+1:start+16]) for start in range(32, 128, 16)]
    return {'tiles': result, 'rows': rows}
