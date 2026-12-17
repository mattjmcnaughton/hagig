#!/bin/bash
# Release packaging for a built Hagig.app: a compressed DMG (the app plus an
# Applications link) and its SHA-256, named from the app's version (Info.plist)
# and build mode (hagig/build.json). These are the files a GitHub release
# publishes; the Homebrew cask is written later, from the published release,
# by write-cask.sh.
#
# Signing is whatever bundle.sh applied (ad hoc today). A Developer ID release
# would sign and notarize the app before this step, then sign, notarize and
# staple the DMG after it; the names and checksum file stay the same.
set -euo pipefail
usage() { echo 'Usage: bash clients/macos/package-dmg.sh /absolute/Hagig.app /absolute/output-directory' >&2; exit 2; }
fail() { echo "$*" >&2; exit 1; }
[ "$#" -eq 2 ] || usage
case "$1" in /*) ;; *) usage ;; esac
case "$2" in /*) ;; *) usage ;; esac
[ "$(uname -s)" = Darwin ] || fail 'Requires macOS (hdiutil).'
app=${1%/}
out=${2%/}
[ "${app##*/}" = Hagig.app ] && [ -d "$app/Contents" ] || fail "No Hagig.app at $app."

version=$(plutil -extract CFBundleShortVersionString raw -o - "$app/Contents/Info.plist")
[[ $version =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || fail "Unexpected app version $version."
set -- "$app"/Contents/Resources/python/lib/python3.*/site-packages/hagig/build.json
[ "$#" -eq 1 ] && [ -f "$1" ] || fail 'No hagig/build.json in the app.'
mode=$(plutil -extract mode raw -o - "$1")
case "$mode" in
    full) prefix=Hagig ;;
    local) prefix=Hagig-Local ;;
    remote) prefix=Hagig-Remote ;;
    *) fail "Unknown build mode $mode." ;;
esac
dmg="$out/$prefix-$version-arm64.dmg"
for file in "$dmg" "$dmg.sha256"; do
    [ ! -e "$file" ] && [ ! -L "$file" ] || fail "$file already exists; nothing was written."
done
codesign --verify --deep --strict "$app" || fail 'The app does not verify; nothing was written.'

mkdir -p "$out"
stage=$(mktemp -d "$out/.dmg.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
# ditto keeps the extended attributes that hold the helper script's signature.
mkdir "$stage/root"
ditto "$app" "$stage/root/Hagig.app"
ln -s /Applications "$stage/root/Applications"
# LZFSE-compressed, read-only; macOS 10.11 and later open it.
hdiutil create -quiet -volname "Hagig $version" -srcfolder "$stage/root" -fs HFS+ \
    -format ULFO "$stage/image.dmg"
sha=$(shasum -a 256 "$stage/image.dmg" | awk '{ print $1 }')
[[ $sha =~ ^[0-9a-f]{64}$ ]] || fail 'Could not checksum the DMG.'


mv "$stage/image.dmg" "$dmg"
printf '%s  %s\n' "$sha" "${dmg##*/}" > "$dmg.sha256"
echo "Packaged Hagig $version ($mode): $dmg"
echo "SHA-256 $sha"
