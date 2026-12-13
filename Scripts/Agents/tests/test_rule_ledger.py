#!/usr/bin/env python3
"""Unit tests for Scripts/Agents/rule_ledger.py and RULE_LEDGER.json."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

AGENTS_DIR = Path(__file__).resolve().parents[1]
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

import rule_ledger as rl  # noqa: E402


def _make_valid_fixture(root: Path) -> tuple[Path, Path, Path, dict]:
    """Create a synthetic repo, AFS, and home tree with a valid ledger dict."""
    repo = root / "repo"
    afs = root / "afs"
    home = root / "home"

    (repo / "Scripts" / "Build").mkdir(parents=True)
    (repo / "Scripts" / "QA").mkdir(parents=True)
    (afs / "memory").mkdir(parents=True)
    (afs / "scratchpad" / "dreams" / "2026-12-06").mkdir(parents=True)
    (afs / "scratchpad" / "dreams" / "2026-12-07").mkdir(parents=True)
    (home / "src" / "scripts").mkdir(parents=True)

    (repo / "AGENTS.md").write_text("# Agents\nRule line 2\nRule line 3\n", encoding="utf-8")
    (afs / "memory" / "agent_rules.md").write_text("# Rules\nLine 2\nLine 3\n", encoding="utf-8")
    (repo / "Scripts" / "Build" / "check_foo.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    (repo / "Scripts" / "QA" / "helper_bar.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    (home / "src" / "scripts" / "hook_baz.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    (afs / "memory" / "check_afs.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")

    data = {
        "schema": rl.SCHEMA_ID,
        "generated_at": "2026-12-07",
        "base_commit": "0000000000000000000000000000000000000000",
        "sources": [
            {"id": "repo_agents", "path": "AGENTS.md"},
            {"id": "afs_agent_rules", "path": "AFS:memory/agent_rules.md"},
        ],
        "known_findings": [
            {
                "id": "KF-001",
                "source": "AFS:memory/agent_rules.md:2",
                "date": "2026-12-07",
                "summary": "Synthetic finding.",
            }
        ],
        "rules": [
            {
                "id": "ROM-001",
                "source": {"file": "AGENTS.md", "heading": "# Agents", "line": 2},
                "text": "Enforced rule using list of repo, home, and AFS checks.",
                "quote": "Rule line 2",
                "enforced_by": [
                    "Scripts/Build/check_foo.py",
                    "~/src/scripts/hook_baz.py",
                    "AFS:memory/check_afs.py",
                ],
                "enforced_where": ["build", "codex"],
                "missing_where": ["claude"],
                "evidence_match": {
                    "any_regex": [r"\bbroke\s+rom\b"],
                },
            },
            {
                "id": "ART-001",
                "source": {
                    "file": "AFS:memory/agent_rules.md",
                    "heading": "# Rules",
                    "line": 2,
                    "also_in": [{"file": "AGENTS.md", "heading": "# Agents", "line": 3}],
                },
                "text": "Unenforced art rule with partial helper.",
                "quote": "Line 2",
                "enforced_by": "unenforced",
                "enforced_where": [],
                "partial_tools": ["Scripts/QA/helper_bar.py"],
                "evidence_match": {
                    "any_regex": [r"\bbad\s+tile\b", r"\bshifted\s+column\b"],
                    "exclude_regex": [r"\bnot\s+a\s+bad\s+tile\b"],
                },
            },
            {
                "id": "QA-001",
                "source": {"file": "AGENTS.md", "heading": "# Agents", "line": 3},
                "text": "Unenforced QA rule with pair and tag matching.",
                "quote": "Rule line 3",
                "enforced_by": "unenforced",
                "enforced_where": [],
                "evidence_match": {
                    "pair_regex": [{"text": r"\bcorrupt\b", "prev": r"\bsavestate\b"}],
                    "require_negative_tag": True,
                },
            },
            {
                "id": "BUILD-001",
                "source": {"file": "AGENTS.md", "heading": "# Agents", "line": 2},
                "text": "Enforced rule using single string enforced_by.",
                "quote": "Rule line 2",
                "enforced_by": "Scripts/Build/check_foo.py",
                "enforced_where": ["build"],
            },
        ],
    }
    return repo, afs, home, data


class RuleLedgerCheckTests(unittest.TestCase):
    def test_valid_ledger_passes_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=True)
            self.assertTrue(res.ok, msg=f"errors={res.errors} warnings={res.warnings}")
            self.assertEqual(res.total_rules, 4)
            self.assertEqual(res.enforced_rules, 2)
            self.assertEqual(res.unenforced_rules, 2)
            self.assertEqual(res.checked_enforced_paths, 4)
            self.assertEqual(res.checked_partial_paths, 1)
            self.assertEqual(res.checked_quotes, 4)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.warnings, [])

    def test_missing_repo_enforced_by_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            data["rules"][0]["enforced_by"][0] = "Scripts/Build/does_not_exist.py"
            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(res.ok)
            self.assertTrue(any("does_not_exist.py" in e for e in res.errors), res.errors)

    def test_missing_string_enforced_by_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            data["rules"][3]["enforced_by"] = "Scripts/Build/missing_single.py"
            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(res.ok)
            self.assertTrue(any("missing_single.py" in e for e in res.errors), res.errors)

    def test_missing_home_and_afs_enforced_by_fail_unless_repo_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            (home / "src" / "scripts" / "hook_baz.py").unlink()
            (afs / "memory" / "check_afs.py").unlink()

            full_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=False)
            self.assertFalse(full_res.ok)
            self.assertTrue(any("hook_baz.py" in e for e in full_res.errors), full_res.errors)
            self.assertTrue(any("check_afs.py" in e for e in full_res.errors), full_res.errors)

            repo_only_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=True)
            self.assertTrue(repo_only_res.ok, repo_only_res.errors)
            self.assertGreaterEqual(len(repo_only_res.skipped_external), 2)

            # Repo-relative missing path MUST still fail under --repo-only.
            (repo / "Scripts" / "Build" / "check_foo.py").unlink()
            still_fails = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=True)
            self.assertFalse(still_fails.ok)
            self.assertTrue(any("check_foo.py" in e for e in still_fails.errors), still_fails.errors)

    def test_missing_partial_tools_warns_and_fails_under_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            (repo / "Scripts" / "QA" / "helper_bar.py").unlink()

            non_strict = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=False)
            self.assertTrue(non_strict.ok)
            self.assertEqual(len(non_strict.warnings), 1)
            self.assertIn("helper_bar.py", non_strict.warnings[0])

            strict_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=True)
            self.assertFalse(strict_res.ok)
            self.assertEqual(len(strict_res.warnings), 1)

    def test_schema_and_contract_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            data["schema"] = "wrong.schema.v0"
            data["rules"].append(dict(data["rules"][0]))  # duplicate ROM-001
            data["rules"][1]["enforced_where"] = ["build"]  # unenforced must have empty enforced_where
            data["rules"][3]["enforced_where"] = []  # enforced must have non-empty enforced_where
            data["rules"][0]["enforced_where"] = ["build", "bogus"]  # invalid surface
            data["rules"][0]["missing_where"] = ["build"]  # overlaps enforced_where
            data["rules"][0]["source"]["line"] = 999  # out of range
            data["rules"][1]["evidence_match"] = {"any_regex": ["[unterminated"]}

            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(res.ok)
            joined_err = "\n".join(res.errors)
            joined_warn = "\n".join(res.warnings)
            self.assertIn("schema must be", joined_err)
            self.assertIn("duplicate rule id", joined_err)
            self.assertIn("unenforced rule must have empty enforced_where", joined_err)
            self.assertIn("enforced rule must list at least one enforced_where", joined_err)
            self.assertIn("invalid enforced_where", joined_err)
            self.assertIn("enforced_where and missing_where overlap", joined_err)
            self.assertIn("invalid regex", joined_err)
            self.assertIn("line 999 exceeds", joined_warn)

    def test_enforced_by_path_with_cli_args_and_invalid_surface_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            # Control: bare existing script path and valid surface pass strict check.
            control = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=True)
            self.assertTrue(control.ok, msg=f"errors={control.errors} warnings={control.warnings}")

            # Failing example (QA-016 regression): existing path with CLI args + invalid surface.
            data["rules"][3]["enforced_by"] = "Scripts/Build/check_foo.py register-lane"
            data["rules"][3]["enforced_where"] = ["claude", "codex", "cursor"]
            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(res.ok)
            joined_err = "\n".join(res.errors)
            self.assertIn("missing enforced_by path: Scripts/Build/check_foo.py register-lane", joined_err)
            self.assertIn("invalid enforced_where values ['cursor']", joined_err)


class QuoteVerificationTests(unittest.TestCase):
    def test_quote_match_strips_markdown_and_collapses_whitespace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            (repo / "AGENTS.md").write_text(
                "# Agents\n"
                "1. **Always** run `check_foo.py`   on\n"
                "   _every_ `build_rom.sh` run.\n",
                encoding="utf-8",
            )
            data["rules"][0]["quote"] = "Always run check_foo.py on every build_rom.sh run."
            data["rules"][2]["quote"] = "Always run check_foo.py"
            data["rules"][3]["quote"] = "on every build_rom.sh run."

            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=True)
            self.assertTrue(res.ok, msg=f"errors={res.errors} warnings={res.warnings}")
            self.assertEqual(res.checked_quotes, 4)

    def test_quote_mismatch_is_error_and_cli_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            data["rules"][0]["quote"] = "This quote does not exist anywhere in AGENTS.md"

            res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(res.ok)
            self.assertTrue(
                any("ROM-001: quote not found in AGENTS.md" in e for e in res.errors),
                res.errors,
            )

            ledger_path = Path(tmp) / "RULE_LEDGER.json"
            ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = rl.main([
                    "check",
                    "--ledger", str(ledger_path),
                    "--repo-root", str(repo),
                    "--afs-root", str(afs),
                    "--home-dir", str(home),
                ])
            self.assertEqual(rc, 1)
            self.assertIn("ROM-001: quote not found in AGENTS.md", out.getvalue())

    def test_quote_elision_ordered_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            (repo / "AGENTS.md").write_text(
                "# Agents\n"
                "- **First rule:** keep `alpha_part` clean.\n"
                "  - Intermediate filler text.\n"
                "  - And always verify `beta_part` last.\n",
                encoding="utf-8",
            )
            # Valid '...' elision spanning a bullet and filler text
            data["rules"][0]["quote"] = "First rule: keep alpha_part clean. ... And always verify beta_part last."
            # Valid Unicode ellipsis '…' elision
            data["rules"][2]["quote"] = "First rule: … verify beta_part last."
            data["rules"][3]["quote"] = "keep alpha_part clean."

            ok_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, strict=True)
            self.assertTrue(ok_res.ok, msg=f"errors={ok_res.errors} warnings={ok_res.warnings}")

            # Out-of-order elision segments MUST fail
            data["rules"][0]["quote"] = "verify beta_part last. ... keep alpha_part clean."
            # Missing second segment MUST fail
            data["rules"][2]["quote"] = "First rule: ... nonexistent tail"
            # Elision-only quote MUST fail
            data["rules"][3]["quote"] = "..."

            bad_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home)
            self.assertFalse(bad_res.ok)
            joined = "\n".join(bad_res.errors)
            self.assertIn("ROM-001: quote not found in AGENTS.md", joined)
            self.assertIn("QA-001: quote not found in AGENTS.md", joined)
            self.assertIn("BUILD-001: quote not found in AGENTS.md", joined)

    def test_quote_check_repo_only_skips_afs_but_still_checks_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            # Break the AFS-sourced quote (ART-001 cites AFS:memory/agent_rules.md)
            data["rules"][1]["quote"] = "Not present in AFS memory/agent_rules.md"

            # Full check MUST fail on the AFS quote mismatch
            full_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=False)
            self.assertFalse(full_res.ok)
            self.assertTrue(
                any("ART-001: quote not found in AFS:memory/agent_rules.md" in e for e in full_res.errors),
                full_res.errors,
            )

            # --repo-only MUST skip AFS-sourced quote check and pass
            repo_only_res = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=True)
            self.assertTrue(repo_only_res.ok, msg=f"errors={repo_only_res.errors}")
            self.assertEqual(repo_only_res.checked_quotes, 3)
            self.assertTrue(
                any("ART-001 (quote): AFS:memory/agent_rules.md" in s for s in repo_only_res.skipped_external),
                repo_only_res.skipped_external,
            )

            # Repo-sourced quote mismatch MUST still fail under --repo-only
            data["rules"][0]["quote"] = "Not present in repo AGENTS.md"
            still_fails = rl.check_ledger(data, repo_root=repo, afs_root=afs, home_dir=home, repo_only=True)
            self.assertFalse(still_fails.ok)
            self.assertTrue(
                any("ROM-001: quote not found in AGENTS.md" in e for e in still_fails.errors),
                still_fails.errors,
            )


class DreamEvidenceScanTests(unittest.TestCase):
    def test_ranking_filtering_and_separation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, _home, data = _make_valid_fixture(Path(tmp))
            dreams = afs / "scratchpad" / "dreams"

            d1_rows = [
                # ART-001 hit 1 (session s1)
                {"ts": "2026-12-06T01:00:00Z", "session": "s1", "tags": [], "text": "that is a bad tile right there"},
                # Excluded by exclude_regex -> must NOT count
                {"ts": "2026-12-06T01:05:00Z", "session": "s1", "tags": [], "text": "actually not a bad tile"},
                # Image placeholder -> must NOT count
                {"ts": "2026-12-06T01:06:00Z", "session": "s1", "tags": [], "text": "[Image: bad tile screenshot]"},
                # Oversized prompt -> must NOT count
                {"ts": "2026-12-06T01:07:00Z", "session": "s1", "tags": [], "text": ("bad tile " * 200)},
                # QA-001 pair match WITHOUT negative tag -> must NOT count (require_negative_tag=True)
                {"ts": "2026-12-06T01:10:00Z", "session": "s2", "tags": [], "prev_assistant_tail": "loaded savestate slot 1", "text": "check if it looks corrupt"},
                # QA-001 pair match WITH negative tag -> counts (session s2)
                {"ts": "2026-12-06T01:11:00Z", "session": "s2", "tags": ["correction"], "prev_assistant_tail": "loaded savestate slot 1", "text": "the walls look corrupt stop using it"},
            ]
            d2_rows = [
                # ART-001 hit 2 (session s3)
                {"ts": "2026-12-07T02:00:00Z", "session": "s3", "tags": ["reject"], "text": "still shifted column on the wall"},
                # Enforced rule ROM-001 hit -> goes to enforced_with_hits, NOT unenforced_ranked
                {"ts": "2026-12-07T02:05:00Z", "session": "s4", "tags": ["stop"], "text": "you broke rom again"},
            ]
            (dreams / "2026-12-06" / "evidence.jsonl").write_text(
                "\n".join(json.dumps(r) for r in d1_rows) + "\n", encoding="utf-8"
            )
            (dreams / "2026-12-07" / "evidence.jsonl").write_text(
                "\n".join(json.dumps(r) for r in d2_rows) + "\n", encoding="utf-8"
            )

            report = rl.scan_dream_evidence(data, dreams_dir=dreams, max_samples=5)
            self.assertEqual(report["evidence_files_scanned"], 2)
            self.assertEqual(report["total_evidence_rows"], 8)
            self.assertEqual(report["evaluated_evidence_rows"], 6)

            ranked = report["unenforced_ranked"]
            self.assertEqual([r["id"] for r in ranked], ["ART-001", "QA-001"])
            self.assertEqual(ranked[0]["hit_count"], 2)
            self.assertEqual(ranked[0]["distinct_sessions"], 2)
            self.assertEqual(ranked[0]["first_date"], "2026-12-06")
            self.assertEqual(ranked[0]["last_date"], "2026-12-07")
            self.assertEqual(ranked[1]["hit_count"], 1)
            self.assertEqual(ranked[1]["distinct_sessions"], 1)

            enforced_hits = report["enforced_with_hits"]
            self.assertEqual([r["id"] for r in enforced_hits], ["ROM-001"])
            self.assertEqual(enforced_hits[0]["hit_count"], 1)

            md = rl.format_report_markdown(report, include_zero=True)
            self.assertIn("| 1 | `ART-001` | 2 | 2 |", md)
            self.assertIn("| 2 | `QA-001` | 1 | 1 |", md)
            self.assertIn("`ROM-001`", md)
            self.assertIn("KF-001", md)

    def test_missing_dreams_dir_returns_zero_hits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _repo, afs, _home, data = _make_valid_fixture(Path(tmp))
            report = rl.scan_dream_evidence(data, dreams_dir=afs / "nonexistent_dreams")
            self.assertEqual(report["evidence_files_scanned"], 0)
            self.assertEqual(report["total_evidence_rows"], 0)
            self.assertTrue(all(r["hit_count"] == 0 for r in report["unenforced_ranked"]))


class RuleLedgerCliTests(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rl.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_cli_check_passes_and_fails_with_flags_after_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            ledger_path = Path(tmp) / "RULE_LEDGER.json"
            ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

            # Flags AFTER subcommand (matches docstring UX)
            rc, out, err = self._run_cli([
                "check",
                "--ledger", str(ledger_path),
                "--repo-root", str(repo),
                "--afs-root", str(afs),
                "--home-dir", str(home),
                "--strict",
            ])
            self.assertEqual(rc, 0, msg=out + err)
            self.assertIn("[PASS]", out)

            # Remove enforced_by file -> must exit 1 and emit ok: false JSON
            (repo / "Scripts" / "Build" / "check_foo.py").unlink()
            rc, out, _err = self._run_cli([
                "--ledger", str(ledger_path),
                "--repo-root", str(repo),
                "--afs-root", str(afs),
                "--home-dir", str(home),
                "check", "--json",
            ])
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertFalse(payload["ok"])
            self.assertTrue(any("check_foo.py" in e for e in payload["errors"]))

    def test_cli_list_lookup_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, afs, home, data = _make_valid_fixture(Path(tmp))
            ledger_path = Path(tmp) / "RULE_LEDGER.json"
            ledger_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

            rc, out, _ = self._run_cli(["list", "--ledger", str(ledger_path), "--status", "unenforced", "--json"])
            self.assertEqual(rc, 0)
            listed = json.loads(out)
            self.assertEqual([r["id"] for r in listed], ["ART-001", "QA-001"])

            rc, out, _ = self._run_cli(["lookup", "rom-001", "--ledger", str(ledger_path), "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["id"], "ROM-001")

            rc, _out, err = self._run_cli(["lookup", "NOPE-999", "--ledger", str(ledger_path)])
            self.assertEqual(rc, 1)
            self.assertIn("not found", err)

            rc, out, _ = self._run_cli([
                "report", "--ledger", str(ledger_path), "--afs-root", str(afs), "--json"
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["summary"]["total_rules"], 4)


class LiveLedgerIntegrityTests(unittest.TestCase):
    @staticmethod
    def _find_repo_root() -> Path | None:
        candidates = [
            Path(__file__).resolve().parents[3],
            Path(os.environ["OOS_REPO_ROOT"]) if os.environ.get("OOS_REPO_ROOT") else None,
            Path.cwd(),
        ]
        for cand in candidates:
            if cand is not None and (cand / "AGENTS.md").is_file() and (cand / "Scripts").is_dir():
                return cand
        return None

    def test_checked_in_rule_ledger_repo_paths_exist(self) -> None:
        ledger_path = AGENTS_DIR / "RULE_LEDGER.json"
        self.assertTrue(ledger_path.is_file(), f"missing {ledger_path}")
        repo_root = self._find_repo_root()
        if repo_root is None:
            self.skipTest("Could not locate Oracle repo root containing AGENTS.md")
        data = rl.load_ledger(ledger_path)
        res = rl.check_ledger(data, repo_root=repo_root, repo_only=True, strict=True)
        self.assertTrue(res.ok, msg=f"errors={res.errors} warnings={res.warnings}")
        self.assertGreaterEqual(res.total_rules, 50)


if __name__ == "__main__":
    unittest.main()
