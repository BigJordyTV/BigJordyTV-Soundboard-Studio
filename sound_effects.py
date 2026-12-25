"""Catalog, verified local cache and independent WASAPI soundboard playback."""

from __future__ import annotations
import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import tempfile
import threading
import urllib.request
from urllib.parse import urlparse
from studio_core import APP_DIR

RESOURCE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = RESOURCE_DIR / "effect_catalog.json"
CACHE = APP_DIR / "Sound Effects"
BUNDLED = RESOURCE_DIR / "effects"
MIME_SUFFIXES = {".ogg", ".wav", ".mp3", ".flac"}
ALLOWED_HOST = "raw.githubusercontent.com"


def catalog():
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return data["sounds"]


def blob_hash(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def safe_component(value):
    return re.sub(r"[^a-zA-Z0-9_. -]+", "_", value).strip(". ")[:90] or "sound"


def effect_path(entry, root=CACHE):
    filename = Path(entry["filename"])
    return (
        root
        / safe_component(entry["category"])
        / (safe_component(filename.stem) + "-" + entry["sha"][:10] + filename.suffix.lower())
    )


def validate_bytes(entry, raw):
    if len(raw) != entry["size"] or blob_hash(raw) != entry["sha"]:
        raise ValueError("Audio file does not match the catalog checksum.")
    suffix = Path(entry["filename"]).suffix.lower()
    ok = (
        (suffix == ".ogg" and raw.startswith(b"OggS"))
        or (suffix == ".flac" and raw.startswith(b"fLaC"))
        or (suffix == ".wav" and raw.startswith(b"RIFF") and raw[8:12] == b"WAVE")
        or (
            suffix == ".mp3"
            and (raw.startswith(b"ID3") or (len(raw) > 2 and raw[0] == 255 and raw[1] & 224 == 224))
        )
    )
    if not ok:
        raise ValueError("Downloaded file has an unexpected audio signature.")


def valid_local(entry, path):
    try:
        if not path.is_file() or path.stat().st_size != entry["size"]:
            return False
        validate_bytes(entry, path.read_bytes())
        return True
    except (OSError, ValueError):
        return False


def installed(entry):
    for root in (CACHE, BUNDLED):
        path = effect_path(entry, root)
        if valid_local(entry, path):
            return path
    return None


def get_effect(entry, root=CACHE):
    path = effect_path(entry, root)
    if valid_local(entry, path):
        return path
    bundled = effect_path(entry, BUNDLED)
    if bundled != path and valid_local(entry, bundled):
        return bundled
    url = urlparse(entry["url"])
    if (
        url.scheme != "https"
        or url.hostname != ALLOWED_HOST
        or not 0 < entry["size"] <= 32 * 1024 * 1024
        or Path(entry["filename"]).suffix.lower() not in MIME_SUFFIXES
        or not re.fullmatch(r"[0-9a-f]{40}", entry["sha"])
    ):
        raise ValueError("Untrusted effect catalog entry.")
    request = urllib.request.Request(
        entry["url"], headers={"User-Agent": "BigJordyTV-Soundboard-Studio/1.1"}
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        final = urlparse(response.geturl())
        if final.scheme != "https" or final.hostname != ALLOWED_HOST:
            raise ValueError("Unexpected audio host.")
        raw = response.read(entry["size"] + 1)
    validate_bytes(entry, raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return path


def install_library(progress=lambda done, total, ok: None, root=CACHE):
    entries = catalog()
    success = 0
    failures = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(get_effect, e, root): e for e in entries}
        for count, task in enumerate(as_completed(futures), 1):
            try:
                task.result()
                success += 1
            except Exception as exc:
                failures.append(f"{futures[task]['name']}: {exc}")
            if count % 10 == 0 or count == len(entries):
                progress(count, len(entries), success)
    return success, failures


def list_installed():
    return [(e, str(path)) for e in catalog() if (path := installed(e)) is not None]


def match_output(p, pa, recording):
    chosen = p.get_device_info_by_index(int(recording["index"]))
    if not chosen.get("isLoopbackDevice") or chosen["name"] != recording["name"]:
        raise RuntimeError("Audio devices changed. Refresh recording devices.")
    wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
    for i in range(p.get_device_count()):
        d = p.get_device_info_by_index(i)
        if d.get("hostApi") != wasapi["index"] or d.get("maxOutputChannels", 0) <= 0:
            continue
        try:
            if p.get_wasapi_loopback_analogue_by_index(i)["index"] == chosen["index"]:
                return d
        except (OSError, LookupError):
            continue
    raise RuntimeError(
        "No output device matches the chosen recording device. Select another audio output; no fallback to your JAWS device was made."
    )


class EffectsPlayer:
    """A single cue deck independent of Winamp. Plays on the recorded endpoint."""

    def __init__(self):
        self.thread = None
        self.cancel = threading.Event()
        self.volume = 65
        self.events = queue.Queue()
        self.serial = 0
        self.play_lock = threading.Lock()

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def stop(self):
        self.cancel.set()

    def play(self, path, device):
        self.stop()
        self.cancel = threading.Event()
        self.serial += 1
        serial = self.serial
        token = self.cancel
        self.thread = threading.Thread(
            target=self._play, args=(str(path), dict(device), token, serial), daemon=True
        )
        self.thread.start()

    def _play(self, path, recording, token, serial):
        p = stream = None
        acquired = False
        try:
            if token.is_set():
                return
            # Every actual output stream is serialized, including rapid cue
            # replacement while an earlier audio driver is still stopping.
            acquired = self.play_lock.acquire(timeout=2)
            if not acquired:
                raise RuntimeError("Previous cue is still stopping. Try again.")
            if token.is_set():
                return
            import pyaudiowpatch as pa
            import miniaudio

            p = pa.PyAudio()
            target = match_output(p, pa, recording)
            sr = int(target["defaultSampleRate"])
            channels = min(2, int(target["maxOutputChannels"]))
            sound = miniaudio.decode_file(
                path,
                output_format=miniaudio.SampleFormat.SIGNED16,
                nchannels=channels,
                sample_rate=sr,
            )
            if token.is_set():
                return
            stream = p.open(
                format=pa.paInt16,
                channels=channels,
                rate=sr,
                output=True,
                output_device_index=int(target["index"]),
                frames_per_buffer=512,
            )
            self.events.put((serial, "playing", Path(path).stem))
            samples = sound.samples
            step = 512 * channels
            for offset in range(0, len(samples), step):
                if token.is_set():
                    break
                volume = max(0, min(100, self.volume)) / 100
                block = array(
                    "h", (round(sample * volume) for sample in samples[offset : offset + step])
                )
                stream.write(block.tobytes(), exception_on_underflow=False)
        except Exception as exc:
            self.events.put((serial, "error", str(exc)))
        finally:
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass
            if p:
                try:
                    p.terminate()
                except Exception:
                    pass
            if acquired:
                self.play_lock.release()
            self.events.put((serial, "done", None))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Install the CC0 and original sound-effects library."
    )
    parser.add_argument("--install", action="store_true")
    parser.add_argument(
        "--bundle", action="store_true", help="Download into the distributable effects folder."
    )
    args = parser.parse_args()
    if args.install or args.bundle:
        count, failed = install_library(
            lambda done, total, ok: print(f"{done}/{total} checked; {ok} verified.", flush=True),
            BUNDLED if args.bundle else CACHE,
        )
        print(f"Sound effects available: {count} of {len(catalog())}.")
        if failed:
            print(
                "Some files could not be retrieved: "
                + str(len(failed))
                + "; first example: "
                + failed[0]
            )
        raise SystemExit(0 if count == len(catalog()) and not failed else 1)
