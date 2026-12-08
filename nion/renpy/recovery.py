"""NION RenPy recovery engine for trusted archives."""

from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import time

from .archives import inspect_archive
from .decompiler import decompile_scripts


def sha256(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1048576), b""):
            digest.update(chunk)

    return digest.hexdigest()


def recover_archive(
    archive,
    output,
    rpa_tool,
    unrpyc_tool,
    trusted=False
):
    if not trusted:
        raise ValueError(
            "Recovery requires an explicitly trusted archive."
        )

    archive = Path(archive).resolve()
    output = Path(output).resolve()
    rpa_tool = Path(rpa_tool).resolve()
    unrpyc_tool = Path(unrpyc_tool).resolve()

    for path in (archive, rpa_tool, unrpyc_tool):
        if not path.is_file():
            raise FileNotFoundError(path)

    if output.exists():
        raise FileExistsError(output)

    start = time.perf_counter()

    print("[1/4] Inspecting archive...")

    inspection = inspect_archive(archive, rpa_tool)
    archive_hash = sha256(archive)

    output.mkdir(parents=True)

    print("[2/4] Extracting archive...")

    result = subprocess.run(
        [
            sys.executable,
            str(rpa_tool),
            "-x",
            "-o",
            str(output),
            str(archive)
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600
    )

    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)

    compiled = sorted(output.rglob("*.rpyc"))

    if not compiled:
        raise RuntimeError("No RPYC scripts found")

    hashes = {
        path.relative_to(output).as_posix(): sha256(path)
        for path in compiled
    }

    print("[3/4] Recovering scripts...")

    recovery = decompile_scripts(
        output,
        unrpyc_tool
    )

    print("[4/4] Verifying integrity...")

    integrity = all(
        (output / name).is_file()
        and sha256(output / name) == digest
        for name, digest in hashes.items()
    )

    archive_unchanged = sha256(archive) == archive_hash

    report = {
        "archive": archive.name,
        "archive_sha256": archive_hash,
        "archive_unchanged": archive_unchanged,
        "inspection": inspection,
        "recovery": recovery,
        "compiled_integrity": integrity,
        "compiled_hashes": hashes,
        "complete": (
            recovery["complete"]
            and integrity
            and archive_unchanged
        ),
        "seconds": round(
            time.perf_counter() - start, 3
        )
    }

    report_path = output / "nion_recovery_report.json"

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    return report


def main():
    parser = argparse.ArgumentParser(
        description="NION RenPy Recovery Engine"
    )

    parser.add_argument("archive")
    parser.add_argument("output")
    parser.add_argument("--rpa-tool", required=True)
    parser.add_argument("--unrpyc-tool", required=True)
    parser.add_argument("--trusted", action="store_true")

    args = parser.parse_args()

    report = recover_archive(
        args.archive,
        args.output,
        args.rpa_tool,
        args.unrpyc_tool,
        trusted=args.trusted
    )

    print(json.dumps(report, indent=2))

    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
