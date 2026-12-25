"""Native, keyboard-first Windows UI for Winamp and endpoint recording."""

from pathlib import Path
import os
import queue
import subprocess
import threading
import time
import wx
from studio_core import (
    VERSION,
    RECORDINGS,
    AUDIO_EXTENSIONS,
    Winamp,
    WinampError,
    PendingQueue,
    Recorder,
    add_paths,
    move_item,
    gain,
    clock,
    save_queue,
    load_state,
    save_state,
    locate_winamp,
    list_inputs,
    matching_device_index,
    export_recording,
)

from echo_control import EchoControl
from sound_effects import EffectsPlayer, catalog, installed, install_library

TITLE = "BigJordyTV Soundboard Studio " + VERSION
ECHO_HELP = """Live echo setup:
1. Close Winamp. Run Install Echo Plug-in.bat from the program folder. If the DLL is not included, run Build Echo Plug-in.bat first (requires Visual Studio C++ Build Tools).
2. Reopen Winamp. Press Control+P, navigate to Plug-ins > DSP/Effect, and select BigJordyTV Live Echo.
3. In Soundboard Studio, press F8 to enable or bypass echo. Adjust Echo strength, Echo delay, and Echo feedback sliders as desired.
4. The echo is applied to 16-bit PCM in Winamp, including recordings captured from the Winamp output. It does not change JAWS speech. Effects played by the separate cue deck are dry; use Add to Winamp queue if you want echo on a cue.
Only one DSP/Effect plug-in may be active in Winamp at a time. If you stream through a different DSP plug-in, enabling this plug-in may replace that DSP. Existing Windows loopback recordings do not need another DSP."""

ROUTING_HELP = """To keep JAWS out of your recording:

1. Connect two Windows output devices, for example USB headphones and speakers. Keep both available.
2. In JAWS, press JAWS key + J, open Utilities, then Sound Cards. Select the headphones and verify you still hear speech. On supported JAWS versions, the layered command JAWS key + Space, V, C opens the sound-card selector.
3. In Winamp, press Control+P. Under Plug-ins, choose Output, select DirectSound Output, then Configure. Choose the other device on the Device tab. Restart playback if needed.
4. In this studio, refresh the Recording device list. Choose the loopback device matching Winamp, not the JAWS device.
5. Start a short test recording, play an audio file while navigating with JAWS, stop, then export and listen. Repeat if speech is audible. Other sounds sent to the recorded device are captured too.

If there is only one output endpoint, add a second physical output or an appropriately configured virtual audio device. This studio does not change your screen reader device automatically.
For NVDA, choose its output device in NVDA Settings, Audio (or the synthesizer dialog in older versions)."""
FILE_FILTER = (
    "Audio files|"
    + ";".join("*" + suffix for suffix in sorted(AUDIO_EXTENSIONS))
    + "|All files|*.*"
)


def make_button(parent, label, handler):
    """Use the native button role and one concise name, without spoken instructions."""
    button = wx.Button(parent, label=label, name=label)
    button.Bind(wx.EVT_BUTTON, handler)
    return button


def rename_button(button, label):
    """Do not emit redundant name changes during the polling timer."""
    if button.GetLabel() != label:
        button.SetLabel(label)
    if button.GetName() != label:
        button.SetName(label)


def set_enabled(control, enabled):
    if control.IsEnabled() != bool(enabled):
        control.Enable(bool(enabled))


def make_labelled(parent, sizer, label, factory, *, proportion=0, border=6):
    """Create a visible caption immediately before its named native control."""
    sizer.Add(wx.StaticText(parent, label=label), 0, wx.LEFT | wx.TOP, border)
    control = factory(name=label)
    sizer.Add(control, proportion, wx.EXPAND | wx.ALL, border)
    return control


def make_slider(parent, sizer, label, value, event, minimum=0, maximum=100, step=1, page=10):
    slider = make_labelled(
        parent,
        sizer,
        label,
        lambda **kw: wx.Slider(
            parent, value=value, minValue=minimum, maxValue=maximum, style=wx.SL_HORIZONTAL, **kw
        ),
    )
    slider.SetLineSize(step)
    slider.SetPageSize(page)
    slider.Bind(wx.EVT_SLIDER, event)
    return slider


