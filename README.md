# BigJordyTV Soundboard Studio — version 1.1.2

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
   The source ZIP is a Python-based Windows package, not a prebuilt EXE.

## Audio playback

- Control+I opens a multi-file picker. Add as many local clips as needed;
  the queue keeps the selected order and saves local path references.
- Open Winamp with the button. Choose its installed executable if needed.
- Load Winamp queue (will ask before replacing a nonempty Winamp playlist).
  This stops playback and replaces the in-memory playlist, not audio files.
  Save an existing Winamp playlist in Winamp first if you want to keep it.
- Select an item and press F5 to play. Control+1 through Control+9 play slots
  one through nine. Enter or double-click on the queue also plays the selected item.
- F6 plays or pauses, F7 stops, Control+Right plays the quick next file,
  Control+Left plays the previous file. The Next file button plays the
  next item immediately, including when the current track is stopped.
- Move selected clips up/down, remove entries without deleting media, or
  save the queue as a Winamp M3U8 playlist.
- If you change the queue, use Load Winamp queue to apply changes or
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

## Live echo

- F8 or Live echo toggles between the live effect and exact bypass.
- Strength 0–100%, delay 50–1,000 ms, and feedback 0–80% can be changed during playback.
- The effect processes Winamp's 16-bit PCM and is included in recordings of
  that endpoint. It does not affect JAWS. Other PCM formats bypass the DSP.
- Close Winamp. Run Install Echo Plug-in.bat. If no compiled DLL is present,
  run Build Echo Plug-in.bat x86 (classic Winamp) or x64 (64-bit Winamp)
  with Visual Studio C++ Build Tools installed, then run the installer.
- The installer detects the installed Winamp executable architecture.
- Open Winamp; Control+P, Plug-ins > DSP/Effect, select BigJordyTV Live Echo.
  If the plugin was not selected, the studio explicitly reports that status.
- Winamp normally allows only one DSP/Effect plug-in active at a time. A
  separate broadcasting DSP may conflict. Windows endpoint recording does
  not require a separate broadcasting DSP.
- The portable echo engine passed an impulse, channel isolation, feedback,
  bypass, format rejection and settings test. Loading/installing its DLL
  and JAWS operation must be tested on Windows.

## Sound effects library

- Press Control+L for the modeless searchable library. Filter by category
  and search by name, select an effect and press Enter or Play sound.
- There are **601 catalog entries**, 598 unique-hash, openly licensed CC0
  effects and 3 original generated effect cues included in the source.
  Crowds, applause, reactions, bells, vehicle horns, laughter, comedy,
  alarms, footsteps, impacts, buttons, digital effects, props and more.
- The three bundled effects are available immediately; choose Install sounds to retrieve the remaining files, or run Install Sound Library.bat.
  Downloaded audio is cached locally and works offline after installation.
  Exact byte sizes and Git blob SHA-1 checksums are verified. A failed download
  is labeled not installed, and the actual installed count is shown.
- All effects use the recording endpoint selected on the main window.
  The cue deck mixes through Windows alongside Winamp, and is captured by
  recording that same endpoint. It does not interrupt Winamp's current track.
  Select the media/recording device, not the JAWS speech device.
- The independent sound effect volume slider affects the cue deck only.
  Control+K stops the current cue. Playing another cue replaces it.
  Escape or Close returns focus to the control that opened the library.
- For echo on a given sound cue, Add to Winamp queue and play it
  through Winamp. The independent overlay cue deck is dry.
