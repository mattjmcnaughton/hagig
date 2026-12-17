#!/bin/bash
# Write or update one Homebrew cask in a tap checkout from an already published
# GitHub release of Hagig. Separate from building: package-dmg.sh and
# release.yml publish the DMG and its .sha256; this reads them back from the
# release, downloads the DMG, checks it against the published checksum, and
# writes Casks/<token>.rb with that checksum. The tap holds only the result.
#
#   bash clients/macos/write-cask.sh 0.1.0 full|local|remote /abs/homebrew-tap
#
# HAGIG_RELEASE_BASE overrides the release download base (tests use file://).
# It never commits or pushes the tap.
set -euo pipefail
usage() { echo 'Usage: bash clients/macos/write-cask.sh X.Y.Z full|local|remote /absolute/tap-checkout' >&2; exit 2; }
fail() { echo "$*" >&2; exit 1; }
[ "$#" -eq 3 ] || usage
version=$1 mode=$2 tap=${3%/}
[[ $version =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || usage
case "$tap" in /*) ;; *) usage ;; esac
# One cask per build mode; they install the same Hagig.app, so they conflict.
case "$mode" in
    full) token=hagig; prefix=Hagig; conflicts=(hagig-local hagig-remote)
          desc='Local voice-to-text for dictating to coding agents' ;;
    local) token=hagig-local; prefix=Hagig-Local; conflicts=(hagig hagig-remote)
           desc='Local-only voice-to-text for dictating to coding agents' ;;
    remote) token=hagig-remote; prefix=Hagig-Remote; conflicts=(hagig hagig-local)
            desc='Voice-to-text for coding agents through a speech-to-text API' ;;
    *) usage ;;
esac
[ -d "$tap/.git" ] || fail "$tap is not a git checkout of the tap."
base=${HAGIG_RELEASE_BASE:-https://github.com/mattjmcnaughton/hagig/releases/download}
name="$prefix-$version-arm64.dmg"
url="$base/v$version/$name"

stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
curl -fsSL --proto '=https,file' -o "$stage/sum" "$url.sha256" ||
    fail "No published checksum at $url.sha256; publish the v$version release first."
read -r published listed < "$stage/sum" || true
[[ ${published:-} =~ ^[0-9a-f]{64}$ ]] && [ "${listed:-}" = "$name" ] ||
    fail "Unexpected checksum file at $url.sha256."
curl -fsSL --proto '=https,file' -o "$stage/dmg" "$url" || fail "Could not download $url."
if command -v shasum >/dev/null; then
    actual=$(shasum -a 256 "$stage/dmg" | awk '{ print $1 }')
else
    actual=$(sha256sum "$stage/dmg" | awk '{ print $1 }')
fi
[ "$actual" = "$published" ] || fail "The published DMG does not match its .sha256; nothing was written."
sha=$published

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
mkdir -p "$tap/Casks"
printf '%s\n' "$template" > "$tap/Casks/$token.rb"
echo "Wrote $tap/Casks/$token.rb for Hagig $version (SHA-256 $sha)."
