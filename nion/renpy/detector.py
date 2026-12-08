from pathlib import Path
import re


def detect_renpy(game_path):
    root = Path(game_path).resolve()
    game = root / "game"

    if not game.is_dir():
        return None

    archives = sorted(game.glob("*.rpa"))
    scripts = list(game.rglob("*.rpy"))
    compiled = list(game.rglob("*.rpyc"))

    if not (root / "renpy").is_dir() and not (
        scripts or compiled or archives
    ):
        return None

    version = None
    version_file = game / "script_version.txt"

    if version_file.exists():
        numbers = re.findall(
            r"\d+", version_file.read_text(encoding="utf-8")
        )
        version = ".".join(numbers)

    archive_info = []

    for archive in archives:
        with archive.open("rb") as stream:
            header = stream.read(40)

        archive_info.append({
            "name": archive.name,
            "size": archive.stat().st_size,
            "format": header.split(b" ")[0].decode(
                "ascii", errors="replace"
            ),
        })

    translation_root = game / "tl"
    languages = []

    if translation_root.is_dir():
        for folder in sorted(translation_root.iterdir()):
            if not folder.is_dir():
                continue

            if folder.name.lower() in ("none", "__pycache__"):
                continue

            files = [
                p for p in folder.rglob("*")
                if p.is_file()
                and p.suffix.lower() in (".rpy", ".rpyc")
            ]

            if files:
                languages.append(folder.name)

    return {
        "engine": "renpy",
        "version": version,
        "root": str(root),
        "source_scripts": len(scripts),
        "compiled_scripts": len(compiled),
        "archives": archive_info,
        "has_translations": bool(languages),
        "languages": languages,
    }
