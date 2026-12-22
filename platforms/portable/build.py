"""Build portable Windows and Android demos from the same offline HTML.

Usage:
    python platforms/portable/build.py windows --zig /path/to/zig
    python platforms/portable/build.py android --tools /path/to/build-tools --platform /path/to/android.jar
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIST = ROOT / "dist" / "participant-2"
HTML = ROOT / "dist" / "FiduceAgro.html"


def run(*command):
    subprocess.run([str(part) for part in command], check=True)


def windows(zig, work):
    data = HTML.read_bytes()
    rows = [",".join(map(str, data[i:i + 24])) + "," for i in range(0, len(data), 24)]
    (work / "embedded.h").write_text("static const unsigned char app_data[] = {\n" + "\n".join(rows) + "\n};\n")
    out = DIST / "FiduceAgro-Windows-x64.exe"
    run(zig, "c++", "-target", "x86_64-windows-gnu", "-Os", "-municode", "-Wl,--subsystem,windows", "-I", work, HERE / "windows.cpp",
        "-lshell32", "-lshlwapi", "-luser32", "-o", out)
    binary = out.read_bytes()
    if binary[:2] != b"MZ" or data not in binary:
        raise RuntimeError("PE launcher does not contain the current HTML")


def android(tools, platform, work, key, d8):
    suffix = ".exe" if os.name == "nt" else ""
    classes = work / "classes"
    classes.mkdir()
    run("java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-source", "8", "-target", "8",
        "-cp", platform, "-d", classes, HERE / "MainActivity.java")
    run("java", "-cp", d8 or tools / "lib" / "d8.jar", "com.android.tools.r8.D8",
        "--min-api", "26", "--lib", platform, "--output", work,
        *sorted(classes.rglob("*.class")))
    assets = work / "assets"
    assets.mkdir()
    shutil.copyfile(HTML, assets / "index.html")
    unsigned = work / "unsigned.apk"
    run(tools / f"aapt2{suffix}", "link", "-I", platform,
        "--manifest", HERE / "AndroidManifest.xml", "-A", assets, "-o", unsigned)
    with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.write(work / "classes.dex", "classes.dex")
    aligned = work / "aligned.apk"
    run(tools / f"zipalign{suffix}", "-f", "4", unsigned, aligned)
    # Separate demonstration identity. Official release builds have their own application ID and key.
    if not key.exists():
        key.parent.mkdir(parents=True, exist_ok=True)
        run("keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", key,
            "-storepass", "android", "-keypass", "android", "-alias", "demo",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-dname", "CN=Fiduce Agro Demo")
    out = DIST / "FiduceAgro-Android.apk"
    signer = tools / "lib" / "apksigner.jar"
    run("java", "-jar", signer, "sign", "--ks", key, "--ks-key-alias", "demo",
        "--ks-pass", "pass:android", "--v4-signing-enabled", "false", "--out", out, aligned)
    run("java", "-jar", signer, "verify", "--verbose", out)
    with zipfile.ZipFile(out) as archive:
        if archive.testzip() is not None or archive.read("assets/index.html") != HTML.read_bytes():
            raise RuntimeError("APK does not contain the current HTML")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="platform", required=True)
    modes.add_parser("windows").add_argument("--zig", default="zig")
    mobile = modes.add_parser("android")
    mobile.add_argument("--tools", type=Path, required=True)
    mobile.add_argument("--d8", type=Path, help="Optional newer D8/R8 JAR")
    mobile.add_argument("--platform", dest="android_jar", type=Path, required=True)
    mobile.add_argument("--demo-key", type=Path, default=ROOT / "dist" / "demo-signing.p12")
    args = parser.parse_args()
    run(sys.executable, ROOT / "src" / "build.py", "ui")
    DIST.mkdir(parents=True, exist_ok=True)
    browser = DIST / "FiduceAgro.html"
    shutil.copyfile(HTML, browser)
    with TemporaryDirectory(prefix="fiduce-portable-") as directory:
        work = Path(directory)
        if args.platform == "windows":
            windows(args.zig, work)
        else:
            android(args.tools, args.android_jar, work, args.demo_key, args.d8)
    print(f"Build ready in {DIST}")


if __name__ == "__main__":
    main()
