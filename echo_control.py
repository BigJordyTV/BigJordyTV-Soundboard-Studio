"""A shared-memory control bridge to our Winamp DSP plug-in."""

import ctypes
import mmap
import struct

MAP_NAME = r"Local\BigJordyTVStudioEcho_v1"


def pack_settings(enabled, wet, delay, feedback):
    clip = lambda x, a, b: max(a, min(b, int(x)))
    return (
        int(bool(enabled))
        | (clip(wet, 0, 100) << 1)
        | (clip(delay, 50, 1000) << 8)
        | (clip(feedback, 0, 80) << 18)
    )


class EchoControl:
    def __init__(self):
        self.map = mmap.mmap(-1, 12, tagname=MAP_NAME)
        self.word = ctypes.c_long.from_buffer(self.map, 0)
        self.exchange = ctypes.windll.kernel32.InterlockedExchange
        self.exchange.argtypes = [ctypes.POINTER(ctypes.c_long), ctypes.c_long]
        self.exchange.restype = ctypes.c_long
        self.kernel = ctypes.windll.kernel32
        self.kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        self.kernel.OpenProcess.restype = ctypes.c_void_p
        self.kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.kernel.WaitForSingleObject.restype = ctypes.c_ulong
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]

    def update(self, enabled, wet, delay, feedback):
        self.exchange(ctypes.byref(self.word), pack_settings(enabled, wet, delay, feedback))

    def status(self):
        _, pid, state = struct.unpack_from("<III", self.map)
        if not pid or not state:
            return 0
        # If Winamp crashed, stale shared memory must not show a connected plug-in.
        handle = self.kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return 0
        try:
            return state if self.kernel.WaitForSingleObject(handle, 0) == 258 else 0
        finally:
            self.kernel.CloseHandle(handle)

    def close(self):
        self.update(False, 0, 280, 0)
        del self.word
        self.map.close()
