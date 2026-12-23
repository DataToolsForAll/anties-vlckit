#!/usr/bin/env bash
# Packs a finished build and the complete source it was made from.
#   scripts/package.sh ios|tvos|macos <work folder> <output folder>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/versions.env"
case "${1:-}" in
  ios) NAME=MobileVLCKit ;;
  tvos) NAME=TVVLCKit ;;
  macos) NAME=VLCKit ;;
  *) echo "usage: $0 ios|tvos|macos <work folder> <output folder>" >&2; exit 2 ;;
esac
KIT="$2/VLCKit"; VLC="$KIT/libvlc/vlc"
mkdir -p "$3"
OUT="$(cd "$3" && pwd)"
LABEL="$VLCKIT_VERSION-gplfree.$BUILD_REVISION"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# The framework
mkdir "$STAGE/$NAME-binary"
cp -R "$KIT/build/$NAME.xcframework" "$STAGE/$NAME-binary/"
NM="$(ls /usr/bin/llvm-nm* 2>/dev/null | sort -V | tail -n 1 || true)"
for framework in "$STAGE/$NAME-binary/$NAME.xcframework"/*/"$NAME.framework"; do
  "${NM:-nm}" -u "$framework/$NAME" | python3 "$ROOT/scripts/privacy_manifest.py" "$([ -d "$framework/Versions" ] && echo "$framework/Versions/A/Resources" || echo "$framework")"
done
cp "$VLC/COPYING.LIB" "$STAGE/$NAME-binary/COPYING.LIB"
{
  echo "$NAME $LABEL"
  echo "VLCKit commit: $VLCKIT_COMMIT"
  echo "VLC commit: $VLC_COMMIT"
  echo "Changes: the patches in the source archive's recipe/patches folder"
  cat "$2/xcode-version.txt"
} > "$STAGE/$NAME-binary/BUILD-INFO.txt"
tar -C "$STAGE" -cJf "$OUT/$NAME-$LABEL.tar.xz" "$NAME-binary"

# The source: VLCKit and VLC with all patches applied, every library tarball, and this recipe
SRC="$STAGE/$NAME-$LABEL-source"
mkdir -p "$SRC/VLCKit/libvlc/vlc" "$SRC/recipe"
git -C "$KIT" archive HEAD | tar -x -C "$SRC/VLCKit"
cp "$KIT"/libvlc/patches/*.patch "$SRC/VLCKit/libvlc/patches/"
git -C "$VLC" archive HEAD | tar -x -C "$SRC/VLCKit/libvlc/vlc"
cp -R "$VLC/contrib/tarballs" "$SRC/VLCKit/libvlc/vlc/contrib/tarballs"
git -C "$ROOT" archive HEAD | tar -x -C "$SRC/recipe"
tar -C "$STAGE" -cJf "$OUT/$NAME-$LABEL-source.tar.xz" "$(basename "$SRC")"

cd "$OUT"
shasum -a 256 "$NAME-$LABEL.tar.xz" "$NAME-$LABEL-source.tar.xz" > "$NAME-$LABEL.sha256"
cat "$NAME-$LABEL.sha256"
