"""Check a built simulator app, e.g. python3 tests/ios-simulator-api.py /path/to/Tavomi.app."""

import argparse
import plistlib
from pathlib import Path

parser = argparse.ArgumentParser(description="Check the API origin packaged by Xcode.")
parser.add_argument("app", type=Path)
parser.add_argument("--expected", default="http://127.0.0.1:8765")
args = parser.parse_args()
with (args.app / "Info.plist").open("rb") as file:
    info = plistlib.load(file)
if info.get("CFBundleIdentifier") != "com.tavomi" or info.get("DTPlatformName") != "iphonesimulator":
    raise SystemExit("Expected a Tavomi simulator build.")
if info.get("TavomiAPIOrigin") != args.expected:
    raise SystemExit("Tavomi's packaged simulator API origin does not match the expected URL.")
print("Simulator API origin verified.")
