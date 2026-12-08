"""Build installable RenPy translation patches."""

from pathlib import Path
import argparse
import hashlib
import json
import re
import zipfile

from .extractor import extract_entries


def build_patch(source, output, language, target="es"):
    source = Path(source).resolve()
    output = Path(output).resolve()

    if not source.is_dir():
        raise FileNotFoundError(source)

    if output.exists():
        raise FileExistsError(output)

    if output.suffix.lower() != ".zip":
        raise ValueError("Output must be a ZIP file")

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", language):
        raise ValueError("Invalid language identifier")

    if language == "None":
        raise ValueError("Reserved language identifier")

    files = sorted(source.rglob("*.rpy"))

    if not files:
        raise RuntimeError("No translation files found")

    entries = extract_entries(source)

    if not entries:
        raise RuntimeError("No translation entries found")

    manifest = {
        "format": "nion-renpy-patch-v1",
        "engine": "renpy",
        "language": language,
        "target": target,
        "entries": len(entries),
        "files": []
    }

    payloads = []

    for path in files:
        if path.is_symlink():
            raise ValueError(f"Symlink rejected: {path}")

        relative = path.relative_to(source).as_posix()
        data = path.read_bytes()

        content = data.decode("utf-8-sig")

        headers = re.findall(
            r"^translate\s+(\w+)\s+\w+:",
            content,
            flags=re.MULTILINE
        )

        if not headers or any(h != language for h in headers):
            raise ValueError(f"Language mismatch: {path}")

        destination = f"game/tl/{language}/{relative}"

        manifest["files"].append({
            "path": destination,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()
        })

        payloads.append((destination, data))

    readme = (
        "NION RenPy Translation Patch\n\n"
        "Extract the ZIP into the game root directory.\n"
        "The game folder must merge with the existing game folder.\n"
        f"Language identifier: {language}\n"
        "Language activation depends on the game configuration.\n"
        "Back up existing translation files before installation.\n"
        "Use only with compatible and authorized game versions.\n"
    )

    output.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(
        output, "x", compression=zipfile.ZIP_DEFLATED
    ) as archive:

        for destination, data in payloads:
            archive.writestr(destination, data)

        archive.writestr("README.txt", readme)

        archive.writestr(
            "manifest.json",
            json.dumps(manifest, indent=2)
        )

    return {
        "output": str(output),
        "files": len(files),
        "entries": len(entries),
        "bytes": output.stat().st_size
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("source")
    parser.add_argument("output")
    parser.add_argument("--language", required=True)
    parser.add_argument("--target", default="es")

    args = parser.parse_args()

    print(json.dumps(
        build_patch(
            args.source,
            args.output,
            args.language,
            args.target
        ),
        indent=2
    ))


if __name__ == "__main__":
    main()
