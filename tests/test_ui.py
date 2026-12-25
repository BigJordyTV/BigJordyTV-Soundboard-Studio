"""Native Windows control smoke tests; no real Winamp, JAWS, or recording device."""

import os
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

try:
    import wx
    import soundboard as ui
except ImportError:
    wx = None
    ui = None


@unittest.skipUnless(wx is not None, "wxPython not installed")
class ControlHelperTests(unittest.TestCase):
    def test_only_changed_label_and_state_are_written(self):
        button = Mock()
        button.GetLabel.return_value = "Pause recording"
        button.GetName.return_value = "Pause recording"
        button.IsEnabled.return_value = True
        ui.rename_button(button, "Pause recording")
        ui.set_enabled(button, True)
        button.SetLabel.assert_not_called()
        button.SetName.assert_not_called()
        button.Enable.assert_not_called()

        ui.rename_button(button, "Resume recording")
        ui.set_enabled(button, False)
        button.SetLabel.assert_called_once_with("Resume recording")
        button.SetName.assert_called_once_with("Resume recording")
        button.Enable.assert_called_once_with(False)


@unittest.skipUnless(os.name == "nt" and wx is not None, "Windows and wxPython required")
class NativeControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = wx.App(False)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.devices = [
            {"name": "JAWS headset", "index": 0},
            {"name": "Winamp speakers", "index": 1},
        ]
        self.winamp = stack.enter_context(patch.object(ui, "Winamp"))
        self.winamp.return_value.connected.return_value = False
        stack.enter_context(patch.object(ui, "EchoControl", side_effect=OSError))
        stack.enter_context(patch.object(ui, "load_state", return_value={}))
        stack.enter_context(patch.object(ui, "save_state"))
        stack.enter_context(patch.object(ui, "list_inputs", return_value=self.devices))
        self.frame = ui.Studio()
        self.frame.timer.Stop()
        self.addCleanup(self.destroy_frame)

    def destroy_frame(self):
        self.frame.Close(force=True)
        wx.YieldIfNeeded()

    def test_named_controls_and_tab_order(self):
        children = [
            child
            for child in self.frame.panel.GetChildren()
            if isinstance(
                child, (wx.Button, wx.ListBox, wx.Choice, wx.Slider, wx.CheckBox, wx.TextCtrl)
            )
        ]
        names = [child.GetName() for child in children]
        self.assertEqual(names[0], "Audio queue")
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(names))
        for child in children:
            if isinstance(child, (wx.Button, wx.CheckBox)):
                self.assertEqual(child.GetName(), child.GetLabel())
                self.assertNotIn(" button", child.GetName().lower())
        order = [
            "Audio queue",
            "Add audio files",
            "Play selected",
            "Next file",
            "Playback position (%)",
            "Winamp volume (%)",
            "Fader (%)",
            "Live echo",
            "Echo delay (ms)",
            "Sound library",
            "Recording device",
            "Start recording",
            "Recording status",
            "Reading text",
            "Studio status",
        ]
        self.assertEqual(
            [names.index(label) for label in order], sorted(names.index(label) for label in order)
        )
        self.assertEqual((self.frame.seek.GetMin(), self.frame.seek.GetMax()), (0, 100))
        self.assertEqual(
            (self.frame.echo_delay.GetMin(), self.frame.echo_delay.GetMax()), (50, 1000)
        )
        self.assertFalse(self.frame.echo_enabled.GetValue())

    def test_recording_device_selection_and_dynamic_button(self):
        self.assertEqual(self.frame.device.GetSelection(), wx.NOT_FOUND)
        self.frame.device.SetSelection(1)
        self.frame.on_device_changed()
        self.frame.refresh_devices()
        self.assertEqual(self.frame.device.GetStringSelection(), "Winamp speakers")
        self.frame.recorder.thread = Mock()
        self.frame.recorder.thread.is_alive.return_value = True
        self.frame.recorder.ready.set()
        self.frame.recorder.pause_event.set()
        self.frame.update_record_controls()
        self.assertEqual(self.frame.pause_button.GetName(), "Resume recording")
        self.assertEqual(self.frame.pause_button.GetLabel(), "Resume recording")
        self.assertTrue(self.frame.pause_button.IsEnabled())
        self.frame.recorder.thread.is_alive.return_value = False
        self.frame.update_record_controls()
        self.assertFalse(self.frame.pause_button.IsEnabled())
        self.assertEqual(self.frame.pause_button.GetName(), "Pause recording")
        with patch.object(ui, "list_inputs", return_value=[self.devices[0]]):
            self.frame.refresh_devices()
        self.assertEqual(self.frame.device.GetSelection(), wx.NOT_FOUND)

    def test_reading_window_long_plain_text_and_focus_return(self):
        fixture = "\n".join(
            ["This is a plain text script with unicode café and punctuation."] * 220
        )
        self.assertGreater(len(fixture.split()), 1500)
        self.frame.open_reading()
        pad = self.frame.reading_window
        self.assertEqual(pad.text.GetName(), "Reading text")
        self.assertTrue(pad.text.IsMultiLine())
        self.assertTrue(pad.text.IsEditable())
        for button in (pad.count_button, pad.clear_button, pad.back_button):
            self.assertEqual(button.GetLabel(), button.GetName())
        pad.text.WriteText(fixture)
        self.assertEqual(pad.text.GetValue(), fixture)
        self.assertGreater(pad.text.GetLastPosition(), 12000)
        with patch.object(wx, "MessageBox", return_value=wx.OK) as dialog:
            pad.word_count()
            self.assertIn(f"{len(fixture.split()):,} words", dialog.call_args.args[0])
        pad.text.SetInsertionPoint(10)
        self.frame.close_reading()
        self.assertFalse(pad.IsShown())
        self.frame.open_reading()
        self.assertEqual(pad.text.GetValue(), fixture)
        self.assertEqual(pad.text.GetInsertionPoint(), 10)
        with patch.object(wx, "MessageBox", return_value=wx.NO):
            pad.clear_text()
        self.assertEqual(pad.text.GetValue(), fixture)
        with patch.object(wx, "MessageBox", return_value=wx.YES):
            pad.clear_text()
        self.assertEqual(pad.text.GetValue(), "")

    @unittest.skipUnless(os.environ.get("CI") == "true", "Clipboard test only on dedicated CI")
    def test_reading_window_native_paste(self):
        self.frame.open_reading()
        pad = self.frame.reading_window
        fixture = "\n".join(["One two three four five six seven eight nine ten."] * 220)
        self.assertEqual(len(fixture.split()), 2200)
        if not wx.TheClipboard.Open():
            self.skipTest("Clipboard unavailable on CI")
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(fixture)):
                self.skipTest("Unable to set CI clipboard")
        finally:
            wx.TheClipboard.Close()
        self.assertTrue(pad.text.CanPaste())
        pad.text.Paste()
        self.assertEqual(pad.text.GetValue(), fixture)

    def test_reading_window_does_not_steal_text_navigation(self):
        self.frame.open_reading()
        pad = self.frame.reading_window
        event = Mock()
        event.HasModifiers.return_value = True
        event.GetKeyCode.return_value = wx.WXK_LEFT
        pad.on_key(event)
        event.Skip.assert_called_once()
        self.winamp.return_value.play_index.assert_not_called()
        self.winamp.return_value.command.assert_not_called()
        with patch.object(self.frame, "toggle_play") as toggle:
            event.HasModifiers.return_value = False
            event.GetKeyCode.return_value = wx.WXK_F6
            pad.on_key(event)
            toggle.assert_called_once()

    def test_stop_cancels_pending_autoplay_and_queue_handle_change(self):
        self.frame.pending = ui.PendingQueue(["test.wav"], 0, 999999999, 7)
        self.frame.stop_play()
        self.assertIsNone(self.frame.pending.play_index)
        self.winamp.return_value.connected.return_value = True
        self.winamp.return_value.handle.return_value = 7
        self.winamp.return_value.count.return_value = 1
        self.winamp.return_value.status.return_value = (0, 0, -1, -1)
        self.frame.last_poll = 0
        self.frame.tick(None)
        self.assertIsNone(self.frame.pending)
        self.winamp.return_value.play_index.assert_not_called()
        self.frame.pending = ui.PendingQueue(["test.wav"], 0, 999999999, 7)
        self.winamp.return_value.handle.return_value = 8
        self.frame.last_poll = 0
        self.frame.tick(None)
        self.assertIsNone(self.frame.pending)
        self.winamp.return_value.play_index.assert_not_called()

    def test_mixer_errors_do_not_report_success(self):
        self.winamp.return_value.connected.return_value = True
        self.winamp.return_value.volume.side_effect = ui.WinampError("Winamp not responding")
        with patch.object(self.frame, "report") as report, patch.object(self.frame, "say") as say:
            self.frame.on_gain()
            report.assert_called_once()
            say.assert_not_called()
            report.reset_mock()
            self.frame.toggle_mute()
            report.assert_called_once()
            self.assertFalse(self.frame.muted)
            self.assertEqual(self.frame.mute_button.GetLabel(), "Mute Winamp")

    def test_sound_library_search_and_labels(self):
        entries = [
            {"name": "Arena cheer", "sha": "crowd", "category": "Crowds"},
            {"name": "Ring bell", "sha": "bell", "category": "Bells"},
        ]
        with (
            patch.object(ui, "catalog", return_value=entries),
            patch.object(
                ui,
                "installed",
                side_effect=lambda entry: "crowd.ogg" if entry["sha"] == "crowd" else None,
            ),
        ):
            self.frame.open_effects()
        lib = self.frame.effects_window
        self.assertEqual(lib.search.GetName(), "Search sounds")
        self.assertEqual(lib.category.GetName(), "Category")
        self.assertEqual(lib.list.GetName(), "Sound results")
        self.assertEqual(lib.volume.GetName(), "Effect volume (%)")
        self.assertEqual(lib.status.GetName(), "Library status")
        self.assertEqual(lib.install_button.GetLabel(), "Install sounds")
        self.assertEqual(lib.install_button.GetName(), "Install sounds")
        self.assertTrue(lib.play_button.IsEnabled())
        lib.search.ChangeValue("bell")
        lib.refresh()
        self.assertEqual(lib.list.GetCount(), 1)
        self.assertIn("not installed", lib.list.GetString(0))
        self.assertFalse(lib.play_button.IsEnabled())
        self.assertFalse(lib.add_button.IsEnabled())
        lib.search.ChangeValue("cheer")
        lib.refresh()
        self.assertTrue(lib.play_button.IsEnabled())
        self.frame.stop_effect()
        self.assertEqual(lib.status.GetValue(), "Sound effect stopped.")
        self.frame.close_effects()
        self.assertFalse(lib.IsShown())


if __name__ == "__main__":
    unittest.main()
