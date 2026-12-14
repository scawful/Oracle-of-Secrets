#!/usr/bin/env python3
"""CPU harness, not earned play: D1 Manhandla ($5A) timing and fairness.

Drives the compiled boss code (GrottoManhandla_TryRun, bank $3C) frame by frame
inside LakeSnes' 65816 core. Real bytes run for: the boss state machine, jaws,
spores, Sprite_Move, Sprite_ApplySpeedTowardsPlayer, Sprite_SpawnDynamically,
Sprite_CheckActive, the vanilla Link/sprite hitbox overlap and the vanilla
bump-damage table (Sprite_CheckDamageToPlayerSameLayer).

Modelled in Python and labelled so in the report:
  - frame timers (A-E decrement once a frame), the NMI bloom upload counter
    (six VBlank transfers), the camera (follows Link, clamped to the 512x512 room),
  - Link: position, 58-frame mercy ($031F=$3A after a hit, from Link_ControlHandler),
    the sword (1 HP per swing, one swing per 16 frames, reach 30 px from the core),
    the Gust Jar cone ($0273/$0277),
  - Sprite_CheckTileCollision (room rectangle only), Sprite_CheckDamageFromPlayer
    (no-op; swings are applied by the model), Sprite_KillFriends.
Nothing here is controller play, a savestate or a rendered frame.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Cpu, Fixture

import os
ROOT = Path(os.environ.get("OOS_ROOT") or Path(__file__).resolve().parents[1])
BODY = 0                       # actor slot used for the body
ROOM_X0, ROOM_Y0 = 0x1400, 0x0A00   # room $5A = row 5, column $A, 512x512
ROOM_W = ROOM_H = 512
# vanilla timer arrays (A..E), decremented once per frame by the engine
TIMERS = (0x0DF0, 0x0E00, 0x0E10, 0x0EE0, 0x0F10)
# sprite arrays
SPR = dict(Y=0x0D00, X=0x0D10, YH=0x0D20, XH=0x0D30, YS=0x0D40, XS=0x0D50,
           ACT=0x0D80, STATE=0x0DD0, TYPE=0x0E20, SUB=0x0E30, HP=0x0E50,
           MA=0x0DA0, MB=0x0DB0, MC=0x0DE0, MD=0x0E90, ME=0x0EB0, MF=0x0EC0,
           MG=0x0ED0, TD=0x0EE0, TC=0x0E10, TA=0x0DF0, FLOOR=0x0F20,
           HITBOX=0x0F60, GFX=0x0E60, DEATH=0x0EF0)

# Manhandla action ids (manhandla_grotto.asm)
A_NAME = {0: 'intro', 1: 'patrol', 2: 'head_tell', 3: 'bloom', 4: 'guard',
          5: 'rush_tell', 6: 'rush', 7: 'open'}


def warn_constant(rom, syms):
    """The compiled bloom-warning timer value: LDA.w SprTimerD,X : CMP.b #warn in BloomSpread."""
    off = lorom_off(0x3C0000 | (syms['Oracle_GrottoManhandla_BloomSpread'] & 0xFFFF))
    seg = bytes(rom[off:off + 0x30])
    k = seg.index(bytes([0xBD, 0xE0, 0x0E, 0xC9]))
    return seg[k + 4]


def labels(sym_path, root=ROOT):
    out = {m[3]: int(m[1] + m[2], 16) for m in re.finditer(
        r'(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$', sym_path.read_text())}
    out.update({n: int(v, 16) for n, v in re.findall(
        r'(?m)^(\w+)\s*=\s*\$([0-9A-Fa-f]+)', (root / 'Core/symbols.asm').read_text())})
    return out


