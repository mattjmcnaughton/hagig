#!/bin/bash
# Local Hagig.app: HagigShell plus the uv-managed Python interpreter and the
# locked backend environment (TDD section 4). `uv sync` below is the only network
# step. Launching the result never resolves, syncs or downloads anything.
set -euo pipefail

usage() {
    echo 'Usage: bash clients/macos/bundle.sh build|run [full|local|remote]'
    echo 'Build a new local Hagig.app; run also opens it. Never replaces an existing bundle.'
    echo 'full (default): local models and opt-in external transcription; local is the default.'
    echo 'local: local models only, no external mode. remote: external transcription only,'
    echo 'without PyTorch, transformers or MLX (no local models).'
    echo 'Needs Xcode 16.4 or 27.2 and uv. Installs no model; model install is a separate explicit step.'
    echo 'HAGIG_VERSION=X.Y.Z sets the app version (a release; tag vX.Y.Z); otherwise Info.plist'"'"'s.'
}
if [ "$#" -eq 1 ] && [ "$1" = --help ]; then usage; exit 0; fi
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then usage >&2; exit 2; fi
case "$1" in build|run) ;; *) usage >&2; exit 2 ;; esac
# macOS compares CFBundleShortVersionString as up to three integers.
version_re='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'
if [ -n "${HAGIG_VERSION:-}" ] && ! [[ $HAGIG_VERSION =~ $version_re ]]; then
    echo 'HAGIG_VERSION must be three numbers, like 0.2.0.' >&2
    exit 2
fi
action=$1
mode=${2:-full}
# What each mode carries: hagig/build.json lists the engines (backend/src/hagig/build.py).
case "$mode" in
    full) extras=(--extra qwen3-asr --extra mlx-whisper)
          engines='["mlx-whisper", "openai-compatible", "qwen3-asr"]' ;;
    local) extras=(--extra qwen3-asr --extra mlx-whisper)
           engines='["mlx-whisper", "qwen3-asr"]' ;;
    remote) extras=()
            engines='["openai-compatible"]' ;;
    *) usage >&2; exit 2 ;;
esac
mac=$(cd -- "$(dirname -- "$0")" && pwd -P)
root=$(cd -- "$mac/../.." && pwd -P)
output="$mac/.build/Hagig.app"

# The one place that chooses the bundled environment: the frozen lock, runtime
# dependencies plus, except in remote mode, both inference engines (#47's
# extras; mlx-whisper is empty off Apple Silicon), a uv-managed
# (python-build-standalone) interpreter, and the project installed as a wheel
# rather than an editable link to this checkout.
# The variable, not --managed-python, which uv refuses beside an inherited one.
# uv rebuilds a cached wheel of a local project only when its pyproject.toml
# changes, so the project is refreshed explicitly: otherwise a rebuild after
# editing or pulling backend source would bundle the earlier backend.
sync_backend() {
    (cd -- "$root/backend" && UV_PROJECT_ENVIRONMENT="$1" UV_PYTHON_PREFERENCE=only-managed \
        uv sync --frozen --no-dev --no-editable --refresh-package hagig \
        ${extras[@]+"${extras[@]}"})
}

fail() { echo "$*" >&2; exit 1; }
[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || fail 'Requires an Apple Silicon Mac (native arm64 shell).'
command -v uv >/dev/null || fail 'Install uv; it is needed to build, not to run, the bundle.'
[ ! -L "$mac/.build" ] || fail 'Refusing a symlink .build directory.'
if [ -e "$output" ] || [ -L "$output" ]; then
    fail 'Hagig.app already exists. Quit its shell, explicitly stop its shared service, then move the whole bundle aside before rebuilding. See clients/macos/AGENTS.md.'
fi
# The Xcode versions a bundle has been built and run with: 16.4 (CI's pin; the
# pre-Liquid Glass look) and 27.2 (macOS 27; Liquid Glass). Without
# DEVELOPER_DIR, prefer an installed 16.4, else the Xcode xcode-select chose.
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d /Applications/Xcode_16.4.app ]; then
    export DEVELOPER_DIR=/Applications/Xcode_16.4.app/Contents/Developer
