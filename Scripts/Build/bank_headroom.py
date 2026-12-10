#!/usr/bin/env python3
"""Check free space in the sprite code banks after assembly.

Sprites/all_sprites.asm prints "BankNN Free Space: N bytes" for banks $30-$32.
This reads those lines from the assembler log, prints one summary line, and
exits 1 when any bank is below the fail floor or a bank line is missing.
A bank below the warn floor still passes, with WARN in the summary.

Banks $2B (Items), $2C (end of Sprites/all_sprites.asm), $2D (Menu page 3),
$34 (Overworld, before the Wayward slice) and $6B (quest bank, before Weather)
print the same line before their limit asserts, and so does the bank $79
sprite overflow ($798000-$79F05F, Sprites/all_sprites.asm). They are reported,
never failed: they are packed up to fixed owners, and the assert already stops
an overflow. A report bank that a flag set leaves out is skipped. Text after
"bytes", such as "(before Weather $6BB600)", is allowed.

Named D8 boss slices are reported separately from bank-level lines. Several
slices can share a bank, including the storm tail above the $79 sprite pool.
They retain their assembler limit assertions and do not affect the exit code.

Editor-owned banks ($20, $25-$28, $3E/$3F: maps, Tile32, collision, rooms)
are not read here. Their headroom belongs to yaze data and is not code space.
"""
import argparse
import re
import sys

BANKS = ("30", "31", "32")
REPORT_BANKS = ("2B", "2C", "2D", "34", "6B", "79")
WARN_BELOW = 512
FAIL_BELOW = 64
LINE = re.compile(r"^Bank([0-9A-Fa-f]{2}) Free Space: (-?\d+) bytes\b.*$")
BOSS_SLICE = re.compile(
    r"^Bank([0-9A-F]{2}) (D8 [\w+ ]+|BossFx\+D8Fx) End:\s*"
    r"[0-9A-Fa-f]{6} \((-?\d+) B free\b[^)]*\)$"
)
EDITOR_NOTE = "editor-owned banks not checked (yaze data, not code)"


def parse(text):
    """Return bytes by bank or named slice, using the last print for each."""
    free = {}
    for line in text.splitlines():
        m = LINE.match(line.strip())
        if m:
            free[m.group(1).upper()] = int(m.group(2))
            continue
        m = BOSS_SLICE.fullmatch(line.strip())
        if m:
            free[f"{m[1]} {m[2]}"] = int(m[3])
    return free


def evaluate(free, warn_below=WARN_BELOW, fail_below=FAIL_BELOW):
    """Return (exit_code, summary)."""
    parts, failed, warned = [], False, False
    for bank in BANKS:
        if bank not in free:
            parts.append(f"${bank} MISSING")
            failed = True
            continue
        n = free[bank]
        tag = ""
        if n < fail_below:
            tag, failed = " FAIL", True
        elif n < warn_below:
            tag, warned = " WARN", True
        parts.append(f"${bank} {n} B{tag}")
    for bank in REPORT_BANKS:
        if bank in free:
            n = free[bank]
            parts.append(f"${bank} {n} B" + (" LOW" if n < warn_below else ""))
            if bank == "79":
                parts[-1] += " (sprite overflow)"
    for name, n in free.items():
        if " " in name:
            parts.append(f"${name} {n} B")
    verdict = "FAIL" if failed else ("WARN" if warned else "OK")
    summary = (f"bank headroom {verdict}: " + ", ".join(parts)
               + f" (warn <{warn_below} B, fail <{fail_below} B; {EDITOR_NOTE})")
    return (1 if failed else 0), summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", required=True, help="assembler stdout/stderr log")
    ap.add_argument("--warn-below", type=int, default=WARN_BELOW)
    ap.add_argument("--fail-below", type=int, default=FAIL_BELOW)
    a = ap.parse_args(argv)
    try:
        text = open(a.log, encoding="utf-8", errors="replace").read()
    except OSError as exc:
        print(f"bank headroom FAIL: cannot read {a.log}: {exc}")
        return 1
    code, summary = evaluate(parse(text), a.warn_below, a.fail_below)
    print(summary)
    return code


if __name__ == "__main__":
    sys.exit(main())
