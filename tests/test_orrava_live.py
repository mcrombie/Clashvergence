"""The publisher clock, recovery and archive use a disposable seven-region world."""

import json
import lzma
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from src.geography.maps import MAPS
from src.live import orrava


class LivePublisherTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        env = patch.dict(os.environ, OPENAI_API_KEY="", CLASHVERGENCE_ENABLE_AI_INTERPRETATION="0")
        env.start()
        self.addCleanup(env.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "editions"
        self.cache = Path(temp.name) / "cache.xz"
        self.map = Path(temp.name) / "clock.cmap.json"
        self.map.write_text(json.dumps(dict(MAPS["seven_region_ring"], num_factions=3)))
        self.addCleanup(MAPS.pop, "worldwright_clock", None)
        self.start = orrava.slot_at(1_800_000_000)
        with patch.object(orrava.secrets, "token_hex", return_value="founding"):
            self.first = self.tick(45, found=True)

    def tick(self, elapsed, found=False):
        with patch.object(orrava.time, "time", return_value=self.start + elapsed):
            return orrava.publish(self.folder, self.cache, found=found, map_path=self.map)

    def test_one_turn_per_slot_no_previews_or_catch_up_batches(self):
        self.assertEqual(self.first["year"], 0)
        self.assertEqual(self.first["next"], self.start + 3600)
        with patch.object(orrava.secrets, "token_hex", side_effect=["one", "two"]) as draws:
            self.assertIsNone(self.tick(3599))
            draws.assert_not_called()
            first = self.tick(3600)
            self.assertEqual(first["year"], 1)
            self.assertIsNone(self.tick(3600))
            self.assertIsNone(self.tick(7199))
            self.assertEqual(draws.call_count, 1)
            late = self.tick(4 * 3600 + 360)
            self.assertEqual(late["year"], 2)
            self.assertEqual(late["next"], self.start + 5 * 3600)
            self.assertEqual(draws.call_count, 2)
        self.assertEqual(orrava.read(self.folder / "years/0.json"), self.first)
        self.assertEqual(orrava.read(self.folder / "years/1.json"), first)
        self.assertFalse((self.folder / "years/3.json").exists())
        self.assertEqual(orrava.read(self.folder / "latest.json"), late)
        self.assertFalse({"draw", "seed", "rng_state", "completed"} & late.keys())
        self.assertNotIn("rng_state", json.loads(lzma.decompress(self.cache.read_bytes())))

    def test_cache_eviction_replays_only_published_years_and_rotates_checkpoint(self):
        with patch.object(orrava, "ANCHOR_INTERVAL", 3):
            for i in range(1, 5):
                self.cache.write_bytes(b"invalid cache")
                with patch.object(orrava.secrets, "token_hex", return_value=f"draw{i}"):
                    self.assertEqual(self.tick(3600 * i)["year"], i)
                ledger = orrava.read(self.folder / "recovery.json")
                self.assertEqual(len(ledger["completed"]), i % 3)
                if i == 3:
                    self.assertEqual(ledger["state"], ledger["anchor"])

    def test_public_verification_is_read_only_even_when_overdue(self):
        self.tick(3600)
        self.cache.unlink()
        with patch.object(orrava.secrets, "token_hex") as draw:
            self.assertEqual(orrava.verify(self.folder, self.map), 1)
            draw.assert_not_called()
        self.assertFalse(self.cache.exists())
        self.assertFalse((self.folder / "years/2.json").exists())
        (self.folder / "years/1.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Archive"):
            self.tick(7200)

    def test_refuse_to_reset_or_publish_over_corrupt_state(self):
        with self.assertRaises(ValueError):
            self.tick(0, found=True)
        self.cache.unlink()
        ledger = self.folder / "recovery.json"
        ledger.write_bytes(orrava.encode(dict(orrava.read(ledger), state="wrong")))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.tick(3600)
        self.assertEqual(orrava.read(self.folder / "latest.json"), self.first)

    def test_refuse_edited_map_or_existing_archive(self):
        archive = self.folder / "years/1.json"
        archive.write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError, "overwrite"):
            self.tick(3600)
        self.assertEqual(archive.read_bytes(), b"preserve")
        self.map.write_bytes(self.map.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "another world"):
            self.tick(3600)
