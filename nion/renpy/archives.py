"""Inspeccion de archivos RPA mediante rpatool."""

from pathlib import Path
from collections import Counter
import subprocess
import sys


def inspect_archive(archive, tool):
    result = subprocess.run(
        [sys.executable, str(tool), "-l", str(archive)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        timeout=60
    )

    files = [
        line.strip().replace("\\", "/")
        for line in result.stdout.splitlines()
        if line.strip()
    ]

    languages = Counter()
    scripts = []

    for name in files:
        parts = name.split("/")

        if len(parts) >= 3 and parts[0] == "tl":
            if parts[1] != "None":
                languages[parts[1]] += 1
        elif name.endswith((".rpy", ".rpyc")):
            scripts.append(name)

    return {
        "archive": Path(archive).name,
        "total_files": len(files),
        "original_scripts": len(scripts),
        "compiled_scripts": sum(
            name.endswith(".rpyc") for name in scripts
        ),
        "languages": dict(sorted(languages.items()))
    }
