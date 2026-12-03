"""Pack the eight compass views of the Four Swords Tail into one SNES OBJ page."""
from pathlib import Path
import struct
from PIL import Image

out = Path(__file__).resolve().parent
catalog = next((Path.home() / 'Zelda/Graphics/Minish').glob('*Four Swords - Enemies & Bosses - Enemies.png'))
src = Image.open(catalog).convert('RGB').crop((2, 385, 258, 538))
bg = src.getpixel((0, 0))
# E, SE, S, SW, W, NW, N, NE. The blade points away from the head.
parts = {
    'Head': [(222,49,240,70),(174,106,198,127),(100,109,121,127),(22,104,46,125),
             (10,50,28,71),(23,7,46,30),(99,9,120,27),(174,9,197,32)],
    'Link': [(102,33,118,47),(121,35,136,51),(142,54,156,70),(120,73,135,89),
             (101,76,117,90),(65,73,80,89),(47,53,61,69),(66,35,81,51)],
    'Gold': [(172,58,179,72),(173,44,184,55),(187,44,201,51),(204,44,215,55),
             (209,58,216,72),(204,75,215,86),(187,79,201,86),(173,75,184,86)],
}
colors = [bg] + sorted(set.union(*(set(src.crop(r).getdata()) for rs in parts.values() for r in rs)) - {bg})
assert len(colors) == 16
palette = {rgb:i for i,rgb in enumerate(colors)}
tiles = {}
tables = []

def flips(tile):
    return (tile, tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
            tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM), tile.transpose(Image.Transpose.ROTATE_180))

def split(pose, left, top):
    padded = Image.new('RGB', (32,32), bg)
    padded.paste(pose, (left,top))
    pieces = []
    for y in range(0,32,8):
        for x in range(0,32,8):
            tile = padded.crop((x,y,x+8,y+8))
            if tile.getcolors() == [(64,bg)]:
                continue
            data,flip = min((p.tobytes(),i) for i,p in enumerate(flips(tile)))
            pieces.append((data,flip,x-left-pose.width//2,y-top-pose.height//2))
    return pieces

for group,boxes in parts.items():
    tables.append(f'Tail{group}Poses: dw '+','.join(f'Tail{group}{i}' for i in range(8)))
    for i,rect in enumerate(boxes):
        pose = src.crop(rect)
        layouts = (split(pose,x,y) for y in range(8) for x in range(8))
        chosen = min(layouts,key=lambda ps:(len({b for b,*_ in ps}-tiles.keys()),len(ps)))
        words = [len(chosen)]
        proof = Image.new('RGB',(48,48),bg)
        for data,flip,x,y in chosen:
            tile = tiles.setdefault(data,len(tiles))
            words.extend((x&255,y&255,0xC0+tile,0x3D | (flip<<6)))
            fragment = flips(Image.frombytes('RGB',(8,8),data))[flip]
            proof.paste(fragment,(24+x,24+y))
        assert proof.crop((24-pose.width//2,24-pose.height//2,24-pose.width//2+pose.width,24-pose.height//2+pose.height)).tobytes()==pose.tobytes()
        tables.append(f'Tail{group}{i}: db '+','.join(f'${b:02X}' for b in words))
assert len(tiles)<=64, len(tiles)
sheet = Image.new('RGB',(128,32),bg)
for raw,i in tiles.items():
    sheet.paste(Image.frombytes('RGB',(8,8),raw),((i%16)*8,(i//16)*8))
data=bytearray()
for v in range(0,32,8):
    for u in range(0,128,8):
        for pair in (0,2):
            for y in range(v,v+8):
                for plane in (pair,pair+1):
                    data.append(sum(((palette[sheet.getpixel((u+x,y))]>>plane)&1)<<(7-x) for x in range(8)))
(out/'tail.4bpp').write_bytes(data)
(out/'tail.pal').write_bytes(struct.pack('<16H',0,*[r//8+(g//8<<5)+(b//8<<10) for r,g,b in colors[1:]]))
sheet.save(out/'tail.png')
(out/'poses.asm').write_text('\n'.join(tables)+'\n')
print(f'{len(tiles)} / 64 tiles, 24 direction poses verified against donor')
