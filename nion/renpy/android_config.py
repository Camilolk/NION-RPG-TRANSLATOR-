"""Generate Android configuration for RenPy projects."""

from pathlib import Path
import argparse
import json
import re


def configure_android(
    project, name, package, version,
    orientation="sensorLandscape"
):
    project = Path(project).resolve()

    if not (project / "game").is_dir():
        raise ValueError("Invalid RenPy project")

    if not re.fullmatch(
        r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+",
        package
    ):
        raise ValueError("Invalid Android package")

    if not name.strip() or not version.strip():
        raise ValueError("Name and version are required")

    destination = project / "android.json"

    if destination.exists():
        raise FileExistsError(destination)

    template = Path(__file__).with_name("android_template.json")

    config = json.loads(
        template.read_text(encoding="utf-8-sig")
    )

    config.update({
        "name": name,
        "icon_name": name,
        "package": package,
        "version": version,
        "orientation": orientation
    })

    with destination.open("x", encoding="utf-8") as file:
        json.dump(config, file, indent=4, ensure_ascii=False)

    return config


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("project")
    parser.add_argument("--name", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--version", required=True)

    parser.add_argument(
        "--orientation",
        choices=["sensorLandscape", "sensorPortrait", "sensor"],
        default="sensorLandscape"
    )

    args = parser.parse_args()

    report = configure_android(
        args.project,
        args.name,
        args.package,
        args.version,
        args.orientation
    )

    print(json.dumps(report, indent=4))


if __name__ == "__main__":
    main()
