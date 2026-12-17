# Hagig

**Think aloud, keep coding.**

Hagig is a privacy-first, local voice-to-text app for dictating instructions to
coding agents. Click the microphone in the macOS menu bar, say what you want, and
Hagig transcribes it on your Mac. You review and edit the text, copy it, and paste
it into Ghostty, Amp or any other tool yourself. By default audio never leaves
your machine, and nothing is kept after you dismiss it. An optional, off-by-default
[external mode](#external-transcription-opt-in) sends recordings to a
speech-to-text API you choose instead.

**Hagig is available through Homebrew** from
[mattjmcnaughton/homebrew-tap](https://github.com/mattjmcnaughton/homebrew-tap),
for Apple Silicon Macs on macOS 15 or later. No Xcode needed:

```sh
brew install --cask mattjmcnaughton/tap/hagig          # transcribes on your Mac
brew install --cask mattjmcnaughton/tap/hagig-remote   # external speech-to-text API only
```

macOS blocks the first launch because the app is not notarized; approve it
once as described in [Install a release](#install-a-release-no-xcode).

> [!WARNING]
> Hagig is an **experimental development build**, not an accepted alpha.
> Releases are [unnotarized DMGs and a Homebrew cask](#install-a-release-no-xcode)
> that macOS blocks until you approve them. It has run end to end on hosted
> macOS machines, but not yet been accepted on a physical Mac. See
> [Project status](#project-status).

<table>
  <tr>
    <td align="center" valign="top" width="50%"><img src="docs/images/ready.png" alt="Hagig ready to record: a Record button under the heading Ready when you are"><br><em>Ready: click Record and speak</em></td>
    <td align="center" valign="top" width="50%"><img src="docs/images/recording.png" alt="Hagig listening: elapsed time 0:12, a live level trace, Cancel and Stop buttons"><br><em>Listening: your microphone's level and elapsed time</em></td>
  </tr>
  <tr>
    <td align="center" valign="top"><img src="docs/images/review.png" alt="Hagig review: an editable transcript with Dismiss and Copy all buttons"><br><em>Review: edit the transcript, then Copy all</em></td>
    <td align="center" valign="top"><img src="docs/images/model-missing.png" alt="Hagig setup help: Model not installed, with the install command to copy"><br><em>Setup help: each problem shows the step that fixes it</em></td>
  </tr>
  <tr>
    <td align="center" valign="top"><img src="docs/images/recording-dark.png" alt="Hagig listening in dark mode: elapsed time, a live level trace, Cancel and Stop buttons"><br><em>Dark mode: listening</em></td>
    <td align="center" valign="top"><img src="docs/images/review-dark.png" alt="Hagig review in dark mode: an editable transcript with Dismiss and Copy all buttons"><br><em>Dark mode: review</em></td>
  </tr>
</table>

*Rendered from the app's own SwiftUI views with the repository's screenshot
harness (`swift run HagigScreenshots states`) and sample text. In the app the
surface appears in a menu-bar popover and follows the system appearance.*

## Quick start

1. **Install:** `brew install --cask mattjmcnaughton/tap/hagig`
   ([no Xcode needed](#install-a-release-no-xcode)), or build it:
   `just build`, then `just install` (needs Xcode, uv and just; see
   [Installation](#installation)). The first time, choose a model from the
   menu-bar microphone's download button.
2. **Dictate from the keyboard:**
   1. In your terminal or browser, hold **⌃⌥Space** and speak; release to
      transcribe. Or tap to start and tap again to stop. **⌃⌥Esc** cancels.
   2. The transcript opens in a small panel; your app stays in front.
   3. Edit it if needed.
   4. **⌘⇧C** copies it and closes the panel. ⌘A then ⌘C (the whole
      transcript) also closes it; copying part of it leaves the panel open.
      **⌘⇧D** discards it.
   5. Press ⌘V where you were and submit yourself. Hagig never pastes or
      presses Return.

| Key | Does | |
| --- | --- | --- |
| ⌃⌥Space | Hold to talk, or tap to start/stop | default, configurable |
| ⌃⌥Esc | Cancel recording or transcription | default, configurable |
| ⌘⇧C | Copy all and close (in review) | default, configurable |
| ⌘⇧D | Dismiss (in review) | default, configurable |

- **Shortcuts:** change them in Settings, or `[shortcuts]` in
  [`config.toml`](#configuration).
- **Start at login:** turn on **Open at login** in Settings.
- **Logs:** `~/.local/state/hagig/logs` (`just logs`); see [Logs](#logs).
- **Update:** `git pull && just build && just install`.
- **Remove everything:** `just uninstall` ([details](#updating-and-uninstalling)).

## Features

- **Local transcription.** Speech is recognized on your Mac with
  [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-0.6B-hf) or
  [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo)
  (through Apple's MLX). No account, telemetry or upload.
- **Optional external API.** If you explicitly choose it, Hagig sends each
  recording to OpenAI, OpenRouter or another OpenAI-compatible
  `/v1/audio/transcriptions` server instead, with no model download. While it
  is on, the popover shows an orange **External** badge.
- **Review before anything leaves Hagig.** The transcript opens in an editor
  (standard or bounded Vim keys). Nothing is pasted or submitted for you.
- **Vocabulary biasing.** List project names and jargon so they come out right.
- **Nothing kept.** Audio is held in memory only while you record; transcripts are
  not saved to disk or logs.
- **Isolated inference.** The model runs in a separate worker process that macOS
  blocks from the network by default.

English only for now. Hagig is built for spoken instructions, not for dictating
source code character by character.

## Requirements

- A Mac with **Apple Silicon** (M1 or later), running macOS 15.3 or later.
- **Xcode 16.4 or 27.2.** The build script accepts only these two versions;
  they can sit beside other Xcode versions. Apple supports 16.4 on macOS 15.3
  through 26.1.x and 27.2 on macOS 26.6 or later, so a Mac on macOS 26.2 to
  26.5.x cannot build Hagig; update macOS first. Built with 27.2, the app
  uses the Liquid Glass look and needs macOS 26 or later.
- **[uv](https://docs.astral.sh/uv/)**, to build the bundled Python backend (CI
  uses 0.12.9).
- **[just](https://just.systems)**, which runs the build, install and uninstall
  recipes in the repository's `justfile`.
- About 1.5 GB of disk for the app (it bundles Python, PyTorch and MLX), plus
  1.5–4 GB for a model. The external-only build (`just build-remote`) is about
  160 MB and needs no model.

## Installation

Hagig is a self-contained `Hagig.app` that carries its own Python, so running
it needs no Xcode, Python or uv. Install a release, or build it from source.

### Install a release (no Xcode)

Releases need an Apple Silicon Mac on macOS 15 or later. Each comes in two
builds:

| Cask | DMG | Download / installed | What it does |
| --- | --- | --- | --- |
| `hagig` | `Hagig-X.Y.Z-arm64.dmg` | about 380 MB / 1.5 GB | Transcribes on your Mac, with the opt-in external mode too |
| `hagig-remote` | `Hagig-Remote-X.Y.Z-arm64.dmg` | about 55 MB / 160 MB | External API only: no local models, no PyTorch or MLX |

With Homebrew, which also puts `hagig` on your `PATH`:

```sh
brew install --cask mattjmcnaughton/tap/hagig     # or mattjmcnaughton/tap/hagig-remote
```

Installing by its full name trusts only that cask from the tap. Without Homebrew,
download the DMG from [Releases](https://github.com/mattjmcnaughton/hagig/releases),
check it against its `.sha256` file (`shasum -a 256 -c Hagig-X.Y.Z-arm64.dmg.sha256`),
open it and drag Hagig into Applications.

**macOS blocks the first launch.** Releases are signed ad hoc and not notarized
by Apple, because that needs a paid Apple Developer account. Opening Hagig shows
**“Hagig” Not Opened: Apple could not verify “Hagig” is free of malware**.
Choose **Done**, then either:

- Open **System Settings › Privacy & Security**, scroll to Security, click
  **“Hagig” was blocked to protect your Mac.**, choose **Open Anyway** and enter
  your password. The row stays for about an hour after the blocked launch.
  Control-click › Open no longer gets past this on current macOS.
- Or, if you trust this build, remove the download's quarantine flag, which
  skips Gatekeeper's check for this copy only:

  ```sh
  xattr -dr com.apple.quarantine /Applications/Hagig.app
  ```

After either, Hagig opens normally. The `hagig` command works without either step.

**Microphone access resets after each update.** An ad-hoc-signed app's identity
is its exact code, so each new version is a new app to macOS. It asks for the
microphone again on the first recording, and each update must be approved
again as above. `brew upgrade` reopens Hagig, so the block appears right away;
choose **Done**, then approve it.

Continue at [Download a model from the app](#4-download-a-model-from-the-app)
(the `hagig-remote` build skips that: choose an API under Settings ›
Transcription instead).

To build from source instead, follow steps 1 to 3.

### 1. Install the tools

Install Xcode 16.4 or 27.2 from [Apple's downloads page](https://developer.apple.com/download/all/?q=xcode)
(or with [`xcodes`](https://github.com/XcodesOrg/xcodes)), and open it once so it
finishes installing its components. Then install uv and
[just](https://just.systems):

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh   # or: brew install uv
brew install just
```

### 2. Build and install the app

```sh
git clone https://github.com/mattjmcnaughton/hagig.git
cd hagig
just build
just install
```

`just build` writes `clients/macos/.build/Hagig.app` with both local engines
and the opt-in external mode. `just build-local` leaves external transcription
out entirely; `just build-remote` leaves out PyTorch, transformers, MLX and
every local model, for a Mac that will only use an external API. The build
downloads the locked Python packages from PyPI, a Python runtime through uv
(from Astral's `releases.astral.sh` by default) and the Swift packages from
GitHub, which are its only network steps, and takes several minutes the first
time. It uses `/Applications/Xcode_16.4.app` if that exists, otherwise the
Xcode that `xcode-select -p` shows. To pick one, prefix the command, for example
`DEVELOPER_DIR=/Applications/Xcode_27.2.app/Contents/Developer just build`.

`just install` moves the build to `~/Applications/Hagig.app` and opens it. Run
Hagig from there, not from the clone, so it stays at one path across updates.
To install into `/Applications` instead, use
`HAGIG_INSTALL_DIR=/Applications just install`, and set the same variable for the
other recipes.

### 3. Launch

`just install` opens Hagig, and so does `just open` later. A microphone appears in
the menu bar. macOS asks for microphone access the first time you record.
Because the app is signed ad hoc, macOS asks again after each update.

To start Hagig when you log in, turn on **Open at login** in Settings.

### 4. Download a model from the app

Click the menu-bar microphone, then the download button (or **Record**, which
offers **Choose a model…** when none is set up). **Speech models** lists every
model Hagig supports:

| Model | Engine | Download | Notes |
| --- | --- | --- | --- |
| Qwen3-ASR 0.6B | Qwen3-ASR (PyTorch) | ~1.6 GB | Good starting point |
| Qwen3-ASR 1.7B | Qwen3-ASR (PyTorch) | ~4.1 GB | Larger Qwen model |
| Whisper large-v3 turbo | Whisper (MLX) | ~1.6 GB | Runs on the GPU through MLX; converted on install |

Choose **Download…** on one. Hagig shows what it will fetch, from where and how
much, and downloads only after you choose **Download**. That is the one network
step; Hagig never downloads a model on its own. The row shows progress, and
**Cancel** stops it without changing anything already installed. A failed
download says why and offers **Retry**.

The first model you download becomes the one in use, so no settings file has to
be written by hand. Models are pinned to exact revisions, checked against
recorded SHA-256 hashes and stored in `~/.local/share/hagig/models/`.

## Usage

1. Click the menu-bar microphone and choose **Record** (or press Return).
2. Speak. Choose **Stop** (Return) to transcribe, or **Cancel** (Escape) to
   discard. Recording stops at five minutes, with a warning at 4:45.
3. Edit the transcript if needed, then **Copy all** (⌘⇧C) or **Dismiss** (⌘⇧D);
   both chords are configurable.
4. Switch to your terminal or browser, paste and submit yourself.

### From the keyboard, in any app

The steps are in [Quick start](#quick-start). The panel appears near the top of
the screen; your app stays in front and keeps your typing while you record.
Hagig never pastes, presses Return or looks at the app you are in, and the
shortcuts need no Accessibility or Input Monitoring permission. Clicking the
menu-bar icon while the panel shows moves it into the popover.

Copy uses the macOS current-device-only option, so the text is not shared to your
other devices through Universal Clipboard. The menu-bar icon shows whether Hagig is
recording or transcribing. Right-click it to quit.

## Configuration

Open **Settings** (the gear in the popover) to choose the model in use, the
review editor (Standard or Vim), vocabulary terms that bias transcription toward
names and jargon, and whether the transcription worker's network is blocked by
macOS (on by default), and the shortcuts: record and cancel (global), and
Copy all and Dismiss (only while a transcript is in review). **Save** validates
them, writes them, and applies them to the next recording; shortcuts change at
once. If another app already uses a shortcut, Settings says so. Switching models
is the **Use** button in **Speech models**. **Open at login** (also in Settings)
applies immediately; macOS may ask you to allow it in System Settings › Login Items.

They live in `~/.config/hagig/config.toml` (or `$XDG_CONFIG_HOME/hagig/config.toml`),
which you can also edit by hand. Saving from the app rewrites the file without its
comments. Only `[model] id` is required:

```toml
[model]
id = "qwen3-asr-0.6b"   # or "qwen3-asr-1.7b", "whisper-large-v3-turbo"

[editor]
mode = "standard"       # or "vim" for bounded Vim editing in review

[vocabulary]
terms = ["Hagig", "Ghostty", "Qwen", "Amp"]   # names and jargon to bias toward

[inference]
network_isolation = "required"   # default; "disabled" explicitly opts out

[shortcuts]
record = "ctrl+option+space"     # default; global
cancel = "ctrl+option+escape"    # default; global
copy = "cmd+shift+c"             # default; Copy all and close, in review only
dismiss = "cmd+shift+d"          # default; Dismiss, in review only
```

A shortcut is one or more of `cmd`, `ctrl`, `option` and `shift` plus one key:
`a`–`z`, `0`–`9`, `f1`–`f12`, `space`, `return`, `tab`, `escape`, `minus`,
`equal`, `comma`, `period`, `slash` or `semicolon`, joined by `+` in lowercase.
Keys are positions on a US keyboard, whatever your layout. All four must differ.
Give `copy` and `dismiss` a `cmd` chord: without one the review editor (for
example its Vim keys) may take the key first.

Hagig runs a small per-user transcription service that stays warm after the app
quits. It reads settings when it starts. Saving in the app restarts it when it is
idle; after editing the file by hand, restart it yourself:

```sh
just stop
```

The app starts it again on the next recording. The bundle's `hagig` helper offers
`model list`, `model install <id>`, `settings show|set` and `key set|remove` for
scripting.

### External transcription (opt-in)

Local transcription is the default and needs no account. To use a hosted
speech-to-text API instead, open **Settings**, choose **External API** under
Transcription, pick a provider and save an API key. Settings then says, in
orange, where audio goes; the popover header shows **External · provider**,
and the menu-bar tooltip says so too.

| Provider | Address | Default model |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `gpt-transcribe` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/whisper-large-v3-turbo` |
| Custom | any `https://` URL, or `http://` to `localhost`/`127.0.0.1`/`::1` | required |

Hagig sends one `POST <address>/audio/transcriptions` per recording: the
recording as 16 kHz WAV, the model, `language=en` and, only when **Also send
vocabulary as a hint** is on, your vocabulary as `prompt`. OpenRouter uses the
same path as OpenAI; its own format is base64 JSON, but it also accepts this
OpenAI-style multipart upload (up to 25 MB; five minutes of Hagig audio is
under 10 MB). Whether a model honours `prompt` depends on the provider.

Settings' **Model** menu suggests a few models per provider and says under
**Also send vocabulary as a hint** whether the chosen one uses the vocabulary.
**Other…** takes any model name the provider accepts, and a name already in
the settings file that is not a suggestion stays as written.

| Provider | Suggested model | Uses the vocabulary |
| --- | --- | --- |
| OpenAI | `gpt-transcribe` (default) | yes |
| OpenRouter | `openai/whisper-large-v3-turbo` (default) | only when OpenRouter routes it to Groq |
| OpenRouter | `openai/gpt-transcribe` | yes |
| OpenRouter | `microsoft/mai-transcribe-2.5` | no |
| OpenRouter | `mistralai/voxtral-mini-transcribe-3-0` | no |

OpenRouter passes `prompt` on only to OpenAI, Azure OpenAI, Groq, Together
and Alibaba endpoints; most other models take `keyterms[]`, which Hagig does
not send. OpenAI's older transcription models shut down on 26 February 2027,
so only `gpt-transcribe` is suggested for it.

The API key is stored in your login Keychain (service
`com.mattjmcnaughton.hagig.api-key`, one item per provider), never in the
settings file or logs. Settings shows only whether one is saved, with
**Replace…** and **Remove**. `just uninstall` deletes every saved key. From a
terminal:

```sh
read -rs KEY && printf '%s\n' "$KEY" | hagig key set openrouter; unset KEY
hagig key remove openrouter
```

```toml
[transcription]
mode = "external"        # default "local"
provider = "openrouter"  # "openai", "openrouter" or "custom"
# base_url = "https://example.com/v1"   # custom only
# model = "openai/whisper-large-v3"     # optional for presets
send_vocabulary = false  # default; true sends [vocabulary] terms as the prompt
```

`[model] id` is not needed in external mode. External mode never falls back:
offline, a refused key or a provider error each ends the recording with its
own message, and nothing is transcribed on your Mac instead and nothing is
downloaded. Switch back to **On this Mac** to transcribe locally again.

### Logs

The app and the service each keep a log in `~/.local/state/hagig/logs/` (or
`$XDG_STATE_HOME/hagig/logs/`): `app.log` and `server.log`. Settings shows the
folder with **Show in Finder**, and `just logs` opens it. Each line is a fixed
event (recording started, request completed, worker exited, a failure's stable
code, a duration) and never contains transcripts, audio, vocabulary, settings
or file paths. Each file is kept under about 1 MiB, with one older copy
(`.1`). The transcription worker's own output is discarded.

### Transcribing audio files

The same helper is a command-line client of the service:

```sh
HAGIG="$HOME/Applications/Hagig.app/Contents/Helpers/hagig"
"$HAGIG" transcribe recording.wav   # prints the transcript
"$HAGIG" status                     # service status, or "stopped"
"$HAGIG" stop                       # stop the service and its worker
```

`transcribe` accepts 16-bit or 32-bit float PCM WAV, mono or stereo, at 16, 44.1
or 48 kHz, up to five minutes long.

## Updating and uninstalling

### A release

`brew upgrade --cask hagig` quits Hagig, stops its service with the old
version's own `hagig stop`, installs the new version and reopens it. Approve
the new version as on [first install](#install-a-release-no-xcode). For a DMG,
quit Hagig, run `hagig stop` (or
`/Applications/Hagig.app/Contents/Helpers/hagig stop`), then drag the new
version into Applications to replace it.

`brew uninstall --cask hagig` does the same quit and stop, then removes the app
and the `hagig` link; it keeps your settings, models and logs.
`brew uninstall --zap --cask hagig` also deletes your saved API keys from the
Keychain and the service's runtime folder, and moves `~/.config/hagig`,
`~/.local/share/hagig` (the models) and `~/.local/state/hagig` to the Trash;
empty it to free the space. Neither turns off **Open at login** or resets
microphone access, which a cask cannot do: turn Open at login off in Settings
before uninstalling (macOS lets only the app remove its own login item), and
run `tccutil reset Microphone com.mattjmcnaughton.hagig` before removing the
app.

Without Homebrew, quit Hagig and use its own helper, then delete the app:

```sh
H=/Applications/Hagig.app/Contents/Helpers/hagig
for p in openai openrouter custom; do "$H" key remove "$p"; done
"$H" uninstall      # stops the service; removes settings, models, logs, runtime files
tccutil reset Microphone com.mattjmcnaughton.hagig
rm -rf /Applications/Hagig.app
```

### A build from source

To update, pull and rebuild, then install over the running copy:

```sh
git pull
just build
just install
```

`just install` quits Hagig and stops its service before replacing the app, then
opens the new one. Your settings, models and **Open at login** carry over. The
replaced app is kept as `clients/macos/.build/Hagig.previous.app` until the next
install. To roll back, quit Hagig, run `just stop`, then replace
`~/Applications/Hagig.app` with that copy.

To uninstall, run:

```sh
just uninstall
```

It lists everything it will remove and asks once. Then it turns off **Open at
login**, quits Hagig, stops the service, resets its microphone access and
deletes:

| What | Where |
| --- | --- |
| The app | `~/Applications/Hagig.app`, plus any builds in `clients/macos/.build/` |
| Settings | `~/.config/hagig` |
| Models (1.5–4 GB each; none in the external-only build) | `~/.local/share/hagig` |
| Logs | `~/.local/state/hagig` |
| Service runtime files | `hagig` in your per-user temporary folder, or in `$XDG_RUNTIME_DIR` if you set it |
| API keys for external transcription | Login Keychain, service `com.mattjmcnaughton.hagig.api-key` (openai, openrouter and custom) |

It leaves alone the clone, uv's download cache (`~/.cache/uv`) and the Python
uv downloaded (`~/.local/share/uv/python`), which other projects may use, and
a small graphics cache macOS creates for the app
(`$(getconf DARWIN_USER_CACHE_DIR)com.mattjmcnaughton.hagig`). Delete those
yourself if you want them gone.

### Running `hagig` without the full path

The Homebrew cask links `hagig` into Homebrew's `bin`. Otherwise link it into
a directory on your `PATH` yourself; the helper follows the link back to the
app, for example:

```sh
ln -s "$HOME/Applications/Hagig.app/Contents/Helpers/hagig" ~/.local/bin/hagig
```

### Publishing a release (maintainers)

Two separate steps: publish the DMGs, then point the casks at them.

**1. Publish the DMGs.** A version tag runs `.github/workflows/release.yml` on a
GitHub-hosted Mac. It builds both apps with that version, packages each with
`clients/macos/package-dmg.sh` (DMG and `.sha256`), checks both with
`clients/macos/smoke-dmg.sh` and uploads them as a workflow artifact. The
workflow has read-only permissions, so creating the release is manual:

```sh
git tag v0.1.0 && git push origin v0.1.0
gh run download <run-id> -n hagig-v0.1.0 -D dist
gh release create v0.1.0 --draft --prerelease --title "Hagig 0.1.0" \
  dist/*.dmg dist/*.sha256
# Check the draft, then publish it.
```

Locally, `HAGIG_VERSION=0.1.0 just build` (or `build-remote`) then `just dmg`
writes the same files to `clients/macos/.build/release/`.

**2. Update the tap.** From a checkout of
[mattjmcnaughton/homebrew-tap](https://github.com/mattjmcnaughton/homebrew-tap),
write each cask from the published release. `write-cask.sh` downloads the DMG
and its `.sha256` from the release, refuses a mismatch, and writes
`Casks/hagig.rb` or `Casks/hagig-remote.rb`; it never commits:

```sh
just cask 0.1.0 full ~/src/homebrew-tap
just cask 0.1.0 remote ~/src/homebrew-tap
cd ~/src/homebrew-tap && git add Casks && git commit -m "hagig 0.1.0" && git push
```

## Privacy

In the default local mode, dictation works offline, with no telemetry, uploads
or automatic downloads. Building the app and a model download you confirm are the only steps that use
the network. Hagig does not save recordings or transcripts, and keeps your
vocabulary out of logs and error messages. Inference runs in a separate process
that the macOS sandbox blocks from the network unless you explicitly disable
isolation.

In [external mode](#external-transcription-opt-in), which you must choose
explicitly, each recording's audio (and your vocabulary, only if you also turn
that on) goes to the provider you configured, under that provider's own
retention and privacy terms. Transcripts come back from it. Only a separate,
unsandboxed worker process makes that request, to that one address; the local
worker and its network sandbox are unchanged. Nothing switches to external mode
on its own, and it never falls back to it or from it.

What Hagig cannot control: clipboard managers and the apps you paste into may keep
or transmit the text, and cancelling cannot undo a copy that already happened.

These are the project's [commitments](docs/CONSTITUTION.md). Source inspection,
runtime observation and blocked-network runs have been recorded on hosted macOS
for both engines (see [backend guidance](backend/AGENTS.md#engine-auto-download-audit-49)),
but no dependency has passed its privacy adoption gate, and finite tests cannot
prove absolute privacy.

Deciding whether to install Hagig on a work Mac? The
[security and privacy audit](docs/SECURITY-PRIVACY-AUDIT.md) summarizes the
risks, dependencies and network behavior for you and your security team, with
cited sources.

## Project status

What exists on `main`:

- **macOS app** (#21, #22): menu-bar Record/Stop/Cancel, global record/cancel
  shortcuts with a panel that keeps your app in front (no native evidence yet),
  open at login, live level, editable
  review (standard or Vim), current-device-only Copy, and setup help for a missing
  settings file, missing model, denied microphone and other failures.
- **Python backend** (#43–#45, #47, #49): per-user server on a private Unix
  socket, isolated inference worker, CLI, pinned model installs, and both engines
  running under the macOS sandbox.
- **Local app bundle** (#48, toward #23): `bundle.sh` packs the app, a Python
  interpreter and the backend into one relocatable `Hagig.app`.

Evidence so far: on 2026-11-19 a bundle was driven end to end on a hosted macOS
15.7.5 virtual machine with synthesized speech through a virtual audio device.
Both engines transcribed into review, Copy wrote the edited text, and silence,
Cancel, a missing settings file, a missing model and denied microphone access each
ended in the expected state. The synthetic demo was also checked on hosted macOS
26.3.1; built with Xcode 16.4 the app keeps the pre-Liquid Glass appearance there.

Not yet established: physical-Mac microphone, permission and rebuild behavior;
second-device clipboard locality; model quality; privacy and inference adoption
(#21, #23, #10). Room noise from a real microphone can still produce stray text
(AC9 is partly open). Packaging and releases are tracked in #24.

## How it works

- **Swift macOS app** (`clients/macos/`): menu-bar UI, microphone capture,
  permissions, in-memory editing and Copy.
- **Python server** (`backend/`): one request at a time over HTTP/1.1 on a
  Unix-domain socket protected by file permissions; no TCP listener.
- **Python worker**: runs the speech model in a separate, sandboxed process and
  stays warm between requests.
- **Python CLI**: `hagig`, a sibling client for model installs, audio files and
  controlling the server.

The [MVP product requirements](docs/product/prds/01-mvp.md) own scope and
acceptance, and the [technical design](docs/technical/tdds/01-mvp.md) owns the
protocol, paths and model pins. The [product prototype](docs/product/prototypes/README.md)
is a browser simulation of the reviewed UI concept.

## Contributing

Read [AGENTS.md](AGENTS.md) and the [constitution](docs/CONSTITUTION.md) first.
Developer commands, checks and the kinds of evidence each gives live in the
[macOS guidance](clients/macos/AGENTS.md) and [backend guidance](backend/AGENTS.md).
Linux can run the portable Python checks; macOS is needed for the app, the
sandbox and inference.

## Name

Inspired by Biblical Hebrew הֲגִיג, provisionally associated with murmuring or
musing; the precise wording remains to be verified.

## License

Hagig's own source is licensed under the [MIT License](LICENSE). Third-party
libraries keep their own licenses; every app bundle carries their texts in
`Contents/Resources/THIRD-PARTY-NOTICES.txt` (Python, each bundled Python
package and each Swift package). Models are not bundled; they keep their own
licenses (Qwen3-ASR: Apache-2.0; Whisper: MIT), which Hagig shows before a
download.