fi
case "$(xcodebuild -version 2>/dev/null | head -n 1)" in
    'Xcode 16.4'|'Xcode 27.2') ;;
    *) fail 'Select Xcode 16.4 or 27.2 with DEVELOPER_DIR (or xcode-select).' ;;
esac
mkdir -p "$mac/.build"
mkdir "$mac/.build/bundle.lock" 2>/dev/null || fail 'Another bundle build or stale bundle.lock exists; no output changed.'
stage=
cleanup() {
    if [ -n "$stage" ]; then rm -rf -- "$stage"; fi
    rmdir "$mac/.build/bundle.lock"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
stage=$(mktemp -d "$mac/.build/bundle.XXXXXX")
app="$stage/Hagig.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Helpers" "$app/Contents/Resources"
(
    cd -- "$mac"
    swift build -c release --arch arm64 --product HagigShell
)
bin=$(cd -- "$mac" && swift build -c release --arch arm64 --show-bin-path)
cp "$bin/HagigShell" "$app/Contents/MacOS/HagigShell"
# SwiftPM's shell needs system libraries only.
install_name_tool -delete_rpath '@loader_path' "$app/Contents/MacOS/HagigShell"

# uv environments are not relocatable: a venv records its interpreter by absolute
# path. Instead, copy the managed interpreter itself (python-build-standalone finds
# its prefix from its own location) and install the environment's packages into
# that interpreter's site-packages. `python -I`, which every Hagig process uses,
# then sees exactly those packages from wherever the bundle is moved.
env_dir="$stage/env"
sync_backend "$env_dir"
version=$("$env_dir/bin/python" -I -c 'import sys; print("%d.%d" % sys.version_info[:2])')
base=$("$env_dir/bin/python" -I -c 'import os, sys; print(os.path.realpath(sys.base_prefix))')
# only-managed alone is not enough: an explicit UV_PYTHON path bypasses it.
managed=$(cd -P -- "$(uv python dir)" && pwd -P)
case "$base" in "$managed"/*) ;; *) fail 'The environment does not use a uv-managed interpreter.' ;; esac
python="$app/Contents/Resources/python"
cp -R "$base" "$python"
# Runtime only: no headers, docs, build configuration, pip or its bundled wheels,
# Tcl/Tk GUI code and libraries, or scripts with build-host shebangs.
stdlib="$python/lib/python$version"
rm -rf "$python/include" "$python/share" "$python/lib/pkgconfig" "$stdlib/site-packages" \
    "$stdlib"/config-"$version"-* "$stdlib/ensurepip" "$stdlib/idlelib" "$stdlib/tkinter" \
    "$stdlib/turtledemo" "$stdlib"/lib-dynload/_tkinter.* \
    "$python"/lib/tcl* "$python"/lib/tk* "$python"/lib/itcl* "$python"/lib/thread* \
    "$python"/lib/libtcl* "$python"/lib/libtk*
find "$python/bin" -mindepth 1 ! -name "python$version" -exec rm -f {} +
site="$python/lib/python$version/site-packages"
cp -R "$env_dir/lib/python$version/site-packages" "$site"
# Not uv's venv shim, install-source records that name this checkout, or
# setuptools' build-time `import distutils` redirect (torch requires setuptools).
rm -f "$site/_virtualenv.py" "$site/_virtualenv.pth" "$site"/__pycache__/_virtualenv.* \
    "$site"/*.dist-info/direct_url.json "$site/distutils-precedence.pth"
# Even under -I, site.py processes .pth files and imports sitecustomize and
# usercustomize: none may run unreviewed code or extend sys.path.
if [ -n "$(find "$python/lib" \( -name '*.pth' -o -name sitecustomize.py -o -name usercustomize.py \) -print -quit)" ]; then
    fail 'A .pth, sitecustomize or usercustomize file would run at startup; review it before bundling.'
fi
# The bundle must carry this checkout's backend, not a wheel uv cached from an
# earlier state of it: the same files with the same bytes, in both directions.
# The wheel is src/hagig plus the force-included Seatbelt profile
# (backend/pyproject.toml). Bytecode and editor or Finder leftovers, which the
# wheel build ignores, are not compared.
package="$root/backend/src/hagig"
[ -d "$package" ] || fail 'backend/src/hagig is missing from this checkout.'
same_files() {
    local file other list="$stage/backend-files"
    find "$1" -type f ! -path '*/__pycache__/*' ! -name '*.py[cod]' ! -name '.*' \
        ! -name '*.swp' ! -name '*.swo' ! -name '*~' -print0 > "$list" ||
        fail 'Could not list the backend files to compare; nothing was published.'
    while IFS= read -r -d '' file; do
        other="$2/${file#"$1"/}"
        if [ "$other" = "$package/seatbelt-v1.sb" ]; then other="$root/backend/src/launcher/seatbelt-v1.sb"; fi
        cmp -s "$file" "$other" ||
            fail "The bundled backend and this checkout differ at hagig/${file#"$1"/}; nothing was published."
    done < "$list"
    rm -f "$list"
}
same_files "$package" "$site/hagig"
same_files "$site/hagig" "$package"
# Not in the checkout (which carries every engine): this bundle's build mode.
printf '{"mode": "%s", "engines": %s}\n' "$mode" "$engines" > "$site/hagig/build.json"
interpreter="$python/bin/python$version"
# Precompile everything so no process writes __pycache__ into the signed bundle.
# Unchecked hashes stay valid however the copy changes file times. Strip the
# staging prefix from recorded source names (import fixes them up on load), so
# no file names the build path.
"$interpreter" -I -m compileall -q -f -j 0 --invalidation-mode unchecked-hash \
    -s "$python" -p /hagig-bundle "$python/lib/python$version"
"$interpreter" -I -c 'import hagig.cli, hagig.server, hagig.worker
from importlib.resources import files
from hagig.launcher import SEATBELT_PROFILE
assert SEATBELT_PROFILE.is_file(), "Seatbelt profile missing from the environment"
manifests = {p.name for p in (files("hagig") / "manifests").iterdir() if p.name.endswith(".json")}
assert manifests == {"qwen3-asr-0.6b.json", "qwen3-asr-1.7b.json", "whisper-large-v3-turbo.json"}, manifests'
# A remote build must not carry the local inference stacks at all.
"$interpreter" -I -c 'import importlib.util, sys
from hagig.build import included_engines
mode, want = sys.argv[1], set(sys.argv[2].split())
assert included_engines() == want, included_engines()
stacks = [n for n in ("torch", "transformers", "mlx", "mlx_whisper") if importlib.util.find_spec(n)]
assert (stacks == []) == (mode == "remote"), stacks' "$mode" "$(printf '%s' "$engines" | tr -d '[]",')"

helper="$app/Contents/Helpers/hagig"
cat > "$helper" <<'HELPER'
#!/bin/sh
# The Hagig CLI paired with this app, generated by clients/macos/bundle.sh. Runs
# the bundled interpreter relative to this file; never uv, PATH or a checkout.
unset CDPATH
# Follow links to this file, such as Homebrew's in its bin directory.
self=$(/usr/bin/readlink -f -- "$0") || exit 1
contents=$(cd -P -- "${self%/*}/.." && pwd -P) || exit 1
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
exec "$contents/Resources/python/bin/python@VERSION@" -I -B -c 'from hagig.cli import app; app(prog_name="hagig")' "$@"
HELPER
template=$(< "$helper")
printf '%s\n' "${template//@VERSION@/$version}" > "$helper"
chmod 755 "$app/Contents/MacOS/HagigShell" "$app/Contents/Helpers/hagig"
# The Python package carries no license text of its own.
cp "$root/LICENSE" "$app/Contents/Resources/LICENSE"
# A redistributed bundle must carry the licence texts of what it contains:
# Python itself, every installed distribution (from its own metadata) and the
# Swift packages compiled into HagigShell (from SwiftPM's checkouts).
notices="$app/Contents/Resources/THIRD-PARTY-NOTICES.txt"
"$interpreter" -I - "$notices" "$mac/.build/checkouts" <<'PY' || fail 'Could not write the third-party notices.'
import re, sys
from importlib.metadata import distributions
from pathlib import Path

LICENCE = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|COPYRIGHT|AUTHORS)", re.I)
out, checkouts = Path(sys.argv[1]), Path(sys.argv[2])
parts = ["Third-party software bundled in Hagig.app. Hagig's own licence is LICENSE."]

def section(title, texts):
    parts.append("=" * 78 + f"\n{title}\n" + "=" * 78)
    parts.extend(texts or ["(no licence file shipped; see the project's own distribution)"])

python = Path(sys.base_prefix) / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "LICENSE.txt"
section(f"Python {sys.version.split()[0]}", [python.read_text(encoding="utf-8")])
for dist in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
    name = dist.metadata["Name"]
    if name == "hagig":
        continue
    declared = dist.metadata.get("License-Expression") or (dist.metadata.get("License") or "").split("\n")[0]
    files = [f for f in dist.files or () if LICENCE.match(f.name) and ".dist-info" in str(f)]
    section(f"{name} {dist.version}" + (f" ({declared})" if declared else ""),
            [f.locate().read_text(encoding="utf-8", errors="replace") for f in sorted(files, key=str)])
swift = sorted(p for p in checkouts.glob("*/*") if p.is_file() and LICENCE.match(p.name))
if not swift:
    sys.exit("no Swift package licences in " + str(checkouts))
for path in swift:
    section(f"Swift package {path.parent.name}", [path.read_text(encoding="utf-8", errors="replace")])
out.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
PY
# CFBundleIconFile: the icon macOS shows in the microphone prompt and Finder.
cp "$mac/Resources/Hagig.icns" "$app/Contents/Resources/Hagig.icns"
cp "$mac/Info.plist" "$app/Contents/Info.plist"
if [ -n "${HAGIG_VERSION:-}" ]; then
    plutil -replace CFBundleShortVersionString -string "$HAGIG_VERSION" "$app/Contents/Info.plist"
    plutil -replace CFBundleVersion -string "$HAGIG_VERSION" "$app/Contents/Info.plist"
fi
plutil -lint "$app/Contents/Info.plist"

# Ad-hoc sign nested code inside-out (every Mach-O library and executable, then
# the helper and shell, then the app); never use --deep to paper over mistakes.
machos=()
while IFS= read -r -d '' file; do
    case "$(file -b "$file")" in Mach-O*) machos+=("$file") ;; esac
