"""RenPy SDK integration for trusted projects."""

from pathlib import Path
import subprocess
import re
import time


def generate_templates(
    project,
    sdk,
    language,
    trusted=False
):
    if not trusted:
        raise ValueError("Project must be explicitly trusted")

    project = Path(project).resolve()
    sdk = Path(sdk).resolve()

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", language):
        raise ValueError("Invalid language identifier")

    if language == "None":
        raise ValueError("Reserved language identifier")

    python = sdk / "lib" / "py3-windows-x86_64" / "python.exe"
    launcher = sdk / "renpy.py"

    for path in (python, launcher):
        if not path.is_file():
            raise FileNotFoundError(path)

    if not (project / "game").is_dir():
        raise FileNotFoundError(project / "game")

    output = project / "game" / "tl" / language

    if output.exists():
        raise FileExistsError(output)

    start = time.perf_counter()

    result = subprocess.run(
        [
            str(python),
            str(launcher),
            str(project),
            "translate",
            language
        ],
        cwd=str(sdk),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600
    )

    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)

    files = sorted(output.rglob("*.rpy"))

    if not files:
        raise RuntimeError("No translation templates generated")

    from .extractor import extract_entries
    from collections import Counter

    entries = extract_entries(output)
    unique = set(entry.text for entry in entries)

    return {
        "language": language,
        "output": str(output),
        "files": len(files),
        "entries": len(entries),
        "unique_texts": len(unique),
        "characters": sum(len(text) for text in unique),
        "types": dict(Counter(e.kind for e in entries)),
        "seconds": round(time.perf_counter() - start, 3)
    }
