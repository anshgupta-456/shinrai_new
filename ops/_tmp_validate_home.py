import os
import stat
import sys

raw = sys.argv[1]
print("raw", raw, flush=True)
if os.name == "nt" and len(raw) >= 3 and raw[0] == "/" and raw[2] == "/" and raw[1].isalpha():
    raw = f"{raw[1].upper()}:{raw[2:].replace('/', os.sep)}"
raw = os.path.abspath(os.path.expanduser(raw))
raw = os.path.normpath(raw)
print("norm", raw, "abs", os.path.isabs(raw), flush=True)
drive, tail = os.path.splitdrive(raw)
current = drive + os.sep
rest = tail.lstrip("\\/")
print("drive", drive, "rest", rest, flush=True)
for component in [p for p in rest.replace("\\", "/").split("/") if p]:
    current = os.path.join(current, component)
    print("comp", current, flush=True)
    try:
        info = os.lstat(current)
        print(" lstat ok", flush=True)
    except FileNotFoundError:
        print(" mkdir", current, flush=True)
        os.mkdir(current, 0o700)
        info = os.lstat(current)
    if not stat.S_ISDIR(info.st_mode):
        raise SystemExit("not dir")
print("DONE", flush=True)
