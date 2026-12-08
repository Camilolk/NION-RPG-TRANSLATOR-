"""Validate Android APK signatures and metadata."""

from pathlib import Path
import subprocess
import hashlib
import zipfile
import argparse
import json
import re


def find_build_tools(sdk):
    root = Path(sdk).resolve() / "rapt" / "Sdk" / "build-tools"

    if not root.is_dir():
        raise FileNotFoundError(root)

    candidates = [
        p for p in root.iterdir()
        if p.is_dir()
        and (p / "aapt.exe").is_file()
        and (p / "apksigner.bat").is_file()
        and re.fullmatch(r"\d+(?:\.\d+)*", p.name)
    ]

    if not candidates:
        raise RuntimeError("Android build tools not found")

    return max(
        candidates,
        key=lambda p: tuple(map(int, p.name.split(".")))
    )


def run_tool(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300
    )

    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)

    return result.stdout, result.stderr


def validate_apk(apk, sdk, expected_package=None):
    apk = Path(apk).resolve()

    if not apk.is_file():
        raise FileNotFoundError(apk)

    tools = find_build_tools(sdk)

    with zipfile.ZipFile(apk) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Corrupted APK")

        if "AndroidManifest.xml" not in archive.namelist():
            raise RuntimeError("Missing Android manifest")

    signature, signature_errors = run_tool([
        str(tools / "apksigner.bat"),
        "verify",
        "--verbose",
        "--print-certs",
        str(apk)
    ])

    badging, _ = run_tool([
        str(tools / "aapt.exe"),
        "dump",
        "badging",
        str(apk)
    ])

    package_line = next(
        (line for line in badging.splitlines()
         if line.startswith("package:")),
        ""
    )

    metadata = dict(re.findall(
        r"(\w+)='([^']*)'",
        package_line
    ))

    package = metadata.get("name")

    if not package:
        raise RuntimeError("Package identifier not found")

    if expected_package and package != expected_package:
        raise RuntimeError("Unexpected package identifier")

    def field(name):
        match = re.search(
            rf"^{re.escape(name)}:'([^']*)'",
            badging,
            re.MULTILINE
        )
        return match.group(1) if match else None

    architectures = re.search(
        r"^native-code:(.*)$",
        badging,
        re.MULTILINE
    )

    certificate = re.search(
        r"certificate SHA-256 digest:\s*([a-fA-F0-9]+)",
        signature
    )

    digest = hashlib.sha256()

    with apk.open("rb") as file:
        for chunk in iter(lambda: file.read(1048576), b""):
            digest.update(chunk)

    warnings = [
        line for line in
        (signature + "\n" + signature_errors).splitlines()
        if line.startswith("WARNING:")
    ]

    return {
        "apk": str(apk),
        "package": package,
        "name": field("application-label"),
        "version": metadata.get("versionName"),
        "version_code": metadata.get("versionCode"),
        "min_sdk": field("sdkVersion"),
        "target_sdk": field("targetSdkVersion"),
        "architectures": (
            re.findall(r"'([^']+)'", architectures.group(1))
            if architectures else []
        ),
        "signature_valid": True,
        "signature_v1": (
            "Verified using v1 scheme (JAR signing): true"
            in signature
        ),
        "signature_v2": (
            "Verified using v2 scheme (APK Signature Scheme v2): true"
            in signature
        ),
        "certificate_sha256": (
            certificate.group(1) if certificate else None
        ),
        "archive_valid": True,
        "sha256": digest.hexdigest(),
        "bytes": apk.stat().st_size,
        "warnings": warnings
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("apk")
    parser.add_argument("sdk")
    parser.add_argument("--package")

    args = parser.parse_args()

    report = validate_apk(
        args.apk,
        args.sdk,
        expected_package=args.package
    )

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