class Arena(Fixture):
    """Fixture with the engine services the boss needs, real where possible."""

    def __init__(self, lib, rom, syms, link_hearts=3, sword=1):
        super().__init__(lib, rom, syms)
        self.warn_td = warn_constant(rom, syms)
        self.stubs.clear()
        for n in ('Sprite_CheckTileCollision', 'Sprite_CheckDamageFromPlayer',
                  'Sprite_DamageFlash_Long', 'Sprite_KillFriends'):
            a = self.addr(n)
            assert a is not None, n
            self.stubs[a] = n
        self.frame = 0
        self.events = []           # damage / tell / spawn log
        self.link_dmg_units = 0
        self.mercy_hits_blocked = 0
        self.sword_cd = 0
        self.seen_spores = set()
        self.spore_origin = {}
        self.last_hit_frame = -999
        self.tell_onset = {}       # (slot, kind) -> frame the tell began
        self.prev_act = {}
        self.invulnerable = False  # sweep mode: log every overlap, never block
        self.put(0x1B, 1); self.put(0xA1, 0); self.word(0xA0, 0x5A)
        self.put(0x10, 7); self.put(0x11, 0); self.put(0xEE, 0)
        self.word(0x90, 0x0800); self.word(0x92, 0x0A00)
        self.put(0x7EF359, sword); self.put(0x7EF35B, 0)       # sword 1, green mail
        self.put(0x7EF36C, link_hearts * 8); self.put(0x7EF36D, link_hearts * 8)
        self.word(0x20, 0x0BC0); self.word(0x22, 0x1500)
        self.put(0x2F, 0)
        self.put(0x0F00, 0)
        self.put(0x7F5AFD, 1)      # GrottoManhandla_VramState: graphics loaded

    # engine stubs ---------------------------------------------------------
    def stub(self, name):
        x = self.cpu.x
        if name == 'Sprite_CheckTileCollision':
            sx = self.sprite_xy(x)
            blocked = not (ROOM_X0 + 0x20 <= sx[0] <= ROOM_X0 + ROOM_W - 0x20 and
                           ROOM_Y0 + 0x30 <= sx[1] <= ROOM_Y0 + ROOM_H - 0x30)
            self.acc(int(blocked))
        # others: no-op (ABI stub returns RTL)

    def w(self, addr):
        return self.get(addr) | (self.get(addr + 1) << 8)

    def sprite_xy(self, s):
        return (self.get(SPR['X'] + s) | self.get(SPR['XH'] + s) << 8,
                self.get(SPR['Y'] + s) | self.get(SPR['YH'] + s) << 8)

    def link(self):
        return self.w(0x22), self.w(0x20)

    def set_link(self, x, y):
        self.word(0x22, x); self.word(0x20, y)

    # frame step -----------------------------------------------------------
    def camera(self):
        lx, ly = self.link()
        cx = min(max(lx - 120, ROOM_X0), ROOM_X0 + ROOM_W - 256)
        cy = min(max(ly - 104, ROOM_Y0), ROOM_Y0 + 0xE0)
        for a in (0xE0, 0xE2, 0x11E, 0x120): self.word(a, cx)
        for a in (0xE6, 0xE8, 0x122, 0x124): self.word(a, cy)

    def actors(self):
        return [s for s in range(16) if self.get(SPR['STATE'] + s) and self.get(SPR['TYPE'] + s) == 0x88]

    def body_action(self):
        return self.get(SPR['ACT'] + BODY)

    def step(self, gust=None):
        """Advance one frame. gust=None|1 (inhale)|2 (release wave at pos)."""
        self.frame += 1
        self.put(0x1A, self.frame)
        for s in range(16):
            if self.get(SPR['STATE'] + s):
                for t in TIMERS:
                    v = self.get(t + s)
                    if v: self.put(t + s, v - 1)
                if self.get(SPR['STATE'] + s) == 6 and self.get(0x0DF0 + s) == 0 and self.get(0x0E10 + s) == 0:
                    pass
        # NMI bloom upload: one transfer a frame, six in all (NmiUpload)
        vs = self.get(0x7F5AFD)
        if 0xA0 <= vs < 0xA6:
            vs += 1
            self.put(0x7F5AFD, 2 if vs == 0xA6 else vs)
        if self.get(0x031F): self.put(0x031F, self.get(0x031F) - 1)
        if self.get(0x4D) and self.frame - self.last_hit_frame > 14: self.put(0x4D, 0)
        if self.sword_cd: self.sword_cd -= 1
        if gust is None:
            self.put(0x0273, 0)
        else:
            self.put(0x0273, gust)
        self.camera()
        lx, ly = self.link()
        for s in range(15, -1, -1):
            st = self.get(SPR['STATE'] + s)
            if st != 9 or self.get(SPR['TYPE'] + s) != 0x88: continue
            sx, sy = self.sprite_xy(s)
            self.word(0x0FD8, sx); self.word(0x0FDA, sy)
            sub = self.get(SPR['SUB'] + s)
            before_act = self.get(SPR['ACT'] + s)
            hp_before = self.get(0x7EF36D)
            self.cpu.db = 0x00
            self.cpu.c = False
            self.put(0x0373, 0)
            self.call('GrottoManhandla_TryRun', x=s, long_return=True, limit=60000)
            dmg = self.get(0x0373)
            if sub == 0:
                if self.get(SPR['ACT'] + s) == 7 and self.get(SPR['TD'] + s) == self.warn_td:
                    self.events.append(dict(f=self.frame, kind='warn'))
                act = self.get(SPR['ACT'] + s)
                if act != self.prev_act.get(s):
                    self.prev_act[s] = act
                    self.events.append(dict(f=self.frame, kind='action', action=A_NAME.get(act, act)))
            if dmg:
                self.register_hit(s, sub, dmg, before_act)
                self.put(0x0373, 0)
        for s in range(16):
            if s not in self.seen_spores and self.get(SPR['STATE'] + s) == 9 and \
                    self.get(SPR['TYPE'] + s) == 0x88 and self.get(SPR['SUB'] + s) == 0x0A:
                self.seen_spores.add(s)
                self.spore_origin[s] = 'flank' if self.body_action() == 7 else 'head'
                self.events.append(dict(f=self.frame, kind='spore_spawn', slot=s,
                                        xy=self.sprite_xy(s), spd=(self.get(SPR['XS'] + s), self.get(SPR['YS'] + s)),
                                        body_action=A_NAME.get(self.body_action(), '?')))
            elif s in self.seen_spores and self.get(SPR['STATE'] + s) != 9:
                self.seen_spores.discard(s)
        # Link bookkeeping for a killed head: poof state 6 expires after 16 frames
        for s in range(16):
            if self.get(SPR['STATE'] + s) == 6 and self.get(SPR['TYPE'] + s) == 0x88:
                c = self.get(0x0F50 + s) + 1
                self.put(0x0F50 + s, c)
                if c > 16: self.put(SPR['STATE'] + s, 0); self.put(0x0F50 + s, 0)

    def register_hit(self, s, sub, dmg, act_id=None):
        bx, by = self.sprite_xy(BODY)
        sx, sy = self.sprite_xy(s)
        lx, ly = self.link()
        cx, cy = self.w(0xE2), self.w(0xE8)
        on_screen = (cx <= sx + 8 and sx - 8 < cx + 256 and cy <= sy + 8 and sy - 8 < cy + 224)
        name = 'body' if sub == 0 else ('spore' if sub == 0x0A else 'jaw%d' % sub)
        act = A_NAME.get(act_id if sub == 0 else self.body_action(), '?')
        origin = self.spore_origin.get(s) if sub == 0x0A else None
        ev = dict(origin=origin, f=self.frame, kind='damage', src=name, slot=s, units=dmg, body_action=act,
                  on_screen=on_screen, src_xy=(sx, sy), link_xy=(lx, ly),
                  body_timer_d=self.get(SPR['TD'] + BODY), mercy=self.get(0x031F))
        self.events.append(ev)
        if self.invulnerable:
            self.put(0x4D, 0); self.put(0x031F, 0)
            return
        if self.get(0x031F):
            self.mercy_hits_blocked += 1
            return
        hp = self.get(0x7EF36D)
        self.put(0x031F, 0x3A)
        self.last_hit_frame = self.frame
        self.put(0x7EF36D, max(hp - dmg, 0))
        self.link_dmg_units += dmg

    # actions the boss scene needs -------------------------------------------
    def spawn_boss(self, x=0x1500, y=0x0B00):
        s = BODY
        for a in range(0x0D00, 0x1000, 0x10):
            for i in range(16): self.put(a + i, 0)
        self.put(SPR['STATE'] + s, 9); self.put(SPR['TYPE'] + s, 0x88)
        self.put(SPR['X'] + s, x & 255); self.put(SPR['XH'] + s, x >> 8)
        self.put(SPR['Y'] + s, y & 255); self.put(SPR['YH'] + s, y >> 8)
        self.put(SPR['FLOOR'] + s, 0)
        self.call('GrottoManhandla_TryPrep', x=s, long_return=True)
        self.put(0x7F5AFD, 1)

    def heads(self):
        return [s for s in range(16) if self.get(SPR['STATE'] + s) == 9 and self.get(SPR['TYPE'] + s) == 0x88
                and 1 <= self.get(SPR['SUB'] + s) <= 4]

    def kill_head(self, s):
        self.put(SPR['STATE'] + s, 6); self.put(SPR['HP'] + s, 0); self.put(0x0F50 + s, 0)

    def swing_core(self):
        """Sword 1 swing: -1 core HP when exposed and Link is within reach."""
        if self.sword_cd or self.body_action() != 7: return False
        bx, by = self.sprite_xy(BODY)
        lx, ly = self.link()
        if abs(lx + 8 - bx) > 36 or abs(ly + 8 - by) > 36: return False
        hp = self.get(SPR['HP'] + BODY)
        if hp: self.put(SPR['HP'] + BODY, hp - 1)
        self.sword_cd = 16
        self.events.append(dict(f=self.frame, kind='swing', core_hp=hp - 1 if hp else 0))
        return True


