from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import sound_effects as s
from echo_control import pack_settings


class EffectsTests(unittest.TestCase):
    def test_catalog_count_and_hashes(self):
        entries = s.catalog()
        self.assertGreaterEqual(len(entries), 500)
        self.assertEqual(len(entries), len(set(e["sha"] for e in entries)))
        self.assertTrue(
            all(e["url"].startswith("https://raw.githubusercontent.com/") for e in entries)
        )
        self.assertTrue(all(e["license"] in ("CC0-1.0", "Original project audio") for e in entries))
        self.assertTrue(all(Path(e["filename"]).suffix.lower() in s.MIME_SUFFIXES for e in entries))
        self.assertTrue(
            any("Car horn" in e["name"].title() or "car horn" in e["name"] for e in entries)
        )

    def test_bundled_originals(self):
        originals = [e for e in s.catalog() if e["license"] == "Original project audio"]
        self.assertEqual(len(originals), 3)
        for e in originals:
            self.assertTrue(s.valid_local(e, s.effect_path(e, s.BUNDLED)))

    def test_byte_verification(self):
        sample = b"OggS" + b"fixture"
        entry = {
            "category": "x",
            "name": "x",
            "filename": "x.ogg",
            "sha": s.blob_hash(sample),
            "size": len(sample),
        }
        s.validate_bytes(entry, sample)
        with self.assertRaises(ValueError):
            s.validate_bytes(entry, sample + b"x")
        with tempfile.TemporaryDirectory() as d:
            path = s.effect_path(entry, Path(d))
            path.parent.mkdir()
            path.write_bytes(sample)
            self.assertTrue(s.valid_local(entry, path))

    def test_rapid_cue_never_opens_another_stream_while_lock_is_held(self):
        player = s.EffectsPlayer()
        player.play_lock = Mock()
        player.play_lock.acquire.return_value = False
        player._play("test.ogg", {"index": 1}, player.cancel, 1)
        serial, kind, message = player.events.get_nowait()
        self.assertEqual((serial, kind), (1, "error"))
        self.assertIn("still stopping", message)
        self.assertEqual(player.events.get_nowait(), (1, "done", None))
        player.play_lock.release.assert_not_called()

    def test_echo_settings(self):
        word = pack_settings(True, 30, 280, 35)
        self.assertEqual(word & 1, 1)
        self.assertEqual((word >> 1) & 127, 30)
        self.assertEqual((word >> 8) & 1023, 280)
        self.assertEqual((word >> 18) & 127, 35)
        self.assertEqual((pack_settings(False, 999, 9999, 999) >> 18) & 127, 80)

    def test_output_isolation(self):
        p = Mock()
        loop = {
            "name": "Winamp output [Loopback]",
            "index": 2,
            "isLoopbackDevice": True,
            "hostApi": 3,
        }
        jaws = {"name": "JAWS headset", "index": 0, "maxOutputChannels": 2, "hostApi": 3}
        music = {"name": "Winamp output", "index": 1, "maxOutputChannels": 2, "hostApi": 3}
        p.get_device_info_by_index.side_effect = [loop, jaws, music]
        p.get_device_count.return_value = 3
        p.get_host_api_info_by_type.return_value = {"index": 3}
        p.get_wasapi_loopback_analogue_by_index.side_effect = [{"index": 8}, {"index": 2}]
        self.assertEqual(s.match_output(p, Mock(), loop), music)
        p.get_device_info_by_index.side_effect = [loop, jaws, music, loop]
        p.get_wasapi_loopback_analogue_by_index.side_effect = [{"index": 8}, {"index": 9}]
        with self.assertRaises(RuntimeError):
            s.match_output(p, Mock(), loop)


if __name__ == "__main__":
    unittest.main()
