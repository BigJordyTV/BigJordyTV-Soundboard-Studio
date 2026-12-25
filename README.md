# BigJordyTV Soundboard Studio — version 1.0.0

A Windows desktop audio-only studio designed for keyboard control with native
wxWidgets controls, with JAWS as the primary screen reader and NVDA as an
additional target. It uses the installed Winamp desktop player for playback.

## Installation (Windows 10 or 11, 64-bit)

1. Install Winamp desktop from https://www.winamp.com/ if it is not installed.
2. Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/
   if needed. Make sure the Python launcher (py.exe) is installed.
3. Extract the entire ZIP to a permanent folder, for example Documents\BigJordyTV Soundboard Studio.
4. Run Install Soundboard Studio.bat and wait for the completion message.
   This creates a private Python environment, installs dependencies from PyPI,
   and creates a desktop shortcut pointing to this folder's launcher.
5. Open the desktop shortcut or Launch Soundboard Studio.bat.
6. Optional: install FFmpeg for MP3/FLAC export, either on your PATH or
   place ffmpeg.exe beside soundboard.py. WAV export works without FFmpeg.
7. Optional: Build Windows EXE.bat builds a folder-based executable locally.
   The first release is a source-based Windows package, not a prebuilt EXE.

## Audio playback

- Control+I opens a multi-file picker. Add as many local clips as needed;
  the queue keeps the selected order and saves local path references.
- Open Winamp with the button. Choose its installed executable if needed.
- Load queue into Winamp (will ask before replacing a nonempty Winamp playlist).
  This stops playback and replaces the in-memory playlist, not audio files.
  Save an existing Winamp playlist in Winamp first if you want to keep it.
- Select an item and press F5 to play. Control+1 through Control+9 play slots
  one through nine. Double-click also plays the selected item.
- F6 plays or pauses, F7 stops, Control+Right plays the quick next file,
  Control+Left plays the previous file. The Quick next file button plays the
  next item immediately, including when the current track is stopped.
- Move selected clips up/down, remove entries without deleting media, or
  save the queue as a Winamp M3U8 playlist.
- If you change the queue, use Load queue into Winamp to apply changes or
  Play selected to reload it. Do not make external changes to the Winamp
  playlist while using the studio; it cannot reliably detect all such edits.
- Use classic desktop Winamp 5.x with a compatible output plugin. Audio
  formats depend on its installed decoders. No online streams are downloaded.

## Mixer

- Volume and live fader are both 0–100 percent. They combine multiplicatively:
  80 percent volume times 50 percent fader gives 40 percent effective volume.
  Both govern Winamp only; neither changes the system or JAWS volume.
- Tab to a slider. Left/Right arrows adjust one percent, Page Up/Down adjust
  ten percent, Home/End selects its minimum/maximum.
- Fade in/out changes the live fader smoothly over three seconds.
- Control+M mutes/unmutes Winamp. Volume down/up buttons change five percent.
- Playback position is a separate 0–100 percent slider. Home seeks to start;
  End seeks to the end (may start the next item). Back/forward buttons seek
  ten seconds. Seeking depends on the format and Winamp's reported duration.

## Separate JAWS audio (important)

This is device-based isolation, not automatic per-process filtering. Two
separate Windows playback endpoints are needed to keep screen reader speech
out of captured audio. A physical USB headset plus speakers works; a separately
configured virtual device is another possibility.

1. Connect both playback devices and ensure they work.
2. In JAWS press JAWS key+J, choose Utilities, Sound Cards, then your headset.
   Verify speech is audible. Some versions also offer JAWS key+Space, V, C.
   Do not disconnect the speech device while configuring this.
3. In Winamp press Control+P, choose Plug-ins > Output, select DirectSound
   Output, choose Configure, then select the other device on the Device tab.
   Restart playback if required. Winamp's exact labels vary by version.
4. In the studio, tab to Refresh recording devices; activate it. Tab to
   Recording audio output device and select the endpoint that Winamp uses.
5. Perform a 15-second test recording: play a clip, navigate with JAWS, then
   stop. Listen to the WAV and verify the speech is absent before a live show.
   Everything else sent to the captured endpoint will also be recorded.
6. NVDA users can choose a different output in NVDA's Audio or synthesizer
   settings, depending on the installed version. The studio also includes an
   accessible routing help dialog and a Windows sound mixer shortcut.

## Recording and export

- Select your output loopback endpoint. F9 starts recording after confirmation.
- Wait for Recording status to say Recording, then start playback.
- F11 pauses or resumes recording; paused audio is excluded.
- F10 stops and finalizes a timestamped PCM WAV under
  %LOCALAPPDATA%\BigJordyTV Soundboard Studio\Recordings.
- Control+E exports the last recording as WAV, MP3 (192 kbps) or FLAC.
  MP3/FLAC need an FFmpeg build with the appropriate encoders. The WAV master
  remains unchanged. Choose previous recording lets you export prior WAVs.
- Record only audio you are permitted to record. The capture is local; the
  program does not broadcast, upload, or distribute recordings.
- Silent periods and capture behavior can vary by Windows driver. If a capture
  device fails or drops samples, the app reports that a partial WAV was saved
  if samples were written. Do a test before relying on a live recording.

## Accessibility shortcuts

| Key | Action |
| --- | --- |
| Ctrl+I | Import audio files |
| F5 | Play selected file |
| F6 | Play or pause |
| F7 | Stop playback |
| Ctrl+Left | Previous file |
| Ctrl+Right | Quick next file |
| Ctrl+1 to Ctrl+9 | Play corresponding soundboard slot |
| Ctrl+M | Mute or unmute |
| F9 | Start recording |
| F10 | Stop recording |
| F11 | Pause or resume recording |
| Ctrl+E | Export recording |
| F12 | Focus and read studio status |
| Ctrl+Shift+S | Save M3U8 playlist |

Native buttons, list boxes, sliders, menus and readable status fields are
intended to work with JAWS and NVDA. The UI does not use speech synthesis
of its own or custom unlabeled controls. Tab/Shift+Tab move focus. The
read-only status fields can be focused to review progress without constantly
interrupting screen reader speech. Actual Windows/JAWS/NVDA hardware testing
is still required; the development environment was Linux.

## Developer checks

Run `python -m unittest discover -s tests -v` in this folder. On Windows,
also test Winamp playback, every shortcut, per-device routing, record
pause/resume, export, and screen reader name/value reporting. The
portable unit tests cannot validate Windows IPC, WASAPI hardware, or JAWS.

Implementation references:
- Winamp compatible public IPC API header:
  https://github.com/hugovk/winamp/blob/master/wa_ipc.h
- PyAudioWPatch WASAPI loopback examples:
  https://github.com/s0d3s/PyAudioWPatch
- Winamp output preferences:
  https://support.winamp.com/winamp-desktop-player-for-windows
- JAWS device routing:
  https://jfw.groups.io/g/main/topic/jaws_audio_output_device/105521462