def make(lib, rom, syms, **kw):
    a = Arena(lib, rom, syms, **kw)
    a.spawn_boss()
    return a


def intro(a, link=(0x1500, 0x0BD0), then=None):
    """Run the real intro. Link enters at the south door, walks north at 1 px/frame
    (the plant wakes once he is north of $0B88), then stands at `then` if given."""
    a.set_link(*link)
    for _ in range(600):
        lx, ly = a.link()
        if a.body_action() == 0 and ly > 0x0B60 and a.frame >= 4:
            a.set_link(lx, ly - 1)
        a.step()
        if a.body_action() == 1 and len(a.heads()) == 4:
            if then: a.set_link(*then)
            return a.frame
    raise AssertionError('Manhandla never woke')


def run_until(a, pred, limit=3000, **kw):
    for _ in range(limit):
        a.step(**kw)
        if pred(a): return a.frame
    raise AssertionError('predicate never true')


# ----------------------------------------------------------------------------
# measurements
# ----------------------------------------------------------------------------
def lorom_off(addr24):
    return ((addr24 >> 16) & 0x7F) * 0x8000 + ((addr24 & 0xFFFF) - 0x8000)


def episodes(events):
    """Group consecutive per-frame overlaps into episodes and attach the tell lead.

    lead = frames from the announcing tell to the first overlapping frame:
      head spore  -> start of head_tell
      body rush   -> start of rush_tell
      flank spore -> the bloom warning (SFX $2A + quiver)
      closed body in guard -> start of the guard action (no tell; bump only)
    """
    acts = [e for e in events if e['kind'] == 'action']
    warns = [e['f'] for e in events if e['kind'] == 'warn']
    out, last = [], {}
    for e in events:
        if e['kind'] != 'damage': continue
        key = (e['src'], e['body_action'], e.get('origin'))
        if key in last and e['f'] - last[key] <= 3:
            last[key] = e['f']; continue
        last[key] = e['f']
        before = [a for a in acts if a['f'] <= e['f']]
        cur = before[-1] if before else dict(f=0, action='?')
        def start_of(name):
            c = [a['f'] for a in before if a['action'] == name]
            return c[-1] if c else None
        if e['src'] == 'spore' and e.get('origin') == 'flank':
            w = [w for w in warns if w <= e['f']]
            tell, kind = (w[-1] if w else None), 'flank_spore'
        elif e['src'] == 'spore':
            tell, kind = start_of('head_tell'), 'head_spore'
        elif e['body_action'] == 'rush':
            tell, kind = start_of('rush_tell'), 'rush_body'
        elif e['body_action'] == 'guard':
            tell, kind = cur['f'], 'guard_body_bump'
        else:
            tell, kind = cur['f'], e['src'] + '_' + e['body_action']
        out.append(dict(f=e['f'], kind=kind, lead=(e['f'] - tell) if tell is not None else None,
                        on_screen=e['on_screen'], link=e['link_xy']))
    return out


