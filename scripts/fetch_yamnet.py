"""Downloads files and refuses any whose SHA-256 differs from the pinned digest (build stage `yamnet-model` only).

Usage: fetch_yamnet.py DESTINATION URL=SHA256 [URL=SHA256 ...]
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

destination = Path(sys.argv[1])
destination.mkdir(parents=True, exist_ok=True)
for item in sys.argv[2:]:
    url, _, expected = item.rpartition("=")
    data = urllib.request.urlopen(url, timeout=120).read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        sys.exit(f"{url}: SHA-256 is {digest}, expected {expected}")
    (destination / url.rsplit("/", 1)[1]).write_bytes(data)
