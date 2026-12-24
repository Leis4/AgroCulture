"""Package the native Linux x86-64 build as a .deb and a portable .tar.gz."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MODEL_SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"


def copy_runtime(source, destination):
    required = ("libfiduce_llm.so", "libllama.so", "libggml.so", "libggml-base.so")
    if not all((source / name).is_file() for name in required):
        raise SystemExit("В каталоге --runtime нет всех библиотек Fiduce, llama.cpp и GGML.")
    destination.mkdir()
    prefixes = (*required, "libggml-cpu-")
    for lib in sorted(source.iterdir()):
        if lib.name.startswith(prefixes) and ".so" in lib.name:
            if lib.is_symlink():
                target = lib.readlink()
                if target.parent != Path(".") or not (source / target).is_file():
                    raise SystemExit(f"Недопустимая ссылка в каталоге библиотек: {lib.name}")
                (destination / lib.name).symlink_to(target)
            elif lib.is_file():
                shutil.copy2(lib, destination / lib.name)
                (destination / lib.name).chmod(0o644)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "dist/linux/FiduceAgro")
    parser.add_argument("--runtime", type=Path, help="Linux llama.cpp + libfiduce_llm.so")
    parser.add_argument("--model", type=Path, help="Official Qwen GGUF, included in the full .deb")
    args = parser.parse_args()

    if platform.machine() != "x86_64":
        parser.error("Эта сборка предназначена для Linux x86-64")
    if args.model:
        if not args.runtime:
            parser.error("--model требует --runtime")
        with args.model.open("rb") as model:
            if hashlib.file_digest(model, "sha256").hexdigest() != MODEL_SHA256:
                parser.error("SHA-256 файла модели не совпадает с официальным Qwen из проекта")

    out = ROOT / "dist/linux"
    out.mkdir(parents=True, exist_ok=True)
    version = tomllib.loads((ROOT / "Cargo.toml").read_text())["package"]["version"]
    with tempfile.TemporaryDirectory(prefix="fiduce-linux-") as tmp:
        stage = Path(tmp)
        app = stage / "opt/fiduce-agro"
        app.mkdir(parents=True)
        shutil.copy2(args.binary, app / "FiduceAgro")
        (app / "FiduceAgro").chmod(0o755)
        shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", app)
        (app / "THIRD_PARTY_NOTICES.md").chmod(0o644)
        if args.runtime:
            copy_runtime(args.runtime, app / "llm")

        control = stage / "DEBIAN"
        control.mkdir()
        (control / "control").write_text(
            f"Package: fiduce-agro\nVersion: {version}\nArchitecture: amd64\n"
            "Section: misc\nPriority: optional\n"
            "Maintainer: Fiduce Agro contributors\n"
            "Depends: libc6 (>= 2.39), libgtk-3-0t64 | libgtk-3-0, libwebkit2gtk-4.1-0, "
            "libxdo3, libstdc++6, libgomp1\n"
            "Description: Offline farm planning and yield forecasts\n",
            encoding="utf-8",
        )
        (control / "control").chmod(0o644)
        bin_dir = stage / "usr/bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "fiduce-agro").symlink_to("../../opt/fiduce-agro/FiduceAgro")
        applications = stage / "usr/share/applications"
        applications.mkdir(parents=True)
        shutil.copy2(HERE / "fiduce-agro.desktop", applications)
        (applications / "fiduce-agro.desktop").chmod(0o644)
        icons = stage / "usr/share/icons/hicolor/128x128/apps"
        icons.mkdir(parents=True)
        shutil.copy2(ROOT / "platforms/icons/128x128.png", icons / "fiduce-agro.png")
        (icons / "fiduce-agro.png").chmod(0o644)
        # The workspace may use umask 077. Installed resources must be traversable.
        for directory in stage.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o755)
        stage.chmod(0o755)
        deb = out / f"fiduce-agro_{version}_amd64.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage, deb], check=True)
        portable = out / f"FiduceAgro-Linux-{version}-x86_64.tar.gz"
        with tarfile.open(portable, "w:gz", compresslevel=3) as archive:
            archive.add(app, arcname="FiduceAgro")
        print(portable)

        if args.model:
            packaged_model = app / "llm/model.gguf"
            source = args.model.resolve()
            # Link a readable GGUF on the same volume to avoid an extra 1.1 GB copy.
            if source.stat().st_mode & 0o004 and source.stat().st_dev == app.stat().st_dev:
                os.link(source, packaged_model)
            else:
                shutil.copyfile(source, packaged_model)
                packaged_model.chmod(0o644)
            full = out / f"fiduce-agro-full_{version}_amd64.deb"
            subprocess.run(
                ["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "--build", stage, full],
                check=True,
            )


if __name__ == "__main__":
    main()