done < <(find "$python" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0)
[ "${#machos[@]}" -gt 0 ] || fail 'No interpreter code found to sign.'
# Some wheels keep their build machine's absolute loader search paths (scipy:
# /opt/homebrew/Cellar/gcc@13/...). They resolve nothing the bundle needs, and on
# a Mac with Homebrew they name user-writable directories a library could be
# planted in. Keep only bundle-relative and sealed system-volume search paths.
# Xcode 27's Swift links the shell with search paths into the toolchain (and a
# cryptex mount) for back-deployed libraries such as libswiftCompatibilitySpan;
# macOS 26 and later carry them in /usr/lib/swift, which stays.
for file in "${machos[@]}" "$app/Contents/MacOS/HagigShell"; do
    while read -r rpath; do
        case "$rpath" in
            @loader_path*|@executable_path*|/usr/lib|/usr/lib/*|/System/Library/*) ;;
            *) echo "Removing build-host loader search path $rpath from ${file#"$python"/}"
               install_name_tool -delete_rpath "$rpath" "$file" ;;
        esac
    done < <(otool -l -arch arm64 "$file" | awk '/cmd LC_RPATH/ { path = 1; next } path && $1 == "path" { print $2; path = 0 }')
done
codesign --force --sign - --timestamp=none "${machos[@]}"
codesign --force --sign - --timestamp=none "$app/Contents/Helpers/hagig" "$app/Contents/MacOS/HagigShell"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --deep --strict "$app"
# mkdir is exclusive: even a newly appeared output must not be overwritten/nested.
mkdir "$output"
mv "$app/Contents" "$output/Contents"
echo "Built experimental $mode bundle (not adoption/physical-Mac acceptance): $output"
if [ "$action" = run ]; then open "$output"; fi
