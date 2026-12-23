#!/usr/bin/env python3
"""Is the NPU of the Orange Pi (Allwinner A733) usable? Only reads, changes nothing.

Usage on the Orange Pi: python3 npu_check.py
The names below come from Vivante/Allwinner software for related boards. They are
hints: a missing one does not prove that there is no driver under another name.
"""
import glob
import os
import platform
import shutil
from pathlib import Path


def text(path):
    try:
        return Path(path).read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def main():
    print("board: ", text("/proc/device-tree/model") or "unknown")
    print("chip:  ", text("/proc/device-tree/compatible") or "unknown")
    print("kernel:", platform.release())
    nodes = [n for n in ("/dev/vipcore", "/dev/galcore") if os.path.exists(n)]
    for node in nodes:
        access = "accessible" if os.access(node, os.R_OK | os.W_OK) else "no permission for this user"
        print(f"device: {node} ({access})")
    modules = [line.split()[0] for line in text("/proc/modules").splitlines()
               if any(word in line.split()[0].lower() for word in ("vip", "galcore", "npu"))]
    print("modules:", ", ".join(modules) or "none loaded (may be built into the kernel)")
    tree = [p for p in glob.glob("/proc/device-tree/**/*npu*", recursive=True) if os.path.isdir(p)]
    for path in tree[:4]:
        print("device tree:", path, text(path + "/status") or "(no status)")
    libraries = sorted({p for folder in ("/usr/lib", "/usr/local/lib", "/lib")
                        for name in ("libVIP*", "libviplite*", "libNBGlinker*", "libawnn*", "libOpenVX*")
                        for p in glob.glob(f"{folder}/**/{name}", recursive=True)})
    print("libraries:", ", ".join(libraries) or "none found")
    print("test program vpm_run:", shutil.which("vpm_run") or "not found")
    if nodes and libraries:
        print("=> Driver and libraries are there. Next: run a test model.")
    elif nodes:
        print("=> The driver is there, the libraries are missing.")
    else:
        print("=> No known NPU driver found in this system image.")


if __name__ == "__main__":
    main()
