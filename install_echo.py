"""Install the matching Winamp DSP DLL, with an explicit confirmation."""

import struct
from pathlib import Path
import shutil
from studio_core import locate_winamp, Winamp


def architecture(exe):
    with open(exe, "rb") as fp:
        if fp.read(2) != b"MZ":
            raise ValueError("Not a valid Windows executable.")
        fp.seek(0x3C)
        offset = struct.unpack("<I", fp.read(4))[0]
        fp.seek(offset)
        if fp.read(4) != b"PE\0\0":
            raise ValueError("Not a supported PE executable.")
        machine = struct.unpack("<H", fp.read(2))[0]
    arch = {0x14C: "x86", 0x8664: "x64"}.get(machine)
    if not arch:
        raise ValueError("Winamp architecture is not x86 or x64.")
    return arch


def main():
    if Winamp().connected():
        raise RuntimeError("Close Winamp, then run this installer again.")
    exe = locate_winamp()
    if not exe:
        exe = input("Enter the full path to installed winamp.exe: ").strip().strip('"')
    path = Path(exe)
    if path.name.lower() != "winamp.exe" or not path.is_file():
        raise ValueError("Could not find installed Winamp.")
    arch = architecture(path)
    root = Path(__file__).resolve().parent
    dll = root / "dsp" / "bin" / arch / "dsp_jordy_echo.dll"
    if not dll.is_file():
        raise FileNotFoundError(
            f"DSP DLL unavailable. Run Build Echo Plug-in.bat {arch} or use a compiled release."
        )
    if architecture(dll) != arch:
        raise ValueError("DSP DLL architecture mismatch.")
    plugins = path.parent / "Plugins"
    if not plugins.is_dir():
        candidate = input("Enter the Winamp plug-ins folder: ").strip().strip('"')
        plugins = Path(candidate)
        if not plugins.is_dir():
            raise ValueError("Plug-in directory not found.")
    destination = plugins / dll.name
    print(f"Install the BigJordyTV Echo DSP into {destination}?")
    if input("Type YES to continue: ").strip() != "YES":
        return
    if destination.exists():
        print("A previous BigJordyTV Echo DSP exists. It will be replaced.")
        if input("Type YES to replace: ").strip() != "YES":
            return
    shutil.copyfile(dll, destination)
    print(
        "Echo installed. Reopen Winamp, press Control+P, choose Plug-ins > DSP/Effect, and select BigJordyTV Live Echo."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Could not install echo: " + str(e))
        print(
            "If permission was denied, run the installer as administrator, then reopen Winamp normally."
        )
        raise SystemExit(1)
