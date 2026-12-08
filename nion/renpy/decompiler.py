"""RenPy compiled script recovery."""

from pathlib import Path
import subprocess
import sys
import time


def decompile_scripts(directory, tool, workers=4):
    directory = Path(directory).resolve()
    tool = Path(tool).resolve()

    if not directory.is_dir():
        raise FileNotFoundError(directory)

    if not tool.is_file():
        raise FileNotFoundError(tool)

    if not 1 <= workers <= 11:
        raise ValueError("Workers must be between 1 and 11")

    compiled = sorted(directory.rglob("*.rpyc"))
    pending = []
    existing = []

    for path in compiled:
        output = path.with_suffix(".rpy")

        if output.is_file():
            if output.stat().st_size > 0:
                existing.append(path)
            else:
                output.unlink()
                pending.append(path)
        else:
            pending.append(path)

    start = time.perf_counter()
    recovered = []
    missing = []
    errors = []

    for path in pending:
        output = path.with_suffix(".rpy")

        try:
            result = subprocess.run(
                [
                    sys.executable,
                    str(tool),
                    "-p", "1",
                    str(path)
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120
            )

            log = result.stdout + "\n" + result.stderr

            valid = (
                result.returncode == 0
                and "successfully decompiled" in log
                and "failed to decompile" not in log
                and output.is_file()
                and output.stat().st_size > 0
            )

            if valid:
                recovered.append(path)
            else:
                missing.append(str(path))
                errors.append({
                    "file": str(path),
                    "log": log
                })

                if output.is_file():
                    output.unlink()

        except subprocess.TimeoutExpired:
            missing.append(str(path))
            errors.append({
                "file": str(path),
                "log": "Decompilation timeout"
            })

            if output.is_file():
                output.unlink()

    return {
        "compiled": len(compiled),
        "already_available": len(existing),
        "recovered": len(recovered),
        "failed": len(missing),
        "missing": missing,
        "errors": errors,
        "complete": not missing,
        "seconds": round(time.perf_counter() - start, 3)
    }
