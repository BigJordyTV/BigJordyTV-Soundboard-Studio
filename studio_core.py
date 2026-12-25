"""Audio studio core. Winamp control is Windows-only; utilities are portable."""

from __future__ import annotations
from dataclasses import dataclass
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave

VERSION = "1.1.2"
AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".flac",
    ".ogg",
    ".opus",
    ".m4a",
    ".aac",
    ".wma",
    ".aiff",
    ".aif",
    ".mp2",
}
APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BigJordyTV Soundboard Studio"
RECORDINGS = APP_DIR / "Recordings"
SETTINGS = APP_DIR / "settings.json"


def clamp(value, low=0, high=100):
    return max(low, min(high, value))


def gain(volume, fader, muted=False):
    return 0 if muted else round(255 * clamp(volume) * clamp(fader) / 10000)


def seek_ms(percent, duration):
    if duration <= 0:
        raise ValueError("This track has no known duration.")
    return round(clamp(percent) * duration / 100)


def clock(ms):
    seconds = max(0, int(ms) // 1000)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def add_paths(current, paths):
    """Preserve order and permit intentionally repeated clips."""
    result = list(current)
    for item in paths:
        path = Path(item).expanduser().resolve()
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS:
            result.append(str(path))
    return result


def move_item(items, index, direction):
    result = list(items)
    target = index + direction
    if 0 <= index < len(result) and 0 <= target < len(result):
        result[index], result[target] = result[target], result[index]
        return result, target
    return result, index


def atomic_text(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            fp.write(value)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def save_queue(path, tracks):
    atomic_text(path, "#EXTM3U\n" + "\n".join(tracks) + "\n")


def load_state(path=SETTINGS):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return data
    except (OSError, ValueError):
        return {}


def save_state(data, path=SETTINGS):
    atomic_text(path, json.dumps(data, ensure_ascii=False, indent=2))


@dataclass
class PendingQueue:
    """Track an asynchronous Winamp queue load and its optional autoplay."""

    tracks: list[str]
    play_index: int | None
    deadline: float
    handle: int


class WinampError(RuntimeError):
    pass


class CopyData(C.Structure):
    _fields_ = [("dwData", C.c_size_t), ("cbData", W.DWORD), ("lpData", C.c_void_p)]


class Winamp:
    WM_IPC = 0x0400
    WM_COMMAND = 0x0111
    WM_COPYDATA = 0x004A

    def __init__(self):
        if os.name != "nt":
            raise WinampError("Winamp control is available on Windows only.")
        self.user = C.WinDLL("user32", use_last_error=True)
        self.user.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
        self.user.FindWindowW.restype = W.HWND
        self.user.SendMessageTimeoutW.argtypes = [
            W.HWND,
            W.UINT,
            C.c_size_t,
            C.c_ssize_t,
            W.UINT,
            W.UINT,
            C.POINTER(C.c_size_t),
        ]
        self.user.SendMessageTimeoutW.restype = C.c_ssize_t

    def handle(self):
        return self.user.FindWindowW("Winamp v1.x", None)

    def connected(self):
        return bool(self.handle())

    def send(self, msg, wparam=0, lparam=0):
        handle = self.handle()
        if not handle:
            raise WinampError("Open Winamp first, then try again.")
        result = C.c_size_t()
        if not self.user.SendMessageTimeoutW(handle, msg, wparam, lparam, 2, 500, C.byref(result)):
            raise WinampError(
                "Winamp did not respond. Open it at the same permission level as this studio."
            )
        return C.c_ssize_t(result.value).value

    def ipc(self, command, value=0):
        return self.send(self.WM_IPC, value, command)

    def command(self, value):
        return self.send(self.WM_COMMAND, value, 0)

    def enqueue(self, path):
        # Version 5 Unicode WM_COPYDATA enclosure, including the terminating NUL.
        data = C.create_unicode_buffer(str(path))
        packet = CopyData(1100, C.sizeof(data), C.addressof(data))
        self.send(self.WM_COPYDATA, 0, C.addressof(packet))

    def count(self):
        return self.ipc(124)

    def replace_queue(self, paths):
        if not paths:
            raise WinampError("Add at least one audio file.")
        missing = [p for p in paths if not Path(p).is_file()]
        if missing:
            raise WinampError("Missing file: " + missing[0])
        # Called only after the caller has confirmed replacing an existing playlist.
        # One M3U8 avoids sending thousands of separate messages; unicode file names are retained.
        APP_DIR.mkdir(parents=True, exist_ok=True)
        playlist = APP_DIR / "studio-queue.m3u8"
        save_queue(playlist, paths)
        self.command(40047)
        self.ipc(101)
        self.enqueue(playlist)
        # Winamp may resolve an enqueued playlist asynchronously. The UI checks count before playing.

    def play_index(self, index):
        if not 0 <= index < self.count():
            raise WinampError("The selected file is not in Winamp's playlist. Reload the queue.")
        self.ipc(121, index)
        self.ipc(102)

    def volume(self, level):
        self.ipc(122, int(clamp(level, 0, 255)))

    def status(self):
        state = self.ipc(104)
        index = self.ipc(125)
        pos = self.ipc(105, 0) if state in (1, 3) else -1
        length = self.ipc(105, 2) if state in (1, 3) else -1
        return state, index, pos, length

    def seek(self, percent, duration):
        # 100% means end-of-file and may move to the next track.
        result = self.ipc(106, seek_ms(percent, duration))
        if result < 0:
            raise WinampError("Winamp cannot seek in this track.")


def locate_winamp():
    candidates = []
    for root in (
        os.getenv("ProgramFiles(x86)"),
        os.getenv("ProgramFiles"),
        os.getenv("LOCALAPPDATA"),
    ):
        if root:
            candidates.extend(
                [
                    Path(root) / "Winamp" / "winamp.exe",
                    Path(root) / "Programs" / "Winamp" / "winamp.exe",
                ]
            )
    if os.name == "nt":
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for access in (0, winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(
                        hive,
                        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\winamp.exe",
                        0,
                        winreg.KEY_READ | access,
                    ) as key:
                        candidates.insert(0, Path(winreg.QueryValue(key, None).strip('"')))
                except OSError:
                    pass
    return next((str(p) for p in candidates if p.is_file()), None)


def matching_device_index(devices, name):
    """Restore only an unambiguous, previously selected endpoint."""
    if not name:
        return -1
    matches = [i for i, device in enumerate(devices) if device["name"] == name]
    return matches[0] if len(matches) == 1 else -1


def list_inputs():
    import pyaudiowpatch as pa

    with pa.PyAudio() as p:
        devices = [dict(d) for d in p.get_loopback_device_info_generator()]
        try:
            default_index = p.get_default_wasapi_loopback()["index"]
            devices.sort(key=lambda d: d["index"] != default_index)
        except (OSError, LookupError):
            pass
        return devices


class Recorder:
    """Capture a selected WASAPI loopback endpoint to a local PCM WAV.

    Callback never blocks on disk IO. A bounded buffer prevents runaway memory.
    All actual recording begins only after the explicit Start action.
    """

    def __init__(self):
        self.thread = None
        self.stop_event = threading.Event()
        self.ready = threading.Event()
        self.pause_event = threading.Event()
        self.events = queue.Queue()
        self.path = None
        self.frames = 0
        self.rate = 0
        self.error = None

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    @property
    def busy(self):
        # A completed worker may still have a result waiting for the UI.
        return self.active or not self.events.empty()

    def start(self, device):
        if self.busy:
            raise RuntimeError("A recording is active or its result is still being finalized.")
        RECORDINGS.mkdir(parents=True, exist_ok=True)
        self.path = RECORDINGS / (
            time.strftime("%Y-%m-%d_%H-%M-%S") + "_" + uuid.uuid4().hex[:8] + ".wav"
        )
        self.stop_event.clear()
        self.ready.clear()
        self.pause_event.clear()
        self.frames, self.rate, self.error = 0, 0, None
        self.thread = threading.Thread(target=self._capture, args=(dict(device),), daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _capture(self, device):
        stream = None
        p = None
        writer = None
        buffers = queue.Queue(maxsize=256)
        overflow = threading.Event()
        try:
            import pyaudiowpatch as pa

            p = pa.PyAudio()
            actual = p.get_device_info_by_index(int(device["index"]))
            if not actual.get("isLoopbackDevice") or actual["name"] != device["name"]:
                raise RuntimeError(
                    "Audio devices changed. Refresh recording devices and try again."
                )
            channels = int(actual["maxInputChannels"])
            self.rate = int(actual["defaultSampleRate"])
            writer = wave.open(str(self.path), "wb")
            writer.setnchannels(channels)
            writer.setsampwidth(2)
            writer.setframerate(self.rate)

            def callback(data, frame_count, time_info, status):
                if self.stop_event.is_set():
                    return (None, pa.paComplete)
                if not self.pause_event.is_set():
                    if status:
                        overflow.set()
                    try:
                        buffers.put_nowait(data)
                    except queue.Full:
                        overflow.set()
                return (None, pa.paContinue)

            stream = p.open(
                format=pa.paInt16,
                channels=channels,
                rate=self.rate,
                input=True,
                input_device_index=int(actual["index"]),
                frames_per_buffer=1024,
                stream_callback=callback,
                start=False,
            )
            stream.start_stream()
            self.ready.set()
            self.events.put(("started", str(self.path)))
            while not self.stop_event.is_set():
                try:
                    block = buffers.get(timeout=0.1)
                except queue.Empty:
                    if not stream.is_active():
                        raise RuntimeError("The recording device stopped unexpectedly.")
                    continue
                writer.writeframesraw(block)
                self.frames += len(block) // (2 * channels)
                if overflow.is_set():
                    raise RuntimeError(
                        "Audio capture reported dropped samples; a partial recording will be saved."
                    )
        except Exception as exc:
            self.error = str(exc)
        finally:
            if stream is not None:
                try:
                    if stream.is_active():
                        stream.stop_stream()
                    stream.close()
                except Exception as exc:
                    self.error = self.error or str(exc)
            if writer is not None:
                try:
                    while True:
                        try:
                            block = buffers.get_nowait()
                        except queue.Empty:
                            break
                        writer.writeframesraw(block)
                        self.frames += len(block) // (2 * channels)
                    writer.close()
                except Exception as exc:
                    self.error = self.error or str(exc)
            if p is not None:
                try:
                    p.terminate()
                except Exception as exc:
                    self.error = self.error or str(exc)
            if not self.frames:
                self.error = (
                    self.error
                    or "No audio samples were captured. Play audio on the selected device and try again."
                )
                try:
                    self.path.unlink(missing_ok=True)
                except OSError:
                    pass
            self.events.put(("finished", str(self.path) if self.frames else None))


def ffmpeg_executable():
    local = Path(__file__).resolve().parent / "ffmpeg.exe"
    return str(local) if local.is_file() else shutil.which("ffmpeg")


def export_recording(source, target, ffmpeg=None):
    """Export atomically, leaving the master WAV untouched if anything fails."""
    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve():
        raise ValueError("Choose a different filename from the untouched master.")
    if target.suffix.lower() not in {".wav", ".mp3", ".flac"}:
        raise ValueError("Choose WAV, MP3 or FLAC.")
    with wave.open(str(source), "rb") as f:
        if not f.getnframes():
            raise ValueError("The recording is empty.")
    fd, temp_name = tempfile.mkstemp(dir=target.parent, suffix=target.suffix)
    os.close(fd)
    temp = Path(temp_name)
    try:
        if target.suffix.lower() == ".wav":
            shutil.copyfile(source, temp)
        else:
            executable = ffmpeg or ffmpeg_executable()
            if not executable:
                raise RuntimeError(
                    "FFmpeg is required for MP3 or FLAC export. WAV export needs no FFmpeg."
                )
            options = (
                ["-codec:a", "libmp3lame", "-b:a", "192k"]
                if target.suffix.lower() == ".mp3"
                else ["-codec:a", "flac"]
            )
            result = subprocess.run(
                [
                    executable,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-y",
                    "-i",
                    str(source),
                    *options,
                    str(temp),
                ],
                capture_output=True,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode or not temp.stat().st_size:
                raise RuntimeError(
                    "Export failed: " + (result.stderr.strip() or "FFmpeg returned no output.")
                )
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
