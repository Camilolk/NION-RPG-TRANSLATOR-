"""Android APK builder using the official RenPy SDK."""

from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time
import zipfile


def build_apk(project, sdk, output, trusted=False):
    if not trusted:
        raise ValueError("Project must be explicitly trusted")

    project = Path(project).resolve()
    sdk = Path(sdk).resolve()
    output = Path(output).resolve()

    python = sdk / "lib" / "py3-windows-x86_64" / "python.exe"
    launcher = sdk / "launcher"

    required = [
        python,
        sdk / "renpy.py",
        launcher,
        sdk / "rapt",
        project / "game",
        project / "android.json",
        project / "android.keystore"
    ]

    for path in required:
        if not path.exists():
            raise FileNotFoundError(path)

    if output.exists():
        raise FileExistsError(output)

    if output.is_relative_to(project):
        raise ValueError("Output cannot be inside the project")

    config = json.loads(
        (project / "android.json").read_text(encoding="utf-8-sig")
    )

    output.mkdir(parents=True)

    start = time.perf_counter()

    command = [
        str(python),
        str(sdk / "renpy.py"),
        str(launcher),
        "android_build",
        str(project),
        "--destination",
        str(output)
    ]

    print("[1/3] Building Android APK...", flush=True)

    result = subprocess.run(
        command,
        cwd=str(sdk),
        timeout=3600
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Android build failed: {result.returncode}"
        )

    print("[2/3] Validating APK...", flush=True)

    apks = sorted(output.rglob("*.apk"))

    if len(apks) != 1:
        raise RuntimeError(
            f"Expected one APK, found {len(apks)}"
        )

    apk = apks[0]

    with zipfile.ZipFile(apk) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Corrupted APK")

        if "AndroidManifest.xml" not in archive.namelist():
            raise RuntimeError("Missing Android manifest")

    digest = hashlib.sha256()

    with apk.open("rb") as file:
        for chunk in iter(lambda: file.read(1048576), b""):
            digest.update(chunk)

    print("[3/3] Generating build report...", flush=True)

    report = {
        "name": config.get("name"),
        "package": config.get("package"),
        "version": config.get("version"),
        "apk": str(apk),
        "bytes": apk.stat().st_size,
        "size_mib": round(apk.stat().st_size / 1048576, 2),
        "sha256": digest.hexdigest(),
        "archive_valid": True,
        "seconds": round(time.perf_counter() - start, 3)
    }

    (output / "nion_android_report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    return report


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("project")
    parser.add_argument("sdk")
    parser.add_argument("output")
    parser.add_argument("--trusted", action="store_true")

    args = parser.parse_args()

    print(json.dumps(
        build_apk(
            args.project,
            args.sdk,
            args.output,
            trusted=args.trusted
        ),
        indent=2
    ))


if __name__ == "__main__":
    main()
