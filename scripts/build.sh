#!/usr/bin/env bash
# Builds VLCKit without its GPL parts. Needs a Mac with Xcode.
#   scripts/build.sh ios|tvos|macos [work folder]
# Result: <work folder>/VLCKit/build/<name>.xcframework: arm64 devices and simulators, or arm64 and Intel Macs.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/versions.env"

case "${1:-}" in
  ios)   FLAGS=(-vf -a aarch64);  NAME=MobileVLCKit; SLICES="ios-arm64 ios-arm64-simulator" ;;
  tvos)  FLAGS=(-vft -a aarch64); NAME=TVVLCKit; SLICES="tvos-arm64 tvos-arm64-simulator" ;;
  macos) FLAGS=(-vx); NAME=VLCKit; SLICES="macos-arm64_x86_64" ;;
  *) echo "usage: $0 ios|tvos|macos [work folder]" >&2; exit 2 ;;
esac
# VLC's ninja makes the job pipe of Apple's make 3.81 non-blocking, which stops that make with
# "read jobs pipe: Resource temporarily unavailable". Make 4.4 hands out jobs through a named pipe instead.
GNU_MAKE="$(brew --prefix make 2>/dev/null || true)/libexec/gnubin"
# VLCKit's script sets its own PATH, with VLC_PATH in front of the system folders.
[ ! -x "$GNU_MAKE/make" ] || export PATH="$GNU_MAKE:$PATH" VLC_PATH="$GNU_MAKE"
case "$(make --version | sed -n '1s/.* //p')" in
  3.*|4.[0-3]|4.[0-3].*) echo "error: needs GNU make 4.4 or newer (brew install make)" >&2; exit 1 ;;
esac

WORK="${2:-$ROOT/work-$1}"
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd)"
KIT="$WORK/VLCKit"

export GIT_AUTHOR_NAME="AntiES VLCKit build" GIT_AUTHOR_EMAIL=noreply@example.invalid
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

if [ ! -d "$KIT/.git" ]; then
  git init -q "$KIT"
  git -C "$KIT" remote add origin "$VLCKIT_REPO"
  git -C "$KIT" fetch -q --depth 1 origin "$VLCKIT_COMMIT"
  git -C "$KIT" checkout -q -B gpl-free FETCH_HEAD
  git -C "$KIT" am "$ROOT"/patches/vlckit/*.patch
fi
# VLCKit's own script checks out VLC and applies everything in this folder in name order.
cp "$ROOT"/patches/vlc/*.patch "$KIT/libvlc/patches/"

tested="$(sed -n 's/^TESTEDHASH="\([0-9a-f]*\)".*/\1/p' "$KIT/buildMobileVLCKit.sh")"
case "$VLC_COMMIT" in
  "$tested"*) [ -n "$tested" ] ;;
  *) echo "error: VLCKit expects VLC $tested, versions.env says $VLC_COMMIT" >&2; exit 1 ;;
esac

# No signing (the app signs the framework when it embeds it), and write the linker's
# list of every object file, which scripts/check_licences.py reads.
cat > "$WORK/overrides.xcconfig" <<XC
CODE_SIGNING_ALLOWED = NO
CODE_SIGNING_REQUIRED = NO
CODE_SIGN_IDENTITY =
MACOSX_DEPLOYMENT_TARGET = 11.0
LD_GENERATE_MAP_FILE = YES
LD_MAP_FILE_PATH = $WORK/maps/\$(PRODUCT_NAME)-\$(PLATFORM_NAME)-\$(CURRENT_ARCH).txt
XC
mkdir -p "$WORK/maps"
export XCODE_XCCONFIG_FILE="$WORK/overrides.xcconfig"
export MAKE_JOBS="${MAKE_JOBS:-$(( $(sysctl -n hw.ncpu) + 1 ))}"

cd "$KIT"
./buildMobileVLCKit.sh "${FLAGS[@]}"

for slice in $SLICES; do
  test -f "build/$NAME.xcframework/$slice/$NAME.framework/$NAME" || {
    echo "error: $NAME.xcframework has no $slice slice" >&2; exit 1; }
done
# Xcode links from one merged archive; the check needs it to trace every object back to its library.
# "archive" may have moved it out of the build folder that the map names.
for map in "$WORK"/maps/*.txt; do
  lib="$(grep -m1 -oE '/[^]]*libStatic(LibVLC|TVLibvlc)\.a' "$map" || true)"
  platform="$(basename "$map" | sed -E 's/^[^-]*-([a-z]+)-.*/\1/')"
  arch="$(basename "$map" .txt)"; arch="${arch##*-}"
  for from in "$lib" "build/$NAME-$platform.xcarchive/Products/usr/local/lib/${lib##*/}"; do
    [ -z "$lib" ] || [ ! -f "$from" ] || {
      # The check reads libraries for one processor type; the Mac one holds two.
      lipo "$from" -thin "$arch" -output "${map%.txt}.a" 2>/dev/null || cp -L "$from" "${map%.txt}.a"
      break
    }
  done
  # The licence check refuses what it can't trace, so a missing archive can't slip through. Keep the build.
  [ -f "${map%.txt}.a" ] || echo "warning: no merged archive for $map (${lib:-none named})"
done
xcodebuild -version > "$WORK/xcode-version.txt"
echo "Built $KIT/build/$NAME.xcframework"