def summarize(eps):
    by = {}
    for e in eps:
        d = by.setdefault(e['kind'], dict(n=0, min_lead=None, offscreen=0))
        d['n'] += 1
        if e['lead'] is not None:
            d['min_lead'] = e['lead'] if d['min_lead'] is None else min(d['min_lead'], e['lead'])
        if not e['on_screen']: d['offscreen'] += 1
    return by


def measure_clear_bloom(lib, rom, syms):
    a = make(lib, rom, syms)
    intro(a)
    for h in a.heads(): a.kill_head(h)
    t0 = a.frame
    run_until(a, lambda a: a.body_action() == 3)
    t_bloom = a.frame
    # frame the flower art is visibly open: ShowBloom runs when TimerD < $1C and upload ready
    run_until(a, lambda a: a.get(SPR['TD'] + BODY) < 0x1C and a.get(0x7F5AFD) == 2)
    t_flower = a.frame
    run_until(a, lambda a: a.body_action() == 7)
    return dict(heads_dead_to_bloom_start=t_bloom - t0, bloom_start_to_flower_art=t_flower - t_bloom,
                bloom_start_to_vulnerable=a.frame - t_bloom, open_window=0x68)


def follow(a, tx, ty, speed=1):
    lx, ly = a.link()
    dx = max(-speed, min(speed, tx - lx)); dy = max(-speed, min(speed, ty - ly))
    a.set_link(lx + dx, ly + dy)


