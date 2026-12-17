#!/bin/bash
# Native smoke for a release DMG from package-dmg.sh: its checksum, its layout,
# the app's seal inside the image, then the relocation smoke on a copy taken out
# of it the way Finder or Homebrew would, and the CLI through a symlink in a
# bin directory, as the cask's `binary` link runs it.
set -euo pipefail
usage() { echo 'Usage: bash clients/macos/smoke-dmg.sh /absolute/Hagig-X.Y.Z-arm64.dmg' >&2; exit 2; }
fail() { echo "DMG SMOKE FAILED: $*" >&2; exit 1; }
[ "$#" -eq 1 ] || usage
case "$1" in /*.dmg) ;; *) usage ;; esac
[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || fail 'requires an Apple Silicon Mac'
mac=$(cd -- "$(dirname -- "$0")" && pwd -P)
dmg=$1
name=${dmg##*/}
[[ $name =~ ^Hagig(-Local|-Remote)?-([0-9]+\.[0-9]+\.[0-9]+)-arm64\.dmg$ ]] || fail "unexpected name $name"
version=${BASH_REMATCH[2]}

echo '== Checksum'
[ -f "$dmg.sha256" ] || fail 'no .sha256 beside the DMG'
(cd -- "$(dirname -- "$dmg")" && shasum -a 256 -c "$name.sha256") || fail 'checksum mismatch'

scratch=$(mktemp -d /private/tmp/hagig-dmg.XXXXXX)
mounted=
cleanup() {
    status=$?
    trap - EXIT
    if [ -n "$mounted" ]; then hdiutil detach -quiet "$scratch/mount" || status=1; fi
    rm -rf -- "$scratch"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo '== Image: layout, version and seal'
mkdir "$scratch/mount"
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$scratch/mount" "$dmg"
mounted=1
entries=$(cd "$scratch/mount" && ls -1)
[ "$entries" = $'Applications\nHagig.app' ] || fail "unexpected image contents: $entries"
[ "$(readlink "$scratch/mount/Applications")" = /Applications ] || fail 'Applications is not a link to /Applications'
[ "$(plutil -extract CFBundleShortVersionString raw -o - "$scratch/mount/Hagig.app/Contents/Info.plist")" = "$version" ] ||
    fail 'app version differs from the file name'
codesign --verify --deep --strict "$scratch/mount/Hagig.app" || fail 'app in the image does not verify'
[ -s "$scratch/mount/Hagig.app/Contents/Resources/THIRD-PARTY-NOTICES.txt" ] || fail 'third-party notices missing'
echo "Image holds Hagig.app $version and an Applications link; the app verifies."

mkdir "$scratch/installed apps"
installed="$scratch/installed apps/Hagig.app"
ditto "$scratch/mount/Hagig.app" "$installed"
hdiutil detach -quiet "$scratch/mount"
mounted=

echo '== CLI through a symlink in a bin directory'
mkdir -m 700 "$scratch/bin" "$scratch/home" "$scratch/run"
ln -s "$installed/Contents/Helpers/hagig" "$scratch/bin/hagig"
answer=$(env -i HOME="$scratch/home" XDG_RUNTIME_DIR="$scratch/run" PATH="$scratch/bin:/usr/bin:/bin" hagig status)
[ "$answer" = stopped ] || fail "hagig status through the link answered: $answer"
echo 'hagig status through the link: stopped'

echo '== Relocation smoke on the copy'
bash "$mac/smoke-bundle.sh" "$installed"
echo 'DMG_SMOKE_PASSED'
