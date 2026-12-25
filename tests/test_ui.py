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
