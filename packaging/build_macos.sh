#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
app_name="OpenQuatt CiC Insights"
target_arch="${OPENQUATT_MACOS_ARCH:-universal2}"
build_python="${OPENQUATT_BUILD_PYTHON:-python3}"
output="${OPENQUATT_DESKTOP_DIST:-$PWD/dist}/macos"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

if [ -e "$output" ]; then
  printf '%s\n' "Verplaats de bestaande bundelmap eerst: $output" >&2
  exit 1
fi

python_license="$("$build_python" -c 'from pathlib import Path; import sysconfig; print(Path(sysconfig.get_path("stdlib")) / "LICENSE.txt")')"
PYINSTALLER_CONFIG_DIR="$scratch/cache" "$build_python" -m PyInstaller \
  --clean --noconfirm --onedir --windowed --target-arch "$target_arch" \
  --name "$app_name" --osx-bundle-identifier io.github.openquatt.cic-insights \
  --icon "$PWD/packaging/openquatt-icon.png" \
  --add-data "$PWD/index.html:." --add-data "$PWD/style.css:." --add-data "$PWD/app.js:." \
  --add-data "$PWD/VERSION:." \
  --add-data "$PWD/LICENSE:notices" --add-data "$PWD/README.md:notices" \
  --add-data "$python_license:notices" \
  --collect-data tzdata --copy-metadata tzdata --copy-metadata certifi --copy-metadata ifaddr \
  --specpath "$scratch" --workpath "$scratch/build" --distpath "$scratch/dist" desktop.py

app="$scratch/dist/$app_name.app"
/usr/libexec/PlistBuddy -c "Add :NSLocalNetworkUsageDescription string Zoekt je Quatt CiC op je lokale netwerk." "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
ditto -c -k --sequesterRsrc --keepParent "$app" "$scratch/OpenQuatt-CiC-Insights-macOS-$target_arch.zip"
mkdir -p "$output"
ditto "$app" "$output/$app_name.app"
mv "$scratch/OpenQuatt-CiC-Insights-macOS-$target_arch.zip" "$output/"
