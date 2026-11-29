"""Build one Windows EXE containing the importer and embeddable Python."""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from importlib.metadata import distribution
from pathlib import Path, PureWindowsPath

from PIL import Image


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP_NAME = "OpenQuatt CiC Insights"
FILES = ("desktop.py", "importer.py", "discovery.py", "quatt.py", "mobile_config.py", "history.py", "index.html", "style.css", "app.js", "LICENSE")
TARGETS = {"amd64": "x86_64-windows-gnu", "arm64": "aarch64-windows-gnu"}


def copy_package(name, dest):
    package = distribution(name)
    for path in package.files:
        parts = path.parts
        if ".." in parts or "__pycache__" in parts or path.suffix == ".pyc":
            continue
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path.locate(), target)


def write_resources(scratch, bundle):
    directories = []
    files = []
    resources = ['1 ICON "openquatt.ico"', '1 24 "windows_launcher.manifest"']
    for path in sorted(bundle.rglob("*")):
        relative = path.relative_to(bundle)
        name = "L" + json.dumps(str(PureWindowsPath(relative)))
        if path.is_dir():
            directories.append(f"    {name},")
        else:
            resource_id = 0
            if path.stat().st_size:
                resource_id = len(files) + 100
                source = json.dumps(path.relative_to(scratch).as_posix())
                resources.append(f"{resource_id} RCDATA {source}")
            files.append(f"    {{{name}, {resource_id}}},")

    (scratch / "payload.h").write_text("\n".join([
        "static const wchar_t *const bundle_dirs[] = {", *directories, "};",
        "static const BundleFile bundle_files[] = {", *files, "};", "",
    ]), encoding="ascii")
    (scratch / "launcher.rc").write_text("\n".join(resources) + "\n", encoding="ascii")


def build(python_archive, zig, arch, destination):
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(prefix="openquatt-windows-") as temp:
        scratch = Path(temp)
        bundle = scratch / "bundle"
        runtime = bundle / "runtime"
        runtime.mkdir(parents=True)
        with zipfile.ZipFile(python_archive) as archive:
            archive.extractall(runtime)
        pth, = runtime.glob("python*._pth")
        with pth.open("a", encoding="utf-8") as paths:
            paths.write("\n../app\n")
        assert (runtime / "pythonw.exe").is_file()

        app = bundle / "app"
        app.mkdir()
        for name in FILES:
            shutil.copy2(ROOT / name, app)
        shutil.copytree(ROOT / "LICENSES", app / "LICENSES")
        for name in ("certifi", "ifaddr", "tzdata"):
            copy_package(name, app)

        with Image.open(HERE / "openquatt-icon.png") as icon:
            icon.save(scratch / "openquatt.ico", sizes=[(16, 16), (32, 32), (48, 48), (128, 128), (256, 256)])
        shutil.copy2(HERE / "windows_launcher.manifest", scratch)
        write_resources(scratch, bundle)
        subprocess.run([zig, "rc", "/fo", "launcher.res", "launcher.rc"], cwd=scratch, check=True)
        executable = scratch / (APP_NAME + ".exe")
        subprocess.run(
            [zig, "cc", "-target", TARGETS[arch], "-O2", "-s", "-Wl,--subsystem,windows", "-municode",
             "-I", str(scratch), str(HERE / "windows_launcher.c"), str(scratch / "launcher.res"),
             "-luser32", "-lbcrypt", "-ladvapi32", "-o", str(executable)],
            check=True,
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(executable, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_archive", type=Path, help="Officieel Python-archief voor Windows")
    parser.add_argument("--zig", default="zig")
    args = parser.parse_args()
    match = re.fullmatch(r"python-\d+\.\d+\.\d+-embed-(amd64|arm64)\.zip", args.python_archive.name)
    if not match:
        parser.error("Kies een officieel Python-archief met -embed-amd64.zip of -embed-arm64.zip.")
    arch = match[1]
    output = Path(os.environ.get("OPENQUATT_DESKTOP_DIST", ROOT / "dist"))
    destination = output / "windows" / f"OpenQuatt-CiC-Insights-Windows-{arch}.exe"
    build(args.python_archive, shutil.which(args.zig) or args.zig, arch, destination)
    print(destination)


if __name__ == "__main__":
    main()