def play_policy(lib, rom, syms, hearts, wind, frames=4200, stay=False):
    """A patient D1-entry Link, scripted: kill the jaws (modelled as dead after 200 frames of
    standing off), then strike the exposed core and retreat; optionally open the guard with
    the Gust Jar inhale held in front of the body. Real damage rules, 58-frame mercy."""
    a = make(lib, rom, syms, link_hearts=hearts)
    intro(a, then=(0x1500, 0x0BC0))
    for _ in range(200): a.step()
    for h in a.heads(): a.kill_head(h)
    a.put(0x2F, 0); a.put(0x0277, 0)
    opened_by = []
    inhale = 0
    gust = None
    for _ in range(frames):
        act = a.body_action()
        bx, by = a.sprite_xy(BODY)
        lx, ly = a.link()
        gust = None
        if stay:
            # careless worst case: never retreats, glued 16 px south of the core, swings when open
            follow(a, bx - 8, by + 16)
            a.swing_core()
            if wind and act in (4, 5):
                a.put(0x0277, 0); gust = 1
        elif act == 7:
            follow(a, bx - 8, by + 16)
            a.swing_core()
        elif wind and act in (4, 5) and abs(bx - lx) < 150 and abs(by - ly) < 150:
            follow(a, bx - 8, by + 56)
            a.put(0x0277, 0); gust = 1
        else:
            # keep clear: walk away from the body, but stay in the room
            fx = lx + (8 if lx >= bx else -8); fy = ly + (8 if ly >= by else -8)
            fx = min(max(fx, ROOM_X0 + 0x40), ROOM_X0 + ROOM_W - 0x50)
            fy = min(max(fy, ROOM_Y0 + 0x50), ROOM_Y0 + ROOM_H - 0x60)
            follow(a, fx, fy)
        prev = act
        a.step(gust=gust)
        if prev in (4, 5) and a.body_action() == 7 and wind: opened_by.append(a.frame)
        if a.get(0x7EF36D) == 0 or a.get(SPR['STATE'] + BODY) != 9: break
    return dict(hearts_start=hearts, wind_policy=wind, stay_policy=stay, frames_used=a.frame,
                link_hp_units_left=a.get(0x7EF36D), damage_units_taken=a.link_dmg_units,
                core_hp_left=a.get(SPR['HP'] + BODY),
                boss_dead=a.get(SPR['STATE'] + BODY) != 9,
                wind_opens=opened_by,
                swings=len([e for e in a.events if e['kind'] == 'swing']),
                episodes=summarize(episodes(a.events))), a


def wind_open_latency(lib, rom, syms):
    a = make(lib, rom, syms)
    intro(a, then=(0x1500, 0x0BC0))
    for h in a.heads(): a.kill_head(h)
    run_until(a, lambda a: a.body_action() == 4)
    t0 = a.frame
    a.invulnerable = True
    for _ in range(600):
        bx, by = a.sprite_xy(BODY)
        follow(a, bx - 8, by + 56)
        a.put(0x0277, 0)
        a.step(gust=1)
        if a.body_action() == 7: break
    inhale = a.frame - t0
    # release wave straight into a fresh guard
    b = make(lib, rom, syms)
    intro(b, then=(0x1500, 0x0BC0))
    for h in b.heads(): b.kill_head(h)
    run_until(b, lambda b: b.body_action() == 4)
    bx, by = b.sprite_xy(BODY)
    b.word(0x027B, bx); b.word(0x027D, by)
    b.step(gust=2)
    return dict(inhale_frames_to_open=inhale, wave_frames_to_open=1 if b.body_action() == 7 else None)


