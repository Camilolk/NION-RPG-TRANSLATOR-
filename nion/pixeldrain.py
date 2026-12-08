"""Optional uploader for files you are authorized to distribute."""
import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote
from datetime import datetime, timezone


def upload(path, *, authorized=False):
    if not authorized:
        raise ValueError("Confirm distribution rights with --authorized")
    path = Path(path)
    key = os.environ.get("PIXELDRAIN_API_KEY", "").strip()
    if not key:
        raise ValueError("PIXELDRAIN_API_KEY is missing")
    history = Path.home() / "Documents" / "NION" / "uploads.jsonl"
    history.parent.mkdir(parents=True, exist_ok=True)
    auth = base64.b64encode((":" + key).encode()).decode()
    conn = http.client.HTTPSConnection("pixeldrain.com", timeout=120)
    digest = hashlib.sha256()
    start = time.monotonic()
    sent = 0
    last = 0
    try:
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            if not size:
                raise ValueError("Empty file")
            conn.putrequest("PUT", "/api/file/" + quote(path.name, safe=""))
            conn.putheader("Authorization", "Basic " + auth)
            conn.putheader("Content-Type", "application/octet-stream")
            conn.putheader("Content-Length", str(size))
            conn.endheaders()
            while sent < size:
                chunk = stream.read(min(1024 * 1024, size - sent))
                if not chunk:
                    raise RuntimeError("File changed during upload")
                conn.send(chunk)
                digest.update(chunk)
                sent += len(chunk)
                now = time.monotonic()
                if now - last >= 0.5 or sent == size:
                    print(f"\r{sent / size:.1%} | {sent / max(now-start, .001) / 1048576:.2f} MiB/s", end="", file=sys.stderr, flush=True)
                    last = now
            print(file=sys.stderr)
            response = conn.getresponse()
            data = json.loads(response.read(1024 * 1024))
            if response.status != 201 or data.get("success") is not True:
                raise RuntimeError(f"Upload rejected: HTTP {response.status}")
    finally:
        conn.close()
    file_id = data.get("id", "")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise RuntimeError("Invalid upload ID")
    verified = data.get("size") == size and data.get("hash_sha256") == digest.hexdigest()
    record = {"id": file_id, "url": "https://pixeldrain.com/u/" + file_id,
              "name": path.name, "bytes": size, "sha256": digest.hexdigest(),
              "verified": verified, "date": datetime.now(timezone.utc).isoformat()}
    print(json.dumps(record, ensure_ascii=False))
    with history.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record, ensure_ascii=False) + "\n")
    if not verified:
        raise RuntimeError("Remote integrity not confirmed; inspect recorded ID before retrying")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--authorized", action="store_true")
    args = parser.parse_args()
    upload(args.file, authorized=args.authorized)


if __name__ == "__main__":
    main()
