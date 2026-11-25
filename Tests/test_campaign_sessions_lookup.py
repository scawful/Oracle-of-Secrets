"""Read-only named bookmark discovery across native engines."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA import campaign_sessions as sessions


class CampaignBookmarkLookupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.registry = self.root / "native_sessions"
        self.registry.mkdir()
        env = patch.dict(os.environ, OOS_NATIVE_SESSIONS_DIR=str(self.registry))
        env.start()
        self.addCleanup(env.stop)

    def bookmark(self, directory, name, engine, provenance, at, rom, *, scene=None, archive=False):
        folder = self.root / directory
        folder.mkdir()
        state = folder / ("save.mss" if engine == "mesen2-oos" else "checkpoint.lssf")
        state.write_bytes(b"native state")
        picture = folder / "initial.png"
        if not archive:
            picture.write_bytes(b"frame")
        manifest = folder / "bookmark.json"
        manifest.write_text(json.dumps({
            "schema": "oracle.playtest-bookmark.v1", "name": name, "engine": engine,
            "provenance": provenance, "rom": rom, "state": {"path": str(state)},
            "screenshot": {"path": str(picture)}, "scene": scene,
        }))
        return {"name": name, "at": at, "provenance": provenance, "manifest": str(manifest)}

    def test_matches_place_and_name_in_newest_order_across_engines(self):
        rom1 = {"path": "/private/old.sfc", "sha1": "a" * 40}
        rom2 = {"source": "/private/new.sfc", "sha256": "b" * 64}
        mesen = self.bookmark("mesen", "Paused interior", "mesen2-oos", "warp",
                              "2020-01-01T00:00:00Z", rom1, scene={"indoors": 1, "room": 0x108})
        lake = self.bookmark("lake", "Ranch House arrival", "LakeSnes", "natural",
                             "2020-01-02T00:00:00Z", rom2)
        archive = self.bookmark("archive", "Ranch House", "LakeSnes", "natural",
                                "2020-01-03T00:00:00Z", rom2, archive=True)
        (self.registry / "records.json").write_text(json.dumps({"bookmarks": [
            mesen, lake, archive, mesen,
            {"manifest": str(self.root / "missing" / "bookmark.json")},
        ]}))
        (self.registry / "malformed.json").write_text("[")
        rows = sessions.find_bookmarks("raNCH House")
        self.assertEqual([row["engine"] for row in rows], ["LakeSnes", "mesen2-oos"])
        self.assertEqual([row["manifest"] for row in rows], [lake["manifest"], mesen["manifest"]])
        self.assertEqual(sessions.find_bookmarks("ranch", limit=1), rows[:1])
        self.assertEqual(sessions.find_bookmarks("ranch", provenance="warp", rom_hash="aaaaaaaa"), rows[1:])
        self.assertEqual(sessions.find_bookmarks("ranch", provenance="natural", rom_hash="BBBBBBBB"), rows[:1])
        self.assertEqual(sessions.find_bookmarks("ranch", rom_hash="cccccccc"), [])

    def test_find_mode_leaves_registry_untouched(self):
        entry = self.bookmark("entry", "Maku Tree", "LakeSnes", "natural", "2020-01-02T00:00:00Z",
                              {"source": "/private/new.sfc", "sha256": "b" * 64})
        registry = self.registry / "receipt.json"
        encoded = json.dumps({"bookmarks": [entry]})
        registry.write_text(encoded)
        output = StringIO()
        with patch.object(sessions, "start", side_effect=AssertionError("lookup must not start sessions")), \
                redirect_stdout(output):
            self.assertEqual(sessions.main(["--find", "maku", "--json"]), 0)
        self.assertEqual(json.loads(output.getvalue())[0]["manifest"], entry["manifest"])
        self.assertEqual(registry.read_text(), encoded)
        self.assertEqual(list(self.registry.iterdir()), [registry])

    def test_existing_index_mode_still_accepts_owner_out_and_bookmark(self):
        out = self.root / "new-index"
        with patch.object(sessions, "start", return_value="owned"), \
                patch.object(sessions.campaign_report, "load_run",
                             return_value={"status": "complete", "checkpoint": {"path": "state"}}), \
                patch.object(sessions, "publish") as publish, \
                patch.object(sessions.session_records, "set_state"), redirect_stdout(StringIO()):
            self.assertEqual(sessions.main(["--owner", "qa", "--out", str(out), "--bookmark",
                                            "Location", str(self.root / "run.json")]), 0)
        publish.assert_called_once()
        self.assertEqual(json.loads((out / "bookmarks.json").read_text())["session"], "owned")


if __name__ == "__main__":
    unittest.main()