def sweep(lib, rom, syms, grid, heads_alive=500, frames=1100):
    allep = []
    for x in range(ROOM_X0 + 0x40, ROOM_X0 + ROOM_W - 0x40, grid):
        for y in range(ROOM_Y0 + 0x50, ROOM_Y0 + ROOM_H - 0x50, grid):
            a = make(lib, rom, syms)
            a.invulnerable = True
            intro(a, then=(x, y))
            for _ in range(heads_alive): a.step()
            for h in a.heads(): a.kill_head(h)
            for _ in range(frames):
                a.step()
                if a.get(SPR['STATE'] + BODY) != 9: break
            allep += episodes(a.events)
            a.close()
    return allep


def measure_spread_timing(lib, rom, syms):
    """Warning-to-spawn and the spore reach for a charge that ends open with SprMiscF set."""
    a = make(lib, rom, syms)
    a.invulnerable = True
    intro(a, then=(0x1500, 0x0B60))
    for h in a.heads(): a.kill_head(h)
    run_until(a, lambda a: any(e['kind'] == 'spore_spawn' and e['body_action'] == 'open' for e in a.events), limit=2500)
    warn = [e['f'] for e in a.events if e['kind'] == 'warn'][-1]
    spawn = [e['f'] for e in a.events if e['kind'] == 'spore_spawn' and e['body_action'] == 'open']
    return dict(warn_frame=warn, spawn_frame=spawn[0], warn_to_spawn=spawn[0] - warn, flank_spawns=len(spawn))



def _to_open_with_spread(a):
    """Charge at a stationary Link until the first Open that carries a pending spread."""
    for _ in range(3000):
        a.step()
        if a.body_action() == 7 and a.get(SPR['MF'] + BODY) and a.get(SPR['TD'] + BODY) >= 0x66:
            return True
    return False


def flank_exposure(lib, rom, syms, reactions=tuple(range(0, 41, 2))):
    """A Link striking the core from the side stands on a flank spawn point. How many frames
    after the warning can he still start walking away (1 px/frame) and not be hit?
    Also checks the strike lane on the rush line, which the design promises stays clear."""
    def fresh():
        a = make(lib, rom, syms)
        intro(a, then=(0x1500, 0x0B60))
        for h in a.heads(): a.kill_head(h)
        assert _to_open_with_spread(a), 'no spread opening reached'
        return a

    def trial(pt, R, d):
        a = fresh()
        a.set_link(pt[0] - 8, pt[1] - 8)
        a.put(0x031F, 0)   # he dodged the charge: no mercy left from it
        hit = False
        for _ in range(140):
            if a.frame - open_f >= rel['warn_after_open'] + R:
                follow(a, a.link()[0] + 99 * d[0], a.link()[1] + 99 * d[1])
            a.step()
            if any(e['kind'] == 'damage' and e.get('origin') == 'flank' for e in a.events):
                hit = True; break
        a.close()
        return not hit

    probe = fresh()
    open_f = probe.frame
    body = probe.sprite_xy(BODY)
    while not any(e['kind'] == 'spore_spawn' and e['body_action'] == 'open' for e in probe.events):
        probe.step()
    sp = [e for e in probe.events if e['kind'] == 'spore_spawn' and e['body_action'] == 'open']
    warn = [e['f'] for e in probe.events if e['kind'] == 'warn'][-1]
    pts = [e['xy'] for e in sp]
    rel = dict(warn_after_open=warn - open_f, spawn_after_open=sp[0]['f'] - open_f)
    probe.close()
    out = []
    for side, pt in enumerate(pts):
        best = None
        for R in reactions:
            if any(trial(pt, R, d) for d in ((0, 1), (0, -1), (1, 0), (-1, 0))): best = R
            else: break
        out.append(dict(side=side, spawn_xy=pt, max_reaction_delay_frames=best))
    xaxis = pts[0][0] != pts[1][0]
    lane = []
    for sgn in (1, -1):
        pt = (body[0], body[1] + 30 * sgn) if xaxis else (body[0] + 30 * sgn, body[1])
        lane.append(dict(xy=pt, unhurt_when_never_moving=trial(pt, 999, (0, 0))))
    return dict(rel, sides=out, strike_lane=lane)


