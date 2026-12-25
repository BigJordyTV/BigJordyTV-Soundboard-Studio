from pathlib import Path
import tempfile
import unittest
import wave
from unittest.mock import patch
import studio_core as c


class CoreTests(unittest.TestCase):
    def test_device_requires_unique_saved_selection(self):
        devices = [{"name": "JAWS headset"}, {"name": "Winamp speakers"}]
        self.assertEqual(c.matching_device_index(devices, "Winamp speakers"), 1)
        self.assertEqual(c.matching_device_index(devices, None), -1)
        self.assertEqual(c.matching_device_index(devices, "Disconnected output"), -1)
        self.assertEqual(c.matching_device_index(devices + [devices[1]], "Winamp speakers"), -1)

    def test_recorder_busy_until_completion_is_consumed(self):
        recorder = c.Recorder()
        self.assertFalse(recorder.busy)
        recorder.events.put(("finished", "test.wav"))
        self.assertTrue(recorder.busy)
        with self.assertRaises(RuntimeError):
            recorder.start({"index": 1})
        recorder.events.get_nowait()
        self.assertFalse(recorder.busy)

    def test_gain(self):
        self.assertEqual(c.gain(100, 100), 255)
        self.assertEqual(c.gain(80, 50), 102)
        self.assertEqual(c.gain(100, 100, True), 0)
        self.assertEqual(c.gain(-1, 100), 0)
        self.assertEqual(c.gain(300, 300), 255)

    def test_seek(self):
        self.assertEqual(c.seek_ms(50, 10000), 5000)
        self.assertEqual(c.seek_ms(100, 10000), 10000)
        self.assertEqual(c.seek_ms(-2, 10000), 0)
        with self.assertRaises(ValueError):
            c.seek_ms(30, -1)

    def test_time(self):
        self.assertEqual(c.clock(3670000), "1:01:10")
        self.assertEqual(c.clock(5000), "0:05")
        self.assertEqual(c.clock(-1), "0:00")

    def test_queue_order(self):
        self.assertEqual(c.move_item(["a", "b", "c"], 1, -1), (["b", "a", "c"], 0))
        self.assertEqual(c.move_item(["a"], 0, 1), (["a"], 0))

    def test_import_and_playlist(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = root / "Åudio.wav"
            a.touch()
            b = root / "ignore.txt"
            b.touch()
            tracks = c.add_paths([], [a, b, a, root / "missing.mp3"])
            self.assertEqual(tracks, [str(a.resolve()), str(a.resolve())])
            path = root / "queue.m3u8"
            c.save_queue(path, tracks)
            self.assertEqual(
                path.read_text(encoding="utf-8").splitlines(),
                ["#EXTM3U", str(a.resolve()), str(a.resolve())],
            )

    def test_settings(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "preferences.json"
            self.assertEqual(c.load_state(p), {})
            c.save_state({"tracks": ["é.wav"]}, p)
            self.assertEqual(c.load_state(p), {"tracks": ["é.wav"]})
            p.write_text("not JSON")
            self.assertEqual(c.load_state(p), {})

    def test_wav_export_and_preservation(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "master.wav"
            target = Path(td) / "copy.wav"
            with wave.open(str(p), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(8000)
                f.writeframes(b"\0\0" * 8000)
            before = p.read_bytes()
            c.export_recording(p, target)
            self.assertEqual(target.read_bytes(), before)
            self.assertEqual(p.read_bytes(), before)
            with self.assertRaises(ValueError):
                c.export_recording(p, p)

    def test_failed_export_keeps_target(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "master.wav"
            target = Path(td) / "output.mp3"
            with wave.open(str(p), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(8000)
                f.writeframes(b"\0\0" * 800)
            target.write_bytes(b"existing")
            with patch.object(c, "ffmpeg_executable", return_value=None):
                with self.assertRaises(RuntimeError):
                    c.export_recording(p, target)
            self.assertEqual(target.read_bytes(), b"existing")

    @unittest.skipUnless(c.ffmpeg_executable(), "FFmpeg not installed")
    def test_mp3_and_flac_export(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "master.wav"
            with wave.open(str(p), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(44100)
                f.writeframes(b"\0\0" * 44100)
            for ext in (".mp3", ".flac"):
                output = p.with_suffix(ext)
                c.export_recording(p, output)
                self.assertGreater(output.stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
