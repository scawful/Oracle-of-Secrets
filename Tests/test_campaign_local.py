"""Verify ownership boundaries for the temporary LM Studio model."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA import campaign_local as local
from Scripts.QA.campaign_model import CampaignModelError


class CampaignLocalModelTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.snapshot = self.root / "snapshot"
        self.snapshot.mkdir()
        (self.snapshot / "model.safetensors").write_bytes(b"cached fake model")
        self.models = self.root / "mlx"
        self.models.mkdir()
        self.paths = []
        self.loaded = False
        self.calls = []

    def inventory(self, action):
        self.paths = list(self.models.iterdir())
        if action == "ls":
            return [{"modelKey": folder.name, "vision": True} for folder in self.paths]
        return [{"identifier": folder.name} for folder in self.paths if self.loaded]

    def lms(self, *args):
        self.calls.append(args)
        if args[0] == "load":
            self.loaded = True
        elif args[0] == "unload":
            self.loaded = False
        return "mlx-llm-mac  ✓  MLX"

    def test_explicit_loopback_pair_never_manages_the_existing_server(self):
        with patch.object(local, "_lms") as lms:
            with local.managed_model(endpoint="http://127.0.0.1:3333/v1",
                                     model="my-existing-model") as pair:
                self.assertEqual(pair, ("http://127.0.0.1:3333/v1", "my-existing-model"))
            with self.assertRaises(CampaignModelError), local.managed_model(
                    endpoint="http://example.com", model="remote"):
                self.fail("accepted a remote endpoint")
        lms.assert_not_called()

    def test_waits_for_delayed_model_index(self):
        visible = iter((False, False, True))
        with patch.object(local.time, "sleep") as sleep:
            self.assertTrue(local._wait_for(lambda: next(visible)))
        self.assertEqual(sleep.call_count, 2)

    def test_owned_links_and_instance_are_removed_on_keyboard_interrupt(self):
        with (patch.object(local, "_snapshot", return_value=(self.snapshot, "4b")),
              patch.object(local, "_models_root", return_value=self.models),
              patch.object(local, "_inventory", side_effect=self.inventory),
              patch.object(local, "_lms", side_effect=self.lms)):
            with self.assertRaises(KeyboardInterrupt), local.managed_model() as (endpoint, model):
                self.assertEqual(endpoint, local.DEFAULT_ENDPOINT)
                self.assertTrue(model.startswith("oracle-campaign-4b-"))
                link = self.models / model / "model.safetensors"
                self.assertEqual(link.readlink(), self.snapshot / link.name)
                raise KeyboardInterrupt

        self.assertIn(("unload", model), self.calls)
        self.assertEqual(list(self.models.iterdir()), [])
        self.assertEqual((self.snapshot / "model.safetensors").read_bytes(), b"cached fake model")

    def test_registration_cleanup_refuses_unowned_extra_files(self):
        registration = self.models / "owned"
        registration.mkdir()
        owned = registration / "own"
        target = self.snapshot / "model.safetensors"
        owned.symlink_to(target)
        (registration / "unrelated").write_text("keep")
        with self.assertRaisesRegex(CampaignModelError, "registration changed"):
            local._remove_owned(registration, {owned: target})
        self.assertTrue(owned.is_symlink())
        self.assertTrue((registration / "unrelated").is_file())

    def test_registered_advisor_uses_unique_bounded_instance_and_cleans_up(self):
        catalog = '[{"modelKey":"oracle-tools-7b","deviceIdentifier":null}]'
        with patch.object(local, "_lms", side_effect=[catalog, "", ""]) as lms:
            with local.managed_advisor(local.DEFAULT_ENDPOINT, local.time.monotonic() + 8) as model:
                self.assertTrue(model.startswith("oracle-consult-7b-"))
        inventory, load, unload = lms.call_args_list
        self.assertEqual(inventory.args, ("ls", "--json"))
        self.assertEqual(load.args[:4], ("load", "oracle-tools-7b", "--identifier", model))
        self.assertLess(load.kwargs["timeout"], 7)
        self.assertEqual(unload.args, ("unload", model))

    def test_advisor_skips_load_for_insufficient_time_missing_model_or_remote_endpoint(self):
        with patch.object(local, "_lms", return_value="[]") as lms:
            for endpoint, budget, message in (
                (local.DEFAULT_ENDPOINT, 1, "insufficient time"),
                ("http://localhost:9999/v1", 8, "local LM Studio endpoint"),
                (local.DEFAULT_ENDPOINT, 8, "unavailable"),
            ):
                with self.subTest(message=message), self.assertRaisesRegex(CampaignModelError, message):
                    with local.managed_advisor(endpoint, local.time.monotonic() + budget):
                        self.fail("unexpected advisor")
        self.assertEqual(lms.call_count, 1)