def run_all(lib, rom, syms, grid, quick=False):
    rep = dict(label='CPU harness, not earned play',
               assumptions=['Link walks 1 px/frame; sword 1 = 1 HP per swing, 16-frame cadence, 36 px reach',
                            'jaw kills are not played (jaws set dead); head spore flight is real code',
                            'Sprite_CheckDamageFromPlayer is stubbed; damage to Link uses the real overlap and bump table'])
    rep['rom_sha256'] = hashlib.sha256(rom).hexdigest()
    rep['clear_first_bloom'] = measure_clear_bloom(lib, rom, syms)
    rep['wind'] = wind_open_latency(lib, rom, syms)
    rep['spread'] = measure_spread_timing(lib, rom, syms)
    rep['flank_exposure'] = flank_exposure(lib, rom, syms)
    if not quick:
        rep['sweep_summary'] = summarize(sweep(lib, rom, syms, grid))
        rep['play'] = {}
        for hearts in (3, 4):
            for wind in (False, True):
                for stay in (False, True):
                    r, _ = play_policy(lib, rom, syms, hearts, wind, stay=stay)
                    rep['play']['%dh_%s_%s' % (hearts, 'wind' if wind else 'strike', 'stay' if stay else 'retreat')] = r
    return rep


GATES = dict(min_warn_to_spawn=20, min_head_spore_lead=30, min_rush_lead=36, min_flank_reaction=16)


def judge(rep):
    bad = []
    if rep['spread']['warn_to_spawn'] < GATES['min_warn_to_spawn']:
        bad.append('flank spores spawn %d frames after the warning (<%d)' % (rep['spread']['warn_to_spawn'], GATES['min_warn_to_spawn']))
    for sd in rep.get('flank_exposure', {}).get('sides', []):
        r = sd['max_reaction_delay_frames']
        if r is None or r < GATES['min_flank_reaction']:
            bad.append('a Link standing on flank point %d can only react within %s frames of the warning (<%d)' % (sd['side'], r, GATES['min_flank_reaction']))
    for ln in rep.get('flank_exposure', {}).get('strike_lane', []):
        if not ln['unhurt_when_never_moving']: bad.append('strike lane %s on the rush line is hit by a flank spore' % (ln['xy'],))
    for k, d in rep.get('sweep_summary', {}).items():
        if d['offscreen']: bad.append('%s hit Link offscreen %d times' % (k, d['offscreen']))
        lim = dict(head_spore=GATES['min_head_spore_lead'], rush_body=GATES['min_rush_lead']).get(k)
        if lim and d['min_lead'] is not None and d['min_lead'] < lim:
            bad.append('%s first hit %d frames after its tell (<%d)' % (k, d['min_lead'], lim))
    return bad


def patched(rom, syms):
    """Failing control: the bloom release constant becomes one frame after the
    warning constant. Bytes are patched in memory only."""
    off = lorom_off(0x3C0000 | syms['Oracle_GrottoManhandla_BloomSpread_check_release'] & 0xFFFF) \
        if 'Oracle_GrottoManhandla_BloomSpread_check_release' in syms else None
    b = bytearray(rom)
    assert b[off] == 0xC9 and b[off + 1] < warn_constant(rom, syms), 'release compare not where the symbol says'
    b[off + 1] = warn_constant(rom, syms) - 1
    return bytes(b)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom', type=Path, required=True)
    ap.add_argument('--symbols', type=Path, required=True)
    ap.add_argument('--lakesnes', type=Path)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--grid', type=int, default=64)
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--control-only', action='store_true')
    a = ap.parse_args()
    rom = a.rom.read_bytes()
    syms = labels(a.symbols)
    lib = load_lakesnes_lib(lakesnes=a.lakesnes, cpu_cls=Cpu)
    rep = run_all(lib, rom, syms, a.grid, quick=a.quick)
    rep['violations'] = judge(rep)
    ctl = run_all(lib, patched(rom, syms), syms, a.grid, quick=True)
    rep['failing_control'] = dict(patch='release $48 -> $5F in memory', spread=ctl['spread'], violations=judge(ctl))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(rep, indent=2, default=str) + '\n')
    print(json.dumps(rep, indent=2, default=str))
    ok = not rep['violations'] and bool(rep['failing_control']['violations'])
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