class Studio(wx.Frame):
    def __init__(self):
        super().__init__(None, title=TITLE, size=(900, 760))
        self.settings = load_state()
        self.tracks = (
            [p for p in self.settings.get("tracks", []) if isinstance(p, str)]
            if isinstance(self.settings.get("tracks"), list)
            else []
        )
        self.winamp = Winamp()
        self.recorder = Recorder()
        self.effects_player = EffectsPlayer()
        self.effects_window = None
        self.current_effect_name = None
        self.effect_stopped = False
        self.library_return_focus = None
        self.reading_window = None
        self.reading_return_focus = None
        self.echo = None
        try:
            self.echo = EchoControl()
        except (OSError, AttributeError):
            pass
        self.devices = []
        self.loaded = None
        self.loaded_handle = None
        self.pending = None
        self.duration = -1
        self.muted = False
        self.fade = None
        self.last_recording = self.settings.get("last_recording")
        if not isinstance(self.last_recording, str):
            self.last_recording = None
        self.exporting = False
        self.results = queue.Queue()
        self.last_poll = 0
        self.now_track_status = None
        self.last_seek = 0
        self.panel = wx.ScrolledWindow(self, style=wx.TAB_TRAVERSAL | wx.VSCROLL)
        self.panel.SetScrollRate(0, 12)
        self.layout = wx.BoxSizer(wx.VERTICAL)
        self.panel.SetSizer(self.layout)
        self.build_menu()
        self.section("Audio queue")
        self.list = wx.ListBox(self.panel, name="Audio queue", style=wx.LB_SINGLE)
        self.list.SetMinSize((-1, 120))
        self.layout.Add(self.list, 1, wx.EXPAND | wx.ALL, 6)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, self.play_selected)
        self.row(
            [
                ("Add audio files", self.import_files),
                ("Remove selected", self.remove),
                ("Move up", lambda e: self.move(-1)),
                ("Move down", lambda e: self.move(1)),
                ("Save playlist", self.save_playlist),
            ]
        )
        self.section("Winamp transport")
        self.row(
            [
                ("Open Winamp", self.launch),
                ("Load Winamp queue", self.load_queue),
                ("Play selected", self.play_selected),
                ("Play/Pause", self.toggle_play),
                ("Stop playback", self.stop_play),
            ]
        )
        self.row(
            [
                ("Previous file", lambda e: self.skip(-1)),
                ("Next file", lambda e: self.skip(1)),
                ("Back 10 seconds", lambda e: self.jump(-10000)),
                ("Forward 10 seconds", lambda e: self.jump(10000)),
            ]
        )
        self.now = self.readout("Now playing", "Winamp is not connected.")
        self.seek = self.slider("Playback position (%)", 0, self.on_seek)
        self.seek.Disable()
        self.section("Mixer")
        self.volume = self.slider("Winamp volume (%)", 70, self.on_gain)
        self.fader = self.slider("Fader (%)", 100, self.on_gain)
        self.row(
            [
                ("Volume down", lambda e: self.step_volume(-5)),
                ("Volume up", lambda e: self.step_volume(5)),
                ("Fade in", lambda e: self.begin_fade(100)),
                ("Fade out", lambda e: self.begin_fade(0)),
            ]
        )
        self.mute_button = self.row([("Mute Winamp", self.toggle_mute)])[0]
        self.section("Live echo for Winamp")
        self.echo_enabled = wx.CheckBox(self.panel, label="Live echo", name="Live echo")
        self.echo_enabled.Bind(wx.EVT_CHECKBOX, self.on_echo)
        self.layout.Add(self.echo_enabled, 0, wx.ALL, 6)
        self.echo_wet = self.slider("Echo strength (%)", 30, self.on_echo)
        self.echo_delay = self.slider("Echo delay (ms)", 280, self.on_echo, 50, 1000, 10, 50)
        self.echo_feedback = self.slider("Echo feedback (%)", 35, self.on_echo, 0, 80)
        self.echo_status = self.readout("Echo status", "Echo bypassed.")
        self.row([("Echo setup", self.echo_help), ("Reset echo", self.reset_echo)])
        self.section("Sound effects")
        self.effects_status = self.readout("Sound effects status", "Ready.")
        self.row([("Sound library", self.open_effects), ("Stop sound effect", self.stop_effect)])
        self.section("Recording and export")
        self.device = make_labelled(
            self.panel,
            self.layout,
            "Recording device",
            lambda **kw: wx.Choice(self.panel, **kw),
        )
        self.device.Bind(wx.EVT_CHOICE, self.on_device_changed)
        self.row(
            [
                ("Refresh devices", self.refresh_devices),
                ("Separate JAWS audio", self.routing_help),
                ("Windows sound mixer", self.open_mixer),
            ]
        )
        self.record_button, self.pause_button, self.stop_button, self.export_button = self.row(
            [
                ("Start recording", self.start_record),
                ("Pause recording", self.pause_record),
                ("Stop recording", self.stop_record),
                ("Export recording", self.export),
            ]
        )
        self.row(
            [
                ("Recordings folder", self.open_recordings),
                ("Choose recording", self.choose_recording),
            ]
        )
        self.rec_status = self.readout("Recording status", "Ready. No recording active.")
        self.section("Reading")
        self.reading_button = self.row([("Reading text", self.open_reading)])[0]
        self.status = self.readout("Studio status", "Press Control+I to add audio files.")
        self.populate()
        self.refresh_devices()
        self.say(
            f"{len(self.tracks)} files in queue."
            if self.tracks
            else "No audio files. Press Ctrl+I to add files."
        )
        if self.device.GetSelection() == wx.NOT_FOUND:
            self.say(
                self.status.GetValue()
                + " Select a recording device before recording or playing effects."
            )
        self.update_record_controls()
        self.on_echo()
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.tick, self.timer)
        self.timer.Start(100)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.list.SetFocus()
        self.panel.FitInside()
        self.Center()

    def section(self, text):
        title = wx.StaticText(self.panel, label=text)
        font = title.GetFont()
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        title.SetFont(font)
        self.layout.Add(title, 0, wx.LEFT | wx.TOP, 8)

    def row(self, actions):
        line = wx.WrapSizer(wx.HORIZONTAL)
        buttons = []
        for label, fn in actions:
            button = make_button(self.panel, label, fn)
            line.Add(button, 0, wx.ALL, 3)
            buttons.append(button)
        self.layout.Add(line, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 3)
        return buttons

    def slider(self, label, value, event, minimum=0, maximum=100, step=1, page=10):
        return make_slider(
            self.panel, self.layout, label, value, event, minimum, maximum, step, page
        )

    def readout(self, label, value):
        line = wx.BoxSizer(wx.HORIZONTAL)
        line.Add(
            wx.StaticText(self.panel, label=label + ":"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8
        )
        control = wx.TextCtrl(self.panel, value=value, style=wx.TE_READONLY, name=label)
        line.Add(control, 1, wx.EXPAND)
        self.layout.Add(line, 0, wx.EXPAND | wx.ALL, 6)
        return control

    @staticmethod
    def set_readout(control, text):
        if control.GetValue() != text:
            control.ChangeValue(text)

    def build_menu(self):
        bar = wx.MenuBar()
        groups = [
            (
                "&File",
                [
                    ("Add audio files\tCtrl+I", self.import_files),
                    ("Save playlist\tCtrl+Shift+S", self.save_playlist),
                    ("Recordings folder", self.open_recordings),
                    ("Reading text\tCtrl+T", self.open_reading),
                    ("Exit\tAlt+F4", lambda e: self.Close()),
                ],
            ),
            (
                "&Playback",
                [
                    ("Open Winamp", self.launch),
                    ("Load Winamp queue", self.load_queue),
                    ("Play selected\tF5", self.play_selected),
                    ("Play/Pause\tF6", self.toggle_play),
                    ("Stop playback\tF7", self.stop_play),
                    ("Previous file\tCtrl+Left", lambda e: self.skip(-1)),
                    ("Next file\tCtrl+Right", lambda e: self.skip(1)),
                    ("Mute or unmute\tCtrl+M", self.toggle_mute),
                ]
                + [
                    (f"Play slot {i}\tCtrl+{i}", lambda e, n=i: self.play_slot(n - 1))
                    for i in range(1, 10)
                ],
            ),
            (
                "&Effects",
                [
                    ("Toggle Winamp echo\tF8", self.toggle_echo),
                    ("Echo setup", self.echo_help),
                    ("Sound library\tCtrl+L", self.open_effects),
                    ("Stop sound effect\tCtrl+K", self.stop_effect),
                ],
            ),
            (
                "&Recording",
                [
                    ("Start recording\tF9", self.start_record),
                    ("Stop recording\tF10", self.stop_record),
                    ("Pause or resume recording\tF11", self.pause_record),
                    ("Export recording\tCtrl+E", self.export),
                    ("Choose recording", self.choose_recording),
                ],
            ),
            (
                "&Help",
                [
                    ("Studio status\tF12", self.read_status),
                    ("Separate JAWS audio", self.routing_help),
                    ("Windows sound mixer", self.open_mixer),
                    ("About", lambda e: self.info(TITLE)),
                ],
            ),
        ]
        for label, entries in groups:
            menu = wx.Menu()
            for item_label, handler in entries:
                item = menu.Append(wx.ID_ANY, item_label)
                self.Bind(wx.EVT_MENU, handler, item)
            bar.Append(menu, label)
        self.SetMenuBar(bar)

    def say(self, text):
        self.set_readout(self.status, text)

    def info(self, text):
        wx.MessageBox(text, TITLE, wx.OK | wx.ICON_INFORMATION, self)

    def report(self, exc):
        self.say(str(exc))
        wx.MessageBox(str(exc), "Soundboard error", wx.OK | wx.ICON_ERROR, self)

    def yes(self, prompt):
        return (
            wx.MessageBox(prompt, TITLE, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            == wx.YES
        )

    def perform(self, action, success=None):
        try:
            value = action()
            if success:
                self.say(success)
            return value
        except (WinampError, OSError, ValueError, RuntimeError) as exc:
            self.report(exc)
            return None

    def populate(self, selected=0):
        self.list.Set(
            [
                f"{i + 1}. {Path(p).name}" + (" (missing)" if not Path(p).is_file() else "")
                for i, p in enumerate(self.tracks)
            ]
        )
        if self.tracks:
            self.list.SetSelection(max(0, min(selected, len(self.tracks) - 1)))

    def remember(self):
        try:
            index = self.device.GetSelection()
            self.settings.update(
                {
                    "tracks": self.tracks,
                    "last_recording": self.last_recording,
                    "device": self.devices[index]["name"]
                    if 0 <= index < len(self.devices)
                    else self.settings.get("device"),
                }
            )
            save_state(self.settings)
        except OSError as exc:
            self.say("Could not save local settings: " + str(exc))

    def import_files(self, event=None):
        with wx.FileDialog(
            self,
            "Choose audio files",
            wildcard=FILE_FILTER,
            style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            before = len(self.tracks)
            self.tracks = add_paths(self.tracks, dlg.GetPaths())
        self.populate(before)
        self.say(
            f"{len(self.tracks) - before} audio files added. {len(self.tracks)} total. Load the updated queue when ready."
        )
        self.remember()

    def remove(self, event=None):
        i = self.list.GetSelection()
        if i == wx.NOT_FOUND:
            return self.say("Select a file to remove.")
        name = Path(self.tracks.pop(i)).name
        self.populate(i)
        self.say(f"Removed {name} from the studio queue, not from your computer.")
        self.remember()

    def move(self, direction):
        self.tracks, selected = move_item(self.tracks, self.list.GetSelection(), direction)
        self.populate(selected)
        self.say("Queue order updated. Load the queue when ready.")
        self.remember()

    def save_playlist(self, event=None):
        if not self.tracks:
            return self.say("No files to save.")
        with wx.FileDialog(
            self,
            "Save Winamp playlist",
            defaultFile="Soundboard.m3u8",
            wildcard="M3U8 playlist|*.m3u8",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.perform(lambda: save_queue(dlg.GetPath(), self.tracks), "Playlist saved.")

    def launch(self, event=None):
        if self.winamp.connected():
            self.say("Winamp is already open.")
            return
        path = self.settings.get("winamp")
        if not isinstance(path, str) or not Path(path).is_file():
            path = locate_winamp()
        if not path or not Path(path).is_file():
            with wx.FileDialog(
                self,
                "Locate installed winamp.exe",
                wildcard="Winamp executable|winamp.exe",
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
            ) as dlg:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                path = dlg.GetPath()
        if Path(path).name.lower() != "winamp.exe":
            return self.report("Select the installed winamp.exe.")
        try:
            subprocess.Popen([path], cwd=str(Path(path).parent))
            self.settings["winamp"] = path
            self.remember()
            self.say("Starting Winamp. Wait for its connection before loading the queue.")
        except OSError as exc:
            self.report(exc)

    def load_queue(self, event=None, play_index=None):
        if self.pending:
            if play_index is not None and self.pending.tracks == self.tracks:
                self.pending.play_index = play_index
                return self.say("Selected file will play when the queue finishes loading.")
            return self.say("Winamp is loading the queue.")
        if not self.tracks:
            return self.say("Add files with Control+I first.")
        try:
            if self.winamp.count() > 0 and not self.yes(
                "Replace the current Winamp playlist and stop its playback? Save that playlist in Winamp first if you need it. No audio files are deleted."
            ):
                return
            snapshot = list(self.tracks)
            self.loaded = self.loaded_handle = None
            handle = self.winamp.handle()
            self.winamp.replace_queue(snapshot)
            self.pending = PendingQueue(snapshot, play_index, time.monotonic() + 8, handle)
            self.say("Loading queue into Winamp…")
        except (WinampError, OSError, ValueError) as exc:
            self.report(exc)

    def on_key(self, event):
        if (
            self.list.HasFocus()
            and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and not event.HasModifiers()
        ):
            self.play_selected()
            return
        event.Skip()

    def play_selected(self, event=None):
        self.play_slot(self.list.GetSelection())

    def play_slot(self, index):
        if not 0 <= index < len(self.tracks):
            return self.say("Select a file or add more soundboard slots.")
        self.list.SetSelection(index)
        try:
            if (
                self.loaded != self.tracks
                or self.loaded_handle != self.winamp.handle()
                or self.winamp.count() != len(self.tracks)
            ):
                self.load_queue(play_index=index)
            else:
                self.apply_gain()
                self.winamp.play_index(index)
                self.say("Playing " + Path(self.tracks[index]).name)
        except (WinampError, OSError, ValueError) as exc:
            self.report(exc)

    def toggle_play(self, event=None):
        if self.pending:
            return self.say("Wait for the Winamp queue to finish loading.")

        def act():
            if self.winamp.ipc(104) in (1, 3):
                self.winamp.command(40046)
            elif self.winamp.count() > 0:
                self.apply_gain()
                self.winamp.command(40045)
            else:
                self.play_selected()

        self.perform(act)

    def stop_play(self, event=None):
        # A queued autoplay request must not restart audio after Stop.
        if self.pending:
            self.pending.play_index = None
        self.perform(lambda: self.winamp.command(40047), "Playback stopped.")

    def skip(self, delta):
        if self.pending:
            return self.say("Wait for the Winamp queue to finish loading.")

        def act():
            count = self.winamp.count()
            cur = self.winamp.ipc(125)
            if not 0 <= cur + delta < count:
                self.say("No next file." if delta > 0 else "No previous file.")
                return
            self.apply_gain()
            self.winamp.play_index(cur + delta)
            self.say("Next file cued." if delta > 0 else "Previous file cued.")

        self.perform(act)

    def jump(self, offset):
        def act():
            _, _, position, length = self.winamp.status()
            if position < 0 or length <= 0:
                raise WinampError("No seekable track.")
            self.winamp.seek(100 * (position + offset) / length, length)

        self.perform(act)

    def on_seek(self, event):
        self.last_seek = time.monotonic()
        value = self.seek.GetValue()
        self.perform(
            lambda: self.winamp.seek(value, self.duration), f"Playback position {value} percent."
        )

    def apply_gain(self):
        self.winamp.volume(gain(self.volume.GetValue(), self.fader.GetValue(), self.muted))

    def on_gain(self, event=None):
        self.fade = None
        status = f"Volume {self.volume.GetValue()} percent; fader {self.fader.GetValue()} percent."
        if self.winamp.connected():
            self.perform(self.apply_gain, status)
        else:
            self.say(status + " Open Winamp to apply.")

    def step_volume(self, step):
        self.volume.SetValue(max(0, min(100, self.volume.GetValue() + step)))
        self.on_gain()

    def toggle_mute(self, event=None):
        requested = not self.muted
        if self.winamp.connected():
            try:
                self.winamp.volume(gain(self.volume.GetValue(), self.fader.GetValue(), requested))
            except (WinampError, OSError, ValueError) as exc:
                self.report(exc)
                return
            status = "Winamp muted." if requested else "Winamp unmuted."
        else:
            status = "Winamp will start muted." if requested else "Winamp mute off."
        self.muted = requested
        label = "Unmute Winamp" if requested else "Mute Winamp"
        rename_button(self.mute_button, label)
        self.say(status)

    def begin_fade(self, end):
        if not self.winamp.connected():
            return self.say("Open Winamp first.")
        if end == 100 and self.fader.GetValue() == 100:
            self.fader.SetValue(0)
        self.fade = (time.monotonic(), self.fader.GetValue(), end)
        self.say("Fading in over three seconds." if end else "Fading out over three seconds.")

    def refresh_devices(self, event=None):
        if self.recorder.busy:
            return self.say("Wait for recording to finish before refreshing devices.")
        previous = self.settings.get("device")
        if 0 <= self.device.GetSelection() < len(self.devices):
            previous = self.devices[self.device.GetSelection()]["name"]
        try:
            self.devices = list_inputs()
            self.device.Set([d["name"] for d in self.devices])
            if self.devices:
                idx = matching_device_index(self.devices, previous)
                self.device.SetSelection(idx)
                if idx == wx.NOT_FOUND:
                    self.say("Select the Winamp recording device, not the JAWS device.")
                else:
                    self.say(f"{len(self.devices)} recording devices available.")
            else:
                self.say("No WASAPI loopback devices found.")
        except Exception as exc:
            self.devices = []
            self.device.Clear()
            self.say("Recording devices unavailable: " + str(exc))

    def on_device_changed(self, event=None):
        self.remember()
        index = self.device.GetSelection()
        if 0 <= index < len(self.devices):
            if self.effects_player.active:
                self.stop_effect()
            self.say("Recording device: " + self.devices[index]["name"])

    def routing_help(self, event=None):
        with wx.Dialog(self, title="Separate JAWS audio setup", size=(720, 520)) as dlg:
            box = wx.BoxSizer(wx.VERTICAL)
            text = wx.TextCtrl(
                dlg,
                value=ROUTING_HELP,
                style=wx.TE_MULTILINE | wx.TE_READONLY,
                name="JAWS audio routing instructions",
            )
            box.Add(text, 1, wx.EXPAND | wx.ALL, 10)
            box.Add(dlg.CreateButtonSizer(wx.OK), 0, wx.ALIGN_RIGHT | wx.ALL, 10)
            dlg.SetSizer(box)
            text.SetFocus()
            dlg.ShowModal()

    def open_mixer(self, event=None):
        self.perform(lambda: os.startfile("ms-settings:apps-volume"))

    def echo_help(self, event=None):
        self.info(ECHO_HELP)

    def on_echo(self, event=None):
        if self.echo:
            self.echo.update(
                self.echo_enabled.GetValue(),
                self.echo_wet.GetValue(),
                self.echo_delay.GetValue(),
                self.echo_feedback.GetValue(),
            )
        self.update_echo_status()
        if event is not None and event.GetEventObject() == self.echo_delay:
            self.say(f"Echo delay: {self.echo_delay.GetValue()} ms.")

    def toggle_echo(self, event=None):
        self.echo_enabled.SetValue(not self.echo_enabled.GetValue())
        self.on_echo()
        self.say(self.echo_status.GetValue())

    def reset_echo(self, event=None):
        self.echo_enabled.SetValue(False)
        self.echo_wet.SetValue(30)
        self.echo_delay.SetValue(280)
        self.echo_feedback.SetValue(35)
        self.on_echo()
        self.say("Echo reset and bypassed.")

    def update_echo_status(self):
        if not self.echo:
            message = "Echo control unavailable. Check installation."
        elif not self.echo_enabled.GetValue():
            message = "Echo bypassed."
        else:
            code = self.echo.status()
            message = {
                0: "Echo requested. Select BigJordyTV Live Echo in Winamp DSP/Effect.",
                1: "Echo enabled; ready for Winamp playback.",
                2: "Echo enabled for Winamp PCM.",
                3: "Echo bypassed for unsupported PCM format.",
                4: "Echo processing error; audio bypassed.",
            }.get(code, "Echo status unknown.")
        self.set_readout(self.echo_status, message)

    def open_effects(self, event=None):
        if not self.effects_window or not self.effects_window.IsShown():
            focus = wx.Window.FindFocus()
            self.library_return_focus = (
                focus if focus and focus.GetParent() == self.panel else self.list
            )
        if not self.effects_window:
            self.effects_window = SoundLibrary(self)
        self.effects_window.Show()
        self.effects_window.Raise()
        self.effects_window.search.SetFocus()

    def close_effects(self, event=None):
        if self.effects_window:
            self.effects_window.Hide()
        self.Raise()
        target = self.library_return_focus
        if target and target.IsEnabled() and target.IsShown():
            target.SetFocus()
        else:
            self.list.SetFocus()

    def set_effect_status(self, text):
        self.set_readout(self.effects_status, text)
        if self.effects_window:
            self.effects_window.set_status(text)

    def stop_effect(self, event=None):
        self.effect_stopped = True
        self.effects_player.stop()
        self.set_effect_status("Sound effect stopped.")

    def play_effect(self, entry):
        index = self.device.GetSelection()
        if not 0 <= index < len(self.devices):
            message = "Select the Winamp recording device first."
            self.set_effect_status(message)
            self.report(message)
            return False
        path = installed(entry)
        if not path:
            message = "Sound not installed. Choose Install sounds."
            self.set_effect_status(message)
            self.report(message)
            return False
        self.current_effect_name = entry["name"]
        self.effect_stopped = False
        self.effects_player.play(path, self.devices[index])
        self.set_effect_status("Starting: " + self.current_effect_name)
        return True

    def add_effect_to_queue(self, entry):
        path = installed(entry)
        if not path:
            message = "Sound not installed. Choose Install sounds."
            self.set_effect_status(message)
            self.report(message)
            return False
        self.tracks = add_paths(self.tracks, [path])
        self.populate(len(self.tracks) - 1)
        self.remember()
        self.say("Added " + entry["name"] + " to Winamp queue. Load the queue when ready.")
        if self.effects_window:
            self.effects_window.set_status(self.status.GetValue())
        return True

    def open_reading(self, event=None):
        if not self.reading_window or not self.reading_window.IsShown():
            focus = wx.Window.FindFocus()
            self.reading_return_focus = (
                focus if focus and focus.GetParent() == self.panel else self.reading_button
            )
        if not self.reading_window:
            self.reading_window = ReadingWindow(self)
        self.reading_window.Show()
        self.reading_window.Raise()
        self.reading_window.text.SetFocus()

    def close_reading(self, event=None):
        if self.reading_window:
            self.reading_window.Hide()
        self.Raise()
        target = self.reading_return_focus
        if target and target.IsEnabled() and target.IsShown():
            target.SetFocus()
        else:
            self.reading_button.SetFocus()

    def read_status(self, event=None):
        self.status.SetFocus()
        self.status.SetSelection(-1, -1)

    def start_record(self, event=None):
        if self.recorder.busy:
            return self.say("Recording is active or still finalizing.")
        i = self.device.GetSelection()
        if not 0 <= i < len(self.devices):
            return self.report("Select a recording device. Refresh the list if needed.")
        if not self.yes(
            "Record all audio heard on "
            + self.devices[i]["name"]
            + "? JAWS and any other sounds on this device will also be captured. Make sure JAWS uses a different output device and only record audio you have permission to record."
        ):
            return
        try:
            self.recorder.start(self.devices[i])
            self.remember()
            self.set_readout(
                self.rec_status, "Starting recording. Wait for Recording before playing."
            )
            self.update_record_controls()
        except Exception as exc:
            self.report(exc)

    def pause_record(self, event=None):
        if (
            not self.recorder.active
            or not self.recorder.ready.is_set()
            or self.recorder.stop_event.is_set()
        ):
            return self.say("No active recording to pause.")
        if self.recorder.pause_event.is_set():
            self.recorder.pause_event.clear()
            self.say("Recording resumed.")
        else:
            self.recorder.pause_event.set()
            self.say("Recording paused; paused audio will not be included.")
        self.update_record_controls()

    def stop_record(self, event=None):
        if not self.recorder.active:
            return self.say("No active recording.")
        self.recorder.stop()
        self.set_readout(self.rec_status, "Stopping recording. Finalizing WAV file.")
        self.update_record_controls()

    def update_record_controls(self):
        active = self.recorder.active
        busy = self.recorder.busy
        stopping = self.recorder.stop_event.is_set()
        set_enabled(self.record_button, not busy)
        set_enabled(self.pause_button, active and self.recorder.ready.is_set() and not stopping)
        set_enabled(self.stop_button, active and not stopping)
        label = (
            "Resume recording"
            if active and self.recorder.pause_event.is_set()
            else "Pause recording"
        )
        rename_button(self.pause_button, label)
        set_enabled(self.device, not busy)
        set_enabled(
            self.export_button,
            not busy
            and not self.exporting
            and bool(self.last_recording)
            and Path(self.last_recording).is_file(),
        )

    def choose_recording(self, event=None):
        if self.recorder.busy:
            return self.say("Wait for recording to finish before choosing another.")
        if self.exporting:
            return self.say("Wait for export to finish.")
        try:
            RECORDINGS.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return self.report(exc)
        with wx.FileDialog(
            self,
            "Choose WAV master",
            defaultDir=str(RECORDINGS),
            wildcard="WAV audio|*.wav",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            self.last_recording = dlg.GetPath()
        self.remember()
        self.update_record_controls()
        self.say("Selected recording " + Path(self.last_recording).name)

    def open_recordings(self, event=None):
        def act():
            RECORDINGS.mkdir(parents=True, exist_ok=True)
            os.startfile(str(RECORDINGS))

        self.perform(act)

    def export(self, event=None):
        if self.recorder.busy:
            return self.say("Wait for recording to finish before exporting.")
        if self.exporting:
            return self.say("An export is already running.")
        if not self.last_recording or not Path(self.last_recording).is_file():
            return self.say("Record audio or choose a previous WAV recording first.")
        with wx.FileDialog(
            self,
            "Export recording",
            defaultFile=Path(self.last_recording).stem + "-export.wav",
            wildcard="WAV audio|*.wav|MP3 audio|*.mp3|FLAC audio|*.flac",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            target = Path(dlg.GetPath())
            ext = (".wav", ".mp3", ".flac")[dlg.GetFilterIndex()]
            if target.suffix.lower() != ext:
                target = target.with_suffix(ext)
                if target.exists() and not self.yes("Replace existing file " + str(target) + "?"):
                    return
        source = self.last_recording
        self.exporting = True
        self.update_record_controls()
        self.say("Exporting " + target.name + "…")

        def worker():
            try:
                export_recording(source, target)
                self.results.put(("ok", str(target)))
            except Exception as exc:
                self.results.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def tick(self, event):
        while True:
            try:
                serial, kind, value = self.effects_player.events.get_nowait()
            except queue.Empty:
                break
            if serial != self.effects_player.serial or self.effect_stopped:
                continue
            if kind == "playing":
                self.set_effect_status("Playing: " + (self.current_effect_name or value))
            elif kind == "error":
                self.effect_stopped = (
                    True  # Preserve the error instead of replacing it with "finished".
                )
                self.set_effect_status("Sound effect error: " + value)
            elif kind == "done":
                self.set_effect_status("Sound effect finished.")
        if self.effects_window:
            self.effects_window.poll()
        while True:
            try:
                kind, value = self.recorder.events.get_nowait()
            except queue.Empty:
                break
            if kind == "started":
                self.say("Recording started on the selected audio device.")
            elif kind == "finished":
                if value:
                    self.last_recording = value
                    self.remember()
                if self.recorder.error:
                    self.set_readout(
                        self.rec_status, "Recording stopped with an error: " + self.recorder.error
                    )
                    self.say(("Partial recording saved. " if value else "") + self.recorder.error)
                else:
                    self.set_readout(self.rec_status, "Recording saved: " + Path(value).name)
                    self.say("Recording saved. Press Control+E to export.")
        if (
            self.recorder.active
            and self.recorder.ready.is_set()
            and not self.recorder.stop_event.is_set()
        ):
            elapsed = clock(self.recorder.frames * 1000 // max(1, self.recorder.rate))
            state = "Recording paused" if self.recorder.pause_event.is_set() else "Recording"
            if not self.rec_status.HasFocus() or not self.rec_status.GetValue().startswith(
                state + " —"
            ):
                self.set_readout(self.rec_status, state + " — " + elapsed)
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                break
            self.exporting = False
            if kind == "error":
                self.report(value)
            else:
                self.say("Export complete: " + value)
        self.update_record_controls()
        now = time.monotonic()
        if self.fade:
            start, initial, end = self.fade
            ratio = min(1, (now - start) / 3)
            self.fader.SetValue(round(initial + (end - initial) * ratio))
            try:
                self.apply_gain()
                if ratio >= 1:
                    self.fade = None
                    self.say("Fade complete.")
            except WinampError as exc:
                self.fade = None
                self.say(str(exc))
        if now - self.last_poll < 0.5:
            return
        self.last_poll = now
        self.update_echo_status()
        try:
            if not self.winamp.connected():
                self.now_track_status = None
                self.set_readout(self.now, "Winamp is not connected.")
                set_enabled(self.seek, False)
                self.loaded = self.loaded_handle = None
                self.pending = None
                return
            if self.pending:
                pending = self.pending
                if pending.handle != self.winamp.handle():
                    self.pending = None
                    self.loaded = self.loaded_handle = None
                    self.say("Winamp changed while loading. Load the queue again.")
                    return
                if self.winamp.count() == len(pending.tracks):
                    self.loaded = pending.tracks
                    self.loaded_handle = pending.handle
                    self.pending = None
                    self.apply_gain()
                    if pending.play_index is not None:
                        self.winamp.play_index(pending.play_index)
                    self.say("Winamp queue loaded: " + str(len(pending.tracks)) + " files.")
                elif now > pending.deadline:
                    self.pending = None
                    self.say(
                        "Winamp did not load the expected queue. Check the playlist in Winamp and try again."
                    )
                    return
            state, index, pos, length = self.winamp.status()
            self.duration = length
            title = (
                Path(self.loaded[index]).name
                if self.loaded
                and self.loaded_handle == self.winamp.handle()
                and 0 <= index < len(self.loaded)
                else "Winamp playlist item " + str(index + 1)
            )
            track_status = (
                f"{'Playing' if state == 1 else 'Paused' if state == 3 else 'Stopped'}: {title}"
            )
            if not self.now.HasFocus() or self.now_track_status != track_status:
                self.set_readout(
                    self.now,
                    track_status
                    + (f" — {clock(pos)} of {clock(length)}" if length > 0 and pos >= 0 else ""),
                )
                self.now_track_status = track_status
            set_enabled(self.seek, length > 0 and pos >= 0)
            if (
                now - self.last_seek > 1
                and not self.seek.HasCapture()
                and not self.seek.HasFocus()
                and length > 0
                and pos >= 0
            ):
                position = max(0, min(100, round(pos * 100 / length)))
                if position != self.seek.GetValue():
                    self.seek.SetValue(position)
        except WinampError as exc:
            self.now_track_status = None
            self.set_readout(self.now, str(exc))
            set_enabled(self.seek, False)

    def on_close(self, event):
        if self.recorder.busy or self.exporting:
            if event.CanVeto():
                event.Veto()
                self.info("Stop recording and wait for the WAV or export to finish before closing.")
                return
        if self.effects_window and self.effects_window.installing and event.CanVeto():
            event.Veto()
            self.info("Wait for sound library installation to finish before closing.")
            return
        if (
            self.reading_window
            and self.reading_window.text.GetValue()
            and event.CanVeto()
            and not self.yes(
                "Exit and discard the reading text? Copy it elsewhere first if you want to keep it."
            )
        ):
            event.Veto()
            return
        self.effects_player.stop()
        if self.effects_window:
            self.effects_window.Destroy()
        if self.reading_window:
            self.reading_window.Destroy()
        if self.echo:
            self.echo.close()
        self.remember()
        self.timer.Stop()
        self.Destroy()


class ReadingWindow(wx.Frame):
    """A modeless plain-text area; the screen reader handles speech and navigation."""

    MAX_CHARACTERS = 1_000_000

    def __init__(self, studio):
        super().__init__(studio, title="Reading text", size=(800, 600))
        self.studio = studio
        panel = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        self.text = make_labelled(
            panel,
            layout,
            "Reading text",
            lambda **kw: wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_WORDWRAP, **kw),
            proportion=1,
        )
        self.text.SetMaxLength(self.MAX_CHARACTERS)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self.count_button = make_button(panel, "Word count", self.word_count)
        self.clear_button = make_button(panel, "Clear text", self.clear_text)
        self.back_button = make_button(panel, "Back to studio", self.studio.close_reading)
        for button in (self.count_button, self.clear_button, self.back_button):
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        panel.SetSizer(layout)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.CenterOnParent()

    def word_count(self, event=None):
        count = len(self.text.GetValue().split())
        wx.MessageBox(
            f"{count:,} {'word' if count == 1 else 'words'}.",
            "Word count",
            wx.OK | wx.ICON_INFORMATION,
            self,
        )

    def clear_text(self, event=None):
        if (
            self.text.GetValue()
            and wx.MessageBox(
                "Clear the reading text?",
                "Clear text",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                self,
            )
            == wx.YES
        ):
            self.text.Clear()
        self.text.SetFocus()

    def on_key(self, event):
        # In particular, never intercept Ctrl+V, Ctrl+Left/Right, Home/End or Enter.
        if event.HasModifiers():
            event.Skip()
            return
        actions = {
            wx.WXK_ESCAPE: self.studio.close_reading,
            wx.WXK_F5: self.studio.play_selected,
            wx.WXK_F6: self.studio.toggle_play,
            wx.WXK_F7: self.studio.stop_play,
            wx.WXK_F8: self.studio.toggle_echo,
            wx.WXK_F9: self.studio.start_record,
            wx.WXK_F10: self.studio.stop_record,
            wx.WXK_F11: self.studio.pause_record,
            wx.WXK_F12: self.word_count,
        }
        action = actions.get(event.GetKeyCode())
        if action:
            action()
        else:
            event.Skip()

    def on_close(self, event):
        if event.CanVeto():
            event.Veto()
            self.studio.close_reading()
        else:
            self.Destroy()


class SoundLibrary(wx.Frame):
    """Modeless, searchable cue window; native controls and explicit status."""

    def __init__(self, studio):
        super().__init__(studio, title="Sound effects library", size=(760, 600))
        self.studio = studio
        self.entries = catalog()
        self.filtered = []
        self.installing = False
        self.jobs = queue.Queue()
        panel = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        self.search = make_labelled(
            panel, layout, "Search sounds", lambda **kw: wx.TextCtrl(panel, **kw)
        )
        self.category = make_labelled(
            panel,
            layout,
            "Category",
            lambda **kw: wx.Choice(
                panel,
                choices=["All categories"] + sorted({entry["category"] for entry in self.entries}),
                **kw,
            ),
        )
        self.category.SetSelection(0)
        self.list = make_labelled(
            panel,
            layout,
            "Sound results",
            lambda **kw: wx.ListBox(panel, style=wx.LB_SINGLE, **kw),
            proportion=1,
        )
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, self.play)
        self.list.Bind(wx.EVT_LISTBOX, self.update_actions)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self.install_button = make_button(panel, "Install sounds", self.install)
        self.play_button = make_button(panel, "Play sound", self.play)
        self.stop_button = make_button(panel, "Stop sound effect", self.studio.stop_effect)
        self.add_button = make_button(panel, "Add to Winamp queue", self.add)
        self.close_button = make_button(panel, "Close", self.studio.close_effects)
        for button in (
            self.install_button,
            self.play_button,
            self.stop_button,
            self.add_button,
            self.close_button,
        ):
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND)
        self.volume = make_slider(
            panel, layout, "Effect volume (%)", self.studio.effects_player.volume, self.on_volume
        )
        self.status = make_labelled(
            panel,
            layout,
            "Library status",
            lambda **kw: wx.TextCtrl(panel, style=wx.TE_READONLY, **kw),
        )
        panel.SetSizer(layout)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.search.Bind(wx.EVT_TEXT, self.refresh)
        self.category.Bind(wx.EVT_CHOICE, self.refresh)
        self.available = {e["sha"] for e in self.entries if installed(e)}
        self.refresh()
        self.set_status(
            f"{len(self.available)} of {len(self.entries)} sounds installed. Choose Install sounds to download missing files."
        )
        self.CenterOnParent()

    def set_status(self, text):
        Studio.set_readout(self.status, text)

    def on_volume(self, event=None):
        self.studio.effects_player.volume = self.volume.GetValue()

    def refresh(self, event=None):
        category = self.category.GetStringSelection()
        terms = self.search.GetValue().casefold().split()
        old_index = self.list.GetSelection()
        old_sha = self.filtered[old_index]["sha"] if 0 <= old_index < len(self.filtered) else None
        self.filtered = [
            entry
            for entry in self.entries
            if (category == "All categories" or entry["category"] == category)
            and all(term in (entry["name"] + " " + entry["category"]).casefold() for term in terms)
        ]
        self.list.Set(
            [
                f"{entry['name']} — {entry['category']}"
                + ("" if entry["sha"] in self.available else " (not installed)")
                for entry in self.filtered
            ]
        )
        if self.filtered:
            index = next((i for i, entry in enumerate(self.filtered) if entry["sha"] == old_sha), 0)
            self.list.SetSelection(index)
        self.update_actions()
        self.set_status(f"{len(self.filtered)} matching sounds; {len(self.available)} installed.")

    def update_actions(self, event=None):
        index = self.list.GetSelection()
        available = (
            0 <= index < len(self.filtered) and self.filtered[index]["sha"] in self.available
        )
        set_enabled(self.play_button, available)
        set_enabled(self.add_button, available)

    def selected(self):
        index = self.list.GetSelection()
        if 0 <= index < len(self.filtered):
            return self.filtered[index]
        self.set_status("Select a sound first.")
        return None

    def play(self, event=None):
        entry = self.selected()
        if entry:
            self.studio.play_effect(entry)

    def add(self, event=None):
        entry = self.selected()
        if entry:
            self.studio.add_effect_to_queue(entry)

    def on_key(self, event):
        key = event.GetKeyCode()
        if key == wx.WXK_ESCAPE and not event.HasModifiers():
            self.studio.close_effects()
        elif (
            key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and self.list.HasFocus()
            and not event.HasModifiers()
        ):
            self.play()
        elif key == wx.WXK_F12 and not event.HasModifiers():
            self.status.SetFocus()
            self.status.SetSelection(-1, -1)
        elif (
            event.ControlDown()
            and not event.AltDown()
            and not event.ShiftDown()
            and key == ord("K")
        ):
            self.studio.stop_effect()
        else:
            event.Skip()

    def install(self, event=None):
        if self.installing:
            return
        if not self.studio.yes(
            f"Download up to {len(self.entries)} verified sound effects from the CC0 and original-audio catalog into your local sound library? Internet access is required."
        ):
            return
        self.installing = True
        self.install_button.Disable()
        self.set_status("Downloading sound effects. You can continue playing existing cues.")

        def work():
            try:
                count, errors = install_library(
                    lambda a, b, c: self.jobs.put(
                        ("progress", f"{a} of {b} checked; {c} verified.")
                    )
                )
                self.jobs.put(("done", (count, errors)))
            except Exception as exc:
                self.jobs.put(("error", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, data = self.jobs.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self.set_status(data)
            else:
                self.installing = False
                self.install_button.Enable()
                self.available = {e["sha"] for e in self.entries if installed(e)}
                self.refresh()
                if kind == "error":
                    self.set_status("Download error: " + data)
                else:
                    count, errors = data
                    self.set_status(
                        f"{len(self.available)} of {len(self.entries)} effects installed."
                        + (
                            f" {len(errors)} not retrieved; retry to fill missing files."
                            if errors
                            else " All catalog sounds verified."
                        )
                    )
                self.studio.set_readout(self.studio.effects_status, self.status.GetValue())

    def on_close(self, event):
        if event.CanVeto():
            event.Veto()
            self.studio.close_effects()
        else:
            self.Destroy()


def main():
    app = wx.App(False)
    if os.name != "nt":
        wx.MessageBox("This program requires Windows 10 or 11 and Winamp.", "Windows required")
        return
    frame = Studio()
    frame.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