- Catalog source and per-file credits are in effect_catalog.json. The CC0
  archives are curated from Kenney (https://kenney.nl/assets), OpenGameArt
  and Freesound/ SoundMonster. The mirrored file locations and blob hashes
  were checked using GitHub directory metadata. Original cues were generated
  with Sound, then separated at quiet gaps and checked for decoding and levels.
  They have not been aurally auditioned in this environment.
- See https://github.com/Mcamento8/open-game-sfx-index/blob/main/SOURCES.md
  and https://github.com/jonjonsson/SoundMonster#full-list-of-sounds.
  Package includes sound effects only, not music collections.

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
4. In the studio, tab to Refresh devices; activate it. Tab to
   Recording device and select the endpoint that Winamp uses. A new or missing
   device selection is left blank until you explicitly choose an endpoint.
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
  remains unchanged. Choose recording lets you export prior WAVs.
- Record only audio you are permitted to record. The capture is local; the
  program does not broadcast, upload, or distribute recordings.
- Silent periods and capture behavior can vary by Windows driver. If a capture
  device fails or drops samples, the app reports that a partial WAV was saved
  if samples were written. Do a test before relying on a live recording.

## Reading text

Press Control+T or choose **Reading text** to open a separate, modeless
plain-text editing window. The studio continues playing and recording while
you use it. Paste or type a script using the normal edit commands, including
Control+V, Control+A, Control+Home/End, arrow keys and Enter for new lines.
JAWS and NVDA can read the native multi-line edit control; the studio does not
synthesize speech. The field accepts up to 1,000,000 characters, comfortably
accommodating 1,500 words and much longer scripts.

- **Word count** or F12 reports the number of whitespace-delimited words.
- **Clear text** asks for confirmation before clearing.
- Escape or **Back to studio** returns to the previous main-window control.
  Reopening the reader keeps the text and editing position until you exit
  the studio. The contents are not automatically saved or uploaded.
- F5–F11 retain their playback, echo and recording actions while you read.
  Standard text editing shortcuts, including Control+Left/Right, remain
  available in the reading field.

## Accessibility shortcuts

| Key | Action |
| --- | --- |
| Ctrl+I | Import audio files |
| Ctrl+T | Open Reading text |
| F5 | Play selected file |
| F6 | Play or pause |
| F7 | Stop playback |
| Ctrl+Left | Previous file |
| Ctrl+Right | Next file |
| Ctrl+1 to Ctrl+9 | Play corresponding soundboard slot |
| Ctrl+M | Mute or unmute |
| F8 | Toggle Winamp echo |
| Ctrl+L | Open sound effects library |
| Ctrl+K | Stop sound effect |
| F9 | Start recording |
| F10 | Stop recording |
| F11 | Pause or resume recording |
| Ctrl+E | Export recording |
| F12 | Focus and read studio status |
| Ctrl+Shift+S | Save M3U8 playlist |

Version 1.1.2 retains and extends the simplified visible control labels and matching accessible names.
Native button, slider, check box, list, and choice roles are not spelled out
in labels; your screen reader supplies the role and state. Sliders include
their unit in the name. F12 reads the studio status; moving Echo delay
updates that status with the exact value in milliseconds. Timer-driven
status and control updates are suppressed when unchanged. A position
slider stays still while you are adjusting it; Tab away to resume tracking.
The library has visible captions for Search sounds, Category, Sound results,
Effect volume, and Library status. Search preserves the selected result
when possible; Play sound and Add to Winamp queue are disabled for missing
files. Open the library with Ctrl+L, Tab through controls, use arrow keys
in Sound results, Enter to play, Ctrl+K to stop, and Escape to return. In the library, F12 focuses Library status.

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
The Windows workflow also runs native wx control smoke tests for labels,
range, tab order, state, library search and long reading text, with audio hardware mocked.
Actual JAWS and NVDA announcements, audio routing and playback still require
a Windows user test.

Implementation references:
- Winamp compatible public IPC API header:
  https://github.com/hugovk/winamp/blob/master/wa_ipc.h
- PyAudioWPatch WASAPI loopback examples:
  https://github.com/s0d3s/PyAudioWPatch
- Winamp output preferences:
  https://support.winamp.com/winamp-desktop-player-for-windows
- JAWS device routing:
  https://jfw.groups.io/g/main/topic/jaws_audio_output_device/105521462
