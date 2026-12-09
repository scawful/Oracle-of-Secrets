#!/usr/bin/env python3
"""Run unittest files like `python3 -m unittest`, but fail when any test skips.

Release verification uses this so missing coverage (no ROM, no assembler, no
LakeSNES) is a failure instead of a quiet "OK (skipped=N)".

Usage:
  python3 Scripts/QA/strict_unittest.py [-v] Tests/test_a.py Tests/test_b.py ...
"""
from __future__ import annotations

import os
import sys
import unittest


def main(argv: list[str]) -> int:
    verbosity = 1
    files = []
    for arg in argv:
        if arg in ("-v", "--verbose"):
            verbosity = 2
        else:
            files.append(arg)
    if not files:
        print("strict_unittest: no test files given", file=sys.stderr)
        return 2

    # Import test files from the working directory, as `python3 -m unittest` does.
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    program = unittest.main(module=None, argv=["strict_unittest", *files],
                            exit=False, verbosity=verbosity)
    result = program.result
    if not result.wasSuccessful():
        return 1
    if result.skipped:
        print(f"strict_unittest: FAIL {len(result.skipped)} skipped test(s) count as missing coverage:",
              file=sys.stderr)
        for test, reason in result.skipped:
            print(f"  SKIP {test.id()}: {reason}", file=sys.stderr)
        return 1
    if result.testsRun == 0:
        print("strict_unittest: FAIL no tests ran", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
