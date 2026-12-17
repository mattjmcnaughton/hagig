#!/bin/bash
# Release packaging for a built Hagig.app: a compressed DMG (the app plus an
# Applications link), its SHA-256, and the Homebrew cask that installs it from
# this version's GitHub release. Reads the version from the app's Info.plist and
# the build mode from hagig/build.json, so the three files always agree.
#
# Signing is whatever bundle.sh applied (ad hoc today). A Developer ID release
# would sign and notarize the app before this step, then sign, notarize and
# staple the DMG after it; the names, checksum and cask stay the same.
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
# One cask per build mode; they install the same Hagig.app, so they conflict.
case "$mode" in
    full) token=hagig; prefix=Hagig; conflicts=(hagig-local hagig-remote)
          desc='Local voice-to-text for dictating to coding agents' ;;
    local) token=hagig-local; prefix=Hagig-Local; conflicts=(hagig hagig-remote)
           desc='Local-only voice-to-text for dictating to coding agents' ;;
    remote) token=hagig-remote; prefix=Hagig-Remote; conflicts=(hagig hagig-local)
            desc='Voice-to-text for coding agents through a speech-to-text API' ;;
    *) fail "Unknown build mode $mode." ;;
esac
dmg="$out/$prefix-$version-arm64.dmg"
cask="$out/$token.rb"
for file in "$dmg" "$dmg.sha256" "$cask"; do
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

cat > "$stage/cask.rb" <<'CASK'
cask "@TOKEN@" do
  version "@VERSION@"
  sha256 "@SHA256@"

  url "https://github.com/mattjmcnaughton/hagig/releases/download/v#{version}/@PREFIX@-#{version}-arm64.dmg"
  name "Hagig"
  desc "@DESC@"
  homepage "https://github.com/mattjmcnaughton/hagig"

  conflicts_with cask: [
    "@CONFLICT1@",
    "@CONFLICT2@",
  ]
  depends_on arch: :arm64
  depends_on macos: :sequoia

  app "Hagig.app"
  binary "#{appdir}/Hagig.app/Contents/Helpers/hagig"

  # Before an upgrade or uninstall replaces the app: quit it, then stop its
  # per-user transcription service with the paired helper (never by PID).
  uninstall quit:   "com.mattjmcnaughton.hagig",
            script: {
              executable: "#{appdir}/Hagig.app/Contents/Helpers/hagig",
              args:       ["stop"],
            }

  # --zap only, after the app is gone: the saved API keys (every provider; an
  # absent one is fine) and the service's runtime folder in the per-user temp
  # directory, which a cask path cannot name. Then settings, models and logs.
  zap script: {
        executable:   "/bin/sh",
        args:         [
          "-c",
          "for p in openai openrouter custom; do " \
          '/usr/bin/security delete-generic-password -s com.mattjmcnaughton.hagig.api-key -a "$p" ' \
          ">/dev/null 2>&1; done; " \
          'd="$(/usr/bin/getconf DARWIN_USER_TEMP_DIR)hagig"; ' \
          '/bin/rm -f "$d/server.sock" "$d/server.lock"; /bin/rmdir "$d" 2>/dev/null; exit 0',
        ],
        must_succeed: false,
      },
      trash:  [
        "~/.config/hagig",
        "~/.local/share/hagig",
        "~/.local/state/hagig",
      ]

  caveats <<~EOS
    Hagig is signed ad hoc and not notarized by Apple, so macOS blocks its
    first launch. Open it once, then choose Open Anyway in
    System Settings > Privacy & Security. If you trust this build, you can
    instead run:
      xattr -dr com.apple.quarantine "#{appdir}/Hagig.app"

    macOS asks for microphone access again after every upgrade.
  EOS
end
CASK
template=$(< "$stage/cask.rb")
template=${template//@TOKEN@/$token}
template=${template//@VERSION@/$version}
template=${template//@SHA256@/$sha}
template=${template//@PREFIX@/$prefix}
template=${template//@DESC@/$desc}
template=${template//@CONFLICT1@/${conflicts[0]}}
template=${template//@CONFLICT2@/${conflicts[1]}}
printf '%s\n' "$template" > "$stage/cask.rb"

mv "$stage/image.dmg" "$dmg"
printf '%s  %s\n' "$sha" "${dmg##*/}" > "$dmg.sha256"
mv "$stage/cask.rb" "$cask"
echo "Packaged Hagig $version ($mode): $dmg"
echo "SHA-256 $sha"
echo "Cask: $cask"
