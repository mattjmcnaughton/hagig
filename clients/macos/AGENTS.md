# Native shell and screenshot workflow

## Experimental real client (merged; not accepted dictation)

The #22 editor (PR30) and the #21 capture/socket client (PR32) are merged on main.
The normal shell routes Record/Stop/Cancel to `DictationController`, native
AVAudioEngine/AVAudioConverter capture and the REST API v1 contract in
`backend/PROTOCOL.md` (#44), spoken by `SocketRequest` with swift-server
AsyncHTTPClient over `http+unix://` (#46). Backend and wire changes are owned by
the backend; there is no Swift TOML parser, inference engine or normal-operation
fake fallback. Older synthetic-only descriptions below are historical evidence
notes.

Normal operation requires the paired bundled backend (see the local bundle
below) and an explicitly installed model. There is no controlled-helper
fallback. Hosted integration evidence is not physical-Mac acceptance (#21/#23 remain
open). Resolve `hagig` only at `Contents/Helpers/hagig`. Only when no server
answers on the socket (absent, or stale after a crash) does Swift run that helper
once with `start` (in the bundle, the Python CLI's `start`), then retry status
within the one 5 s startup bound. Helper exit 2 (TDD §9 usage/configuration) shows
the configuration issue. The server's lock owns stale-socket cleanup; Swift never
removes or repairs runtime files. No ambient PATH. Swift computes the socket exactly like
`backend/src/hagig/paths.py`: `$XDG_RUNTIME_DIR/hagig/server.sock` when that base
is an owner-only 0700 directory, otherwise `hagig/server.sock` in
`confstr(_CS_DARWIN_USER_TEMP_DIR)` (never `$TMPDIR`), failing closed when the OS
gives none. It requires a 0700 runtime directory and 0600 socket owned by the
user, rejects symlinked runtime directories, and measures the pathlib-normalized
path against the 104-byte `sun_path` limit.

Per request: `GET /v1/status` (compatibility rule, else `incompatible_api`), then
`POST /v1/requests` before the microphone or any permission prompt, then the
chunked `PUT /v1/requests/{id}/audio` opened at once. A `201` whose
`config_generation`/`model_id` differ from the status, or that arrives after
Cancel, is released with `DELETE` and never captured. Capture streams converted
mono 16 kHz f32le chunks into the open upload as it produces them; no recording
buffer is kept. Warning at 4:45, cap at 5:00; Stop and cap share one completion
path, which ends the body. The client waits up to 125 s after the body ends, and
5 s for status, admission and `DELETE`. Unknown codes and malformed replies are
generic failures, never success; `{"text":""}` is no-speech (no review, no Copy).
An early server response ends the request. Cancel/Escape invalidates main-actor
visibility first, then closes the upload without ending its body and without
waiting for any reply. A failed or empty capture is discarded the same way.
Device/configuration change and revoked access discard the request. Copy/Cut
remain the preserved #22 currentHostOnly routes. After admission the header shows
the display name for the status's `settings.model_id` (an alias this build does
not know is shown as it is) and the name of `settings.language`; before the first
admission it shows neither.

The synthetic editor harness is now explicit:
`swift run HagigShell --synthetic-demo`. Only that flag creates demo controls;
normal launch does not show a fake result or request Accessibility/Input Monitoring.
The owned synthetic interaction driver passes this flag and remains synthetic
editor evidence, not microphone/socket or ordinary uninstrumented acceptance.

Native commands remain `swift build` and `swift test` with Xcode16.4. The package
pins AsyncHTTPClient exactly (1.28.0, the newest release Xcode 16.4's SwiftPM can
load without the tracing packages) with a committed `Package.resolved` that both
Xcode 16.4 and 27.2 must leave unchanged (swift-collections 1.6.x and
swift-async-algorithms 1.1.5; newer async-algorithms pins make Swift 6.2+
rewrite the file); SwiftNIO
and BoringSSL compile from source, so CI jobs allow longer than ten minutes. Tests
exercise controlled admission/late-result cancellation, converter/cap bounds and
an explicit test-only HTTP/1.1 peer on a real Unix socket that serves
`backend/tests/fixtures/rest-v1-fixtures.json` byte for byte (read from the
checkout, never copied into Swift): every client exchange, disconnects, the 5 s
exchange bound, a six-second result, runtime-path rules and both cancel orderings
at the delivery boundary. They use no personal audio/text.
Ready proof remains two shared-view PNGs; the representative gallery is 64 images
(32 states × light/dark): ready, awaiting admission, recording, near limit,
transcribing, fallback, copied, cancelled, no speech, the thirteen issues, the
setup pages (models, model consent, downloading, failed download, settings) and
the external-mode states (ready, awaiting admission, fallback, settings, and
settings on a short screen, which must scroll rather than clip).
Inspect Ready before every representative image, then execute AX/keyboard/pointer
checks and inspect a complete moving-pointer clip. Hosted checks never establish
physical microphone/TCC/grant-denial-rebuild, real inference or second-device
clipboard acceptance. Linux source checks are not native compilation/render proof.
No native #21 evidence is established merely by these source changes.

Read the root guidance, constitution, MVP PRD and TDD. The reviewed UI source is
`docs/product/prototypes/`; its browser checks do not validate this native client.
This is an experimental real-client candidate, not an accepted installed alpha.

## Surface, menu-bar item and setup help

`HagigView` paints no background. The popover supplies the material and shape,
and the view uses only system colours, label styles and stock bordered and
prominent buttons, so each macOS draws it in its own design language and follows
Reduce Transparency, Increase Contrast and the accent colour. Do not add custom
fills, gradients, shadows or a fixed colour scheme to it. The screenshot harness
puts an opaque window-background colour behind the view so the PNGs are legible;
that backdrop is not what a popover looks like, and the harness draws prominent
buttons in their inactive-window style.

- **Level trace.** `MicrophoneCapture` reports one loudness value per converted
  chunk (0 at -55 dBFS, 1 at -10 dBFS) and `Presentation` keeps the newest 44 for
  the current request only. The trace is that capture's own level, never a
  generated animation, and is hidden from assistive technology; the elapsed time
  beside it carries a spoken label. Levels and the start time are cleared when
  the request ends.
- **Keys.** Return is the default action where one exists (Record, Stop, Back to
  ready); Escape cancels while preparing, recording or transcribing. In review
  neither dismisses or copies: Return and Escape belong to the editor, Copy all is
  `[shortcuts] copy` and Dismiss is `[shortcuts] dismiss` (defaults Cmd-Shift-C
  and Cmd-Shift-D; see the review shortcuts below). The review editor is first responder
  when it appears. Standard opens with the insertion point after the text; Vim
  Normal starts on the first character. The mode label is shown only in Vim.
- **Setup help.** A settings error shows the helper's own stderr line when it is
  one short line without control characters (a stable code and the settings
  path, never file content; see `backend/src/hagig/config.py`) and a minimal
  settings file to copy. The helper's stderr is drained while it runs, keeping
  at most 1 KiB, so a long error cannot block its exit. With the paired helper,
  a settings error offers Choose a model and Open Settings, and a missing model
  offers Download a model; without it (the render harness's no-preferences
  path) they show the settings snippet and `'<helper>' model install <id>`. Denied
  microphone access shows Open Microphone Settings. Snippets are copied through
  the same current-host-only writer as the transcript and are never executed.
  `isolation_unavailable` has its own state and is never shown as a settings
  error.
- **Menu-bar item.** `ShellDelegate.reflect` sets the symbol, accessibility value
  and tooltip from the stage; recording is drawn in the system red. The macOS
  microphone prompt closes the transient popover. Only for a Record chosen
  while access was undecided, so that the prompt was shown for that request,
  does the shell show the popover again when the answer leads to recording or
  to the microphone-access state. A popover closed any other way stays closed:
  results, errors and a recording that starts while the user is in another
  application never reopen it or take focus. Opening the popover from the menu
  bar makes Hagig key so the keys above work; the shell never activates another
  application.
- **Icon.** `Resources/AppIcon.svg` is the source. `bash make-icon.sh` renders
  the committed `Resources/Hagig.icns` with sips and iconutil; run it only after
  editing the SVG, then inspect the result. `bundle.sh` copies the committed file
  and never renders.

- **Models and settings (`Preferences`).** The header's download and gear
  buttons, shown only outside a request, replace dictation with Speech models
  or Settings. Both run only the paired helper: `model list --json` and
  `settings show` read; `model install <id> --json` streams progress lines;
  `settings set` takes a JSON object on stdin (vocabulary never in a process
  list). A download starts only from Download on the consent page (model,
  size, source, licence) or Retry on that model's failure. Cancel sends SIGINT,
  which the CLI reports as `interrupted` and leaves earlier installs alone.
  The first download with no model chosen makes it the one in use, so a fresh
  install needs no hand-written file. The backend validates every save and
  restarts an idle server; Swift parses no TOML and keeps no model list. Quit
  interrupts a download in progress.

## Global shortcuts, shortcut panel and login item

Owner-approved 2026-11-22 (PRD and TDD §8). Evidence so far is the hosted run
recorded at the end of this section; physical-Mac acceptance is still open.

- **Registrar.** `HagigShell/GlobalShortcuts.swift` registers `[shortcuts]`
  record and cancel with Carbon `RegisterEventHotKey` on the application event
  target, with press and release handlers. No Accessibility or Input Monitoring
  permission and no key monitor beyond these chords. Normal mode only. At launch
  the shell registers the defaults, then reads `settings show` (offline) and
  re-registers on every settings read, including after Save; an invalid or
  missing value, or a file that does not load, keeps that default. A chord that
  fails to register is shown in Settings ("⌃⌥Space is in use by another app").
- **Grammar and gesture.** `HagigPresentation/Shortcut.swift`: `Shortcut`
  mirrors the backend's grammar (`config.parse_shortcut`) into a virtual key
  code, Carbon modifier mask and a display string; `ShortcutGesture` is the pure
  hold (≥0.35 s) / tap decision. Change the grammar in both places together.
- **Panel.** `ShortcutPanel` is a borderless `.nonactivatingPanel` that can become
  key, floating, on all Spaces and beside full-screen apps, not hiding on
  deactivation, with an `NSVisualEffectView` `.popover` material behind the view
  (HagigView still paints none). There is one `NSHostingController`: the shell
  detaches it from the popover (`contentViewController = nil`) before adding its
  view to the panel, and gives it back before the popover shows, so only one
  `ReviewEditor` and one `attachEditor` binding ever exist. Active stages order
  the panel front without key; review and issues make it key without activating
  Hagig. A successful Copy all (observed through `Presentation.copied`) closes the
  panel and resets; Ready (Dismiss, Back to ready) closes it; Cancelled and No
  speech hide after 1.5 s. A menu-bar click moves the surface to the popover.
  After a key panel closes, the shell activates the application that was
  frontmost when the shortcut started, only if it is no longer frontmost or
  Hagig became active; never any other application. In the hosted run below keys
  returned to Ghostty without it. The microphone-prompt reopen never applies to
  a shortcut-started request. In the panel the Listening line names the
  registered shortcuts instead of Return/Escape, which go to the user's app.
- **Review shortcuts (2026-11-22, no native evidence yet).** `[shortcuts] copy`
  and `dismiss` (`StoredSettings.copyShortcut`/`dismissShortcut`, defaulted
  when absent) are not hot keys: `ReviewShortcuts.swift` turns them into SwiftUI
  `keyboardShortcut`s on Copy all and Dismiss (`Shortcut.keyEquivalent`, a pure
  mapping: letters/digits as themselves, US punctuation characters, `.space`,
  `.return`, `.tab`, `.escape`, F1–F12 as U+F704…U+F70F; and
  `eventModifiers`), with an invalid or unknown value falling back to its
  default. The shell passes them with `HagigView.reviewing(_:)` on each settings
  read, so popover and panel (one view) agree; the harness uses the defaults.
  Tooltips name the chord. Settings edits all four with the parsed glyph beside
  each and disables Save unless they parse and differ pairwise. A chord without
  Cmd may be consumed by the review editor first (Vim keys); unverified natively.
- **Open at login.** `LoginItem` (in `SettingsView.swift`) is an explicit input to
  `HagigView`/`SettingsView`: status, set and open-Login-Items closures. The
  shell supplies `SMAppService.mainApp`; the harness and demo supply
  `LoginItem.inert`. The toggle applies immediately, outside the Save draft, and
  re-reads the real status each time the page shows.

## App log (`app.log`; owner decision 2026-11-22, no native evidence yet)

- **Owner.** `HagigPresentation/AppLog.swift`: `AppLog` (a class, `.inert` for
  the harness, synthetic demo and tests), `AppEvent` (the fixed event names) and
  `AppLogFields`, the closed field set: `code`, `stage`, `source`, `mode`,
  `model` (strings) and `duration_ms`, `count`, `bytes` (integers). Strings must
  be tokens `[A-Za-z0-9_.-]`, at most 64 bytes, else written `unrecognized`;
  `code` keeps only what precedes a `:`, so a helper line's detail (a path, a
  field) never follows it. Each line also has an ISO timestamp, a level
  (`warning` for failures, else `info`) and `event`. Lines are built from these
  values only, so nothing needs escaping.
- **Path.** No Swift path rules: `Preferences.logsDir` comes from
  `settings show`'s `logs_dir`; the shell calls `use(directory:)` when it is
  published. Until then events are dropped, not buffered, so `app_launched` is
  written when the folder is first known. The folder is created like
  `paths.ensure_logs_dir` (0700 `hagig/` and `logs/`; a symlinked, foreign or
  exposed one refused), the file `O_APPEND | O_NOFOLLOW` 0600 and owner-checked.
  Past 1 MiB it is renamed `app.log.1` (replacing it) and reopened. All writes
  run on a private serial queue; every failure is silent. `flush()` waits for
  the queue (at terminate and in tests).
- **Injection.** The shell owns one `AppLog` and passes it to
  `DictationController(presentation:helper:log:)`, `Preferences(run:log:)`,
  `HagigView(log:)` and its `LoginItem` closures; every default is `.inert`.
  Settings shows a Logs row (the folder path, monospaced, and **Show in Finder**
  through the injected `revealLogs` closure, `NSWorkspace.activateFileViewerSelecting`
  in the shell; the harness passes an inert closure so the row renders).
- **Events.** Shell: `app_launched`, `app_terminated`, `shortcuts_registered`
  (count), `shortcut_registration_failed` (stage `record`|`cancel`; never the
  chord), `panel_shown`, `panel_hidden`, `review_copied` (every full copy,
  observed through `Presentation.copied`), `login_item_changed` /
  `login_item_failed` (mode `enabled`|`disabled`). DictationController:
  `recording_started` (source `button`|`shortcut`), `recording_stopped` and
  `recording_auto_stopped` (the 5-minute cap; duration_ms of capture, bytes of
  PCM sent), `recording_cancelled` (stage `admission`|`recording`|
  `transcribing`), `transcription_completed` / `transcription_no_speech`
  (duration_ms from Stop), `dictation_failed` (code: the server or client code,
  `microphone_permission`, `microphone_failed`, `capture_invalid` or
  `unreachable`; stage: the `DemoIssue` shown). HagigView: `review_dismissed`,
  `review_copy_failed`. Preferences: `settings_saved`, `settings_save_failed`
  (code), `model_download_started` / `_finished` / `_failed` (model alias;
  failure code), `api_key_saved` / `api_key_removed` / `api_key_change_failed`
  (code; never the key or provider).
- **Tests.** `AppLogTests` (fields, token sanitising, modes 0600/0700, rotation,
  unwritable or symlinked folder, inert). Not yet compiled or run on macOS.

Hosted run, 2026-11-22, on a macOS 27.2 arm64 VM (Amp Mac satellite, not a
physical Mac or CI) with Xcode 27.2: `swift build` and `swift test` (63 run, 3
skipped, 0 failures); `bundle.sh build`, the bundle moved outside the checkout,
`qwen3-asr-0.6b` installed and speech from `say` routed through BlackHole as the
default input. Keys were synthetic CGEvents from a separate driver app (not a
physical keyboard). Observed with Ghostty frontmost throughout (checked with
`NSWorkspace.frontmostApplication` at each step): hold ⌃⌥Space → Listening in
the panel → release → Transcribing → Review, typing went into the panel's editor,
⌘⇧C closed it and the next ⌘V pasted the edited transcript at Ghostty's prompt;
tap-to-start then tap-to-stop; ⌘⇧D; ⌃⌥Esc → Cancelled, then the panel hid; the
microphone prompt on first use and the microphone-off issue shown in the panel;
a menu-bar click during review moved the edited text into the popover intact;
Settings saved `ctrl+option+r`, after which ⌃⌥R recorded and ⌃⌥Space did not;
Open at login registered (`sfltool dumpbtm`: enabled, allowed). Not checked:
physical keyboard repeat, Secure Input, full-screen Spaces, multiple displays,
a chord already held by another app, Chrome, TCC across rebuilds on a physical
Mac, and login at an actual reboot. ⌘A does not select all in Settings fields
(the accessory app has no Edit menu; this predates the shortcut fields).

## Boundaries

- `HagigPresentation/Presentation.swift`: in-memory presentation/actions, request
  identity guard for simulated late results, and synthetic fixtures. This is not
  authoritative server state, a Swift inference backend, or an IPC implementation.
- `HagigPresentation/HagigView.swift`: reusable real SwiftUI surface. The shell and
  capture executable must use this same view; never duplicate screenshot UI.
- `HagigShell`: AppKit status item/popover, the shortcut registrar and panel, the
  login item, real Record/Stop/Cancel and explicit current-host-only Copy/Cut. Intentional capture requests Microphone permission
  after backend admission. No automatic paste or key injection; a model downloads
  only after the user confirms it on the consent page.
  Demo controls require `--synthetic-demo`.
- `HagigScreenshots`: renders shared views through AppKit `NSHostingView` bitmap
  caching at 2×, including AppKit-backed controls that `ImageRenderer` omits, in
  light/dark appearances with activity animation disabled through the shared
  view's `animateActivity` input. This does not override or test the read-only
  system Reduce Motion setting; the shell always respects that setting.
  Its Copy effect is inert. The copied
  image is a presentation fixture, not evidence of a clipboard operation.
- Swift will own macOS interaction; Python owns server, inference/worker and CLI.
  Do not recreate another thread's uncommitted inference experiments here.

Do not add real user text/audio to fixtures, logs or screenshot artifacts. This is
a PUBLIC repository: Actions logs/artifacts are not a private review channel.
Local clipboard managers can retain explicit Copy content; current-host-only is
not a general retention guarantee.

## Dependency boundaries

Apply the root convention without adding a protocol for every view or model.
`HagigView` receives its Copy closure explicitly, and `Presentation.copy(using:)`
accepts the write effect rather than accessing `NSPasteboard` itself. The shell
supplies the real clipboard writer; the screenshot harness supplies an inert
closure. Preserve this separation. Use a Swift protocol when an effect needs a
cohesive multi-operation contract, not just to wrap a single closure. Substitutes
test presentation outcomes; native clipboard and interaction claims still require
the platform evidence below.

## Commands (macOS required)

From `clients/macos`, with Xcode 16.4 selected:

```sh
export DEVELOPER_DIR=/Applications/Xcode_16.4.app/Contents/Developer
swift build
swift test
swift run HagigShell
swift run HagigScreenshots proof captures
# Only after proof's PNGs have been downloaded and visually inspected:
swift run HagigScreenshots states captures
```

Use `swift run HagigShell --synthetic-demo` for the editor demo. Click the
menu-bar microphone; use Simulate recording → Simulate
release → Simulate result → explicit Copy or Dismiss. Escape cancels active work.
Preview error and Quit live below the shared surface. The demo registers no
global shortcut and never shows the shortcut panel.
Normal `swift run HagigShell` has no paired Contents/Helpers/hagig and must fail
safely, not substitute demo success. Use the bundle for real integration.

## Local bundle (#48): app plus bundled Python backend

Python, managed with uv, owns the server, worker and CLI (`backend/`); Swift owns
the app. `clients/macos/bundle.sh` assembles both into one ignored, ad-hoc-signed
`clients/macos/.build/Hagig.app`. This is bundle feasibility for #23, not its
final recipe or physical-Mac acceptance.

Prerequisites, from the clone root on an Apple Silicon Mac (native arm64 shell):
Xcode 16.4 or 27.2, the only versions `bundle.sh` accepts (Apple supports 16.4 on
macOS 15.3 through 26.1.x and 27.2 on macOS 26.6 or later, so neither
builds on macOS 26.2 to 26.5.x; do not widen the check
without a build, test and transcription run with the new version). Without
`DEVELOPER_DIR` the script uses `/Applications/Xcode_16.4.app` when present,
otherwise the `xcode-select` choice. Also needed: uv (the version `python-backend.yml`
pins, 0.12.9). uv downloads the locked wheels and, when absent, the uv-managed
Python 3.12; that `uv sync` is the build's only network step. The 3.12 patch
release bundled is the one that uv version selects (the smoke prints it). No Homebrew,
`/Applications` copy, certificates or notarization credentials are needed.

```sh
export DEVELOPER_DIR=/Applications/Xcode_16.4.app/Contents/Developer
just build      # bash clients/macos/bundle.sh build; `bundle.sh run` also opens it
just install    # quit, stop the service, move the build to ~/Applications/Hagig.app, open
just open       # open the installed app
just stop       # stop the installed app's shared service
just uninstall  # login item off; app and builds, settings, models, runtime, API keys, microphone grant
```

Layout (paths relative to the bundle):

```text
Hagig.app/Contents/Info.plist
Hagig.app/Contents/MacOS/HagigShell
Hagig.app/Contents/Helpers/hagig                      # sh: execs the interpreter below
Hagig.app/Contents/Resources/LICENSE                  # root LICENSE (the package has none)
Hagig.app/Contents/Resources/THIRD-PARTY-NOTICES.txt  # Python, dist-info and SwiftPM licence texts
Hagig.app/Contents/Resources/Hagig.icns               # CFBundleIconFile, from Resources/
Hagig.app/Contents/Resources/python/bin/python3.12    # uv-managed python-build-standalone
Hagig.app/Contents/Resources/python/lib/python3.12/   # stdlib, precompiled
Hagig.app/Contents/Resources/python/lib/python3.12/site-packages/   # the locked environment
    hagig/ (with seatbelt-v1.sb and manifests/*.json)  torch/ transformers/
    mlx/ mlx_whisper/ numba/ scipy/ fastapi/ uvicorn/ numpy/ ...
```

How it is built, and why:

- `sync_backend` in `bundle.sh` is the one place that picks the environment:
  `UV_PYTHON_PREFERENCE=only-managed uv sync --frozen --no-dev --no-editable
  --refresh-package hagig --extra qwen3-asr --extra mlx-whisper` into a staging
  directory: #47's command plus the flags relocation needs (a wheel install, not
  an editable `.pth` link to the checkout; and only a uv-managed interpreter).
- uv rebuilds its cached wheel of a local project only when `pyproject.toml`
  changes, so without `--refresh-package hagig` a rebuild after editing or
  pulling backend source bundled the earlier backend (observed 2026-11-19). The
  build also compares `backend/src/hagig` with the bundled package in both
  directions, file for file and byte for byte (the force-included Seatbelt
  profile against `src/launcher`; bytecode and editor or Finder leftovers are
  skipped), and publishes nothing on a difference.
- uv environments are not relocatable: a venv's `pyvenv.cfg` records its
  interpreter's absolute path, uv adds a `_virtualenv` shim, and the project's
  `direct_url.json` names the checkout. So the bundle does not ship the venv.
  It copies the managed interpreter itself (python-build-standalone finds its
  prefix from its own location) and copies the venv's `site-packages` into that
  interpreter's own `site-packages`, minus the shim and `direct_url.json`. Every
  Hagig process runs `python -I` (`cli.SERVER_COMMAND`, `launcher.WORKER_COMMAND`),
  which ignores `PYTHON*` variables and the user site and sees exactly those
  packages. `-I` still runs `.pth` files and `sitecustomize`/`usercustomize`, so
  the build refuses any of them, after removing uv's shim and setuptools'
  build-time `distutils-precedence.pth`.
  Headers, docs, build configuration, pip/ensurepip, IDLE, Tcl/Tk and
  the other `bin/` scripts (build-host shebangs) are left out.
- The non-editable install puts the Seatbelt profile inside the package, at
  `site-packages/hagig/seatbelt-v1.sb`, through a hatch wheel `force-include` in
  `backend/pyproject.toml` (a Hagig-owned path, not a generic top-level
  directory). `launcher.SEATBELT_PROFILE` uses that installed copy first and
  falls back to the source tree's `backend/src/launcher/seatbelt-v1.sb`, where
  the file stays, for checkouts. `bundle.sh` refuses to publish without the
  profile, and required mode still fails closed with `isolation_unavailable` if
  neither exists.
- `compileall` with `unchecked-hash` precompiles the stdlib and packages, so no
  process writes `__pycache__` into the signed bundle (the smoke re-verifies the
  seal after a run). Recorded source names use a neutral prefix.
- Signing is local and ad hoc, inside out: every Mach-O file under
  `Resources/python` (the interpreter, `.so` and `.dylib`), then the helper and
  `HagigShell`, then the app, then `codesign --verify --deep --strict`.
  `install_name_tool` removes SwiftPM's `@loader_path` rpath from the shell, and,
  before signing, any absolute loader search path outside `/usr/lib` and
  `/System/Library` from the bundled Python code: some wheels keep their build
  machine's paths (scipy's `_fblas` names `/opt/homebrew/Cellar/gcc@13/...`),
  which on a Mac with Homebrew are user-writable places a library could be
  planted. The build log lists each removal.
  Ad-hoc signing is not Developer ID, notarization, Gatekeeper approval, a TCC
  grant or permission stability across rebuilds, and without the hardened
  runtime it gives no resistance to same-user dyld injection.
- `Contents/Helpers/hagig` resolves `Contents` from its own path after
  following links to it (`/usr/bin/readlink -f`, so Homebrew's `binary` link
  in its `bin` works), sets `UV_OFFLINE=1` and `UV_PYTHON_DOWNLOADS=never` defensively and
  execs `python3.12 -I -B` on `hagig.cli`. It uses no uv, PATH, PYTHONPATH or
  checkout path. The app runs it with `start` only when no server answers; exit 2
  is a configuration error (for example a missing `[model] id`).
- Known build-host residue: python-build-standalone's `_sysconfigdata*.py`
  records the build machine's uv Python directory. Nothing loads it to run
  Hagig (it serves builds); the smoke only rejects references to the checkout.

Configuration and models. `model.id` is required (see `backend/AGENTS.md`):

```toml
# $XDG_CONFIG_HOME/hagig/config.toml (default ~/.config/hagig/config.toml)
[model]
id = "qwen3-asr-0.6b"  # or "qwen3-asr-1.7b"; "whisper-large-v3-turbo" on Apple Silicon
```

Installing a model is a separate explicit network step through the paired CLI,
`.../Contents/Helpers/hagig model install <id>` with one of those three IDs
(#47; models land in `$XDG_DATA_HOME/hagig/models/<id>/current`). The bundle
build asserts it carries the three manifests. `bundle-smoke` installs
`qwen3-asr-0.6b` with the relocated bundle's own helper (a real pinned
download) and the app then transcribes with it (#49); Whisper's install from
the bundle, which runs the MLX conversion with the bundled interpreter, is not
exercised there. Without a model every request answers `model_missing`.

Stop and relaunch. The server is per user and outlives the app. Before
rebuilding or replacing a bundle: Quit the shell, coordinate with other clients
of the same server, then intentionally run that bundle's
`Contents/Helpers/hagig stop` and require success (the builder never stops it).
Move the **whole** stopped bundle aside to an unused path (for example
`clients/macos/.build/Hagig.previous.app`), build again and relaunch with `open`.
Never replace individual files under a live server; keep the old bundle for
rollback and stop the new one before restoring it. An existing output is always
refused (including symlinks). A preexisting `bundle.lock` is refused; after an
interruption, confirm no builder remains, then `rmdir` it. Failed staging is
cleaned. If a client reports `incompatible_api`, stop that server with the build
that started it.

`just install` follows those rules for the installed copy: it quits every
`HagigShell`, stops the service through the installed (or else the built)
helper and requires success, then moves the whole previous install to
`Hagig.previous.app` and the new build into place. `HAGIG_INSTALL_DIR`
(default `~/Applications`) selects the install folder for every recipe. The
login item follows the installed path, so it survives updates. `just uninstall`
asks once, runs the app's `HagigShell --unregister-login-item` (only the app
can unregister its own `SMAppService` login item; macOS keeps the record as
disabled), quits it, runs the helper's `uninstall --yes` (which also deletes
the saved API keys), resets the
microphone grant (before deleting the app: `tccutil` resolves the bundle ID
through it) and deletes the installed app and the builds in `.build`. It
leaves the clone and uv's cache. Verified 2026-11-22 on a hosted macOS 27.2
VM with Xcode 27.2: after `just install` over an install with Open at login
on, the login item still named `~/Applications/Hagig.app` and stayed enabled,
and the new build's Settings showed it on; declining uninstall removed
nothing; confirming left no app, builds, settings, models, runtime directory
or Hagig process, and the login item disabled. The microphone reset could not
be observed there (the image has no per-user TCC database).

Checks:

```sh
python3 clients/macos/test_bundle.py           # Linux/macOS stand-ins, NOT native evidence
bash clients/macos/smoke-bundle.sh /abs/moved/Hagig.app   # macOS, bundle outside the checkout
bash clients/macos/bundle-proof.sh /abs/moved/Hagig.app /abs/new/evidence
```

What each check proves (the scripts own the mechanics):

- `smoke-bundle.sh`, on a bundle moved outside the checkout, under `env -i` with
  private XDG paths and a config setting `model.id`: every Mach-O is signed,
  arm64 and loads only system or bundle-relative paths (search paths may also
  name the sealed system volume, as `llvmlite` does with `/usr/lib`); no `Resources` or
  `Helpers` file names the checkout (the Swift shell may embed source paths as
  diagnostic strings); the helper starts a server that is the bundled
  interpreter and maps no code from elsewhere; `GET /v1/status` answers over the
  socket with `network_isolation: required`; `transcribe speech.wav` answers
  `model_missing`; torch, transformers, scipy, numba, MLX and mlx-whisper import
  from the relocated bundle (loading, not inference); `stop` works; the seal still verifies afterwards; and it
  prints the interpreter version and sizes. Without a model the server never
  launches a worker (`model_missing` is checked first), so the smoke runs the
  server's own `Launcher().argv("required")` and `worker_env` with the bundled
  interpreter: `sandbox-exec -f` the in-bundle profile, then the bundled worker,
  which must write its ready line. That shows the profile resolves and the
  worker starts under it, not network denial or inference.
- `bundle-proof.sh` breaks one property per copy and requires the right refusal:
  a `.pth` link to the checkout (the CLI still runs, so runtime success alone
  would miss it), a missing profile (`isolation_unavailable`), an unsigned
  `pydantic_core` extension (which macOS still loads in this unhardened process,
  so only the build and the smoke enforce signing), a build-host search path
  added to an extension, and no `hagig` package for the app test
  (`serverUnavailable`). The original then passes both checks again.
- `BundledBackendTests` (opt-in: absolute `HAGIG_BUNDLED_APP` and
  `HAGIG_INTEGRATION_WAV`; both unset skips, one set fails) is the app against
  the bundled server: `DictationController` and the real `SocketRequest` start it
  through `Contents/Helpers/hagig`, a file capture streams `speech.wav` through
  the production converter (not a microphone), and the result is the
  `.issue(.modelMissing)` state with no transcript. With `HAGIG_BUNDLED_DATA`
  (the data directory the bundle's helper installed `qwen3-asr-0.6b` into; unset
  skips that one test) the same path ends in review (`.fallback`) with a real
  transcript containing "project", nothing copied, and the server reporting
  `network_isolation: required` with its worker running: real inference in the
  bundled worker under Seatbelt (CPU Qwen). Without `model.id`, the
  helper's exit 2 shows `.issue(.configuration)` and starts no server. Each test
  stops only its own server and prints `BUNDLED_BACKEND_CLEANUP_COMPLETE`.

`macos-build.yml`'s `bundle-smoke` job runs them all on macos-15 after moving the
bundle to `$RUNNER_TEMP/relocated app` and hiding uv's private interpreter and
cache directories, installing `qwen3-asr-0.6b` through the relocated helper
under `env -i` (then re-verifying the seal) before the app tests. `bundle-proof.sh` makes its copies as APFS clones (`cp -c`). It uploads text logs only, never bundle bytes. Hosted runs are
not physical-Mac launch, LaunchServices, TCC, microphone or rebuild-permission
acceptance.

`bash clients/macos/client-proof.sh /absolute/new/evidence` runs preregistered
client-only candidate/mutant/restoration in a disposable worktree with unchanged
tests/digests and identical commands. Existing Xcode/Swift/Python only, no assets;
CI provides the hard timeout. Compile/setup/zero-test failures do not count.
Coverage: admission/late-result guards, auto-stop, PCM cap/warning, failed-capture
discard, status compatibility, the 5 s exchange bound, the 125 s result wait,
DELETE for a late admission, Cancel closing the upload without ending its body,
the first-launch status poll, the upload opening before the permission prompt,
the per-user temp-dir fallback (not `$TMPDIR`), the helper start on a stale
socket, the result wait anchored at the end of the body and unknown codes as
generic failures; not every protocol claim.

Native evidence: [run 40509803030](https://github.com/mattjmcnaughton/hagig/actions/runs/40509803030)
executed build, three passing presentation tests, two Ready renders and 26 state
renders on macOS 15.7.9 arm64 / Xcode 16.4 / Swift 6.1.2. Both Ready PNGs and every
gallery state/appearance were inspected for native controls, readable synthetic
labels, contrast and clipping. The checked-out PR merge ref was
`10689509db97a5ab720c91c9c6161bc427e48de9` for branch head
`2ce42efe8cfd96e6337dff3e92afea452a51514d`. Earlier ImageRenderer output was rejected
because it substituted prohibited-symbol placeholders for native buttons; the
working path uses AppKit hosting/caching. These commands ran on the hosted Mac,
not the Linux orb. Shell interaction, animation and physical-Mac checks remain
unexecuted; still images are not evidence of those behaviors.

Live run, 2026-11-19, on a hosted macOS 15.7.5 arm64 virtual machine with
Xcode 16.4 (not a physical Mac): `bundle.sh build` from this tree, then the
built app driven by pointer and keyboard with synthesized speech played into a
virtual audio device that was also the default input. Observed: Qwen3-ASR 0.6B
and Whisper large-v3 turbo each transcribed into review; an edit followed by
Copy all put the edited text on the clipboard; silence ended in no-speech with
the clipboard unchanged for both engines; Escape while listening and while
transcribing ended in Cancelled with the server idle; no settings file, an
uninstalled model and a settings file whose validation error exceeds a pipe's
capacity each showed their state; the
popover returned after Allow and after Don't Allow on the microphone prompt, and
stayed closed with Finder frontmost when a recording began after the user had
clicked away. The interaction probe's ScreenCaptureKit recorder never reported
ready on that machine, for this tree and for the unchanged parent commit alike,
so `interaction-probe/run.sh` is evidence only from hosted CI. None of this is
physical microphone, TCC-across-rebuilds, second-device clipboard, privacy or
model-quality acceptance.

macOS 26, 2026-11-19, on a hosted macOS 26.3.1 arm64 virtual machine (not a
physical Mac), synthetic demo captured from the running app:

- Built with Xcode 26.3 (Swift 6.2.4), the popover and controls are drawn in
  Liquid Glass. Ready, Listening, Transcribing, Review in both editor modes,
  Cancelled, No speech and the settings, model and microphone states were
  inspected in light and dark with no clipped text. `swift build` and
  `swift test` pass (49 run, 3 skipped, 0 failures).
- Built with Xcode 16.4, which `bundle.sh` and CI pin, the same app keeps the
  earlier appearance on macOS 26: it works, but it is not Liquid Glass. The
  tests pass and `bundle.sh build` succeeded there. Showing Liquid Glass needs a
  build with the macOS 26 SDK, which is an owner decision about the Xcode pin,
  not something to change in passing.
- Two shell defects found there are fixed in `Shell.swift`; keep both. Built
  with the macOS 26 SDK, a hosting controller that resizes its own window grew
  the popover upward over the menu bar, so the popover is sized through
  `sizingOptions = .preferredContentSize`. On macOS 26 with either Xcode, a
  stage set from a task left the popover on Ready because the menu-bar item was
  updated while `@Published` was still delivering the value, so the stage is
  reflected one main-queue turn later (`receive(on:)`).
- With both fixes, under each Xcode: the tests pass, the popover stays under
  the menu-bar item in every state, and a first run without a settings file
  shows "Settings need attention" with the helper's line, twice in a row (the
  Xcode 16.4 bundle; the Xcode 26.3 debug shell without a helper shows
  "Transcription service unavailable").
- Known and cosmetic: with `receive(on:)` the popover's top edge sits 2 to 3
  points lower in the states whose menu-bar symbol is the waveform or the
  triangle, under either Xcode. The arrow stays attached and nothing is
  clipped. The cause was not found.

Reduce Transparency, Increase Contrast, the near-limit and copied states and a
real dictation were not checked on macOS 26.

Xcode 27.2, 2026-11-20, on a hosted macOS 27.2 arm64 virtual machine (Amp Mac
satellite, not a physical Mac or CI), Swift 6.4.2: `swift build -c release`
succeeded with warnings only (implicit strong `self` capture in
`DictationController`), and `swift test` passed (49 run, 3 skipped, 0
failures). `smoke-bundle.sh` first failed: Xcode 27's Swift
links `HagigShell` with search paths into `Xcode_27.2.app`'s toolchain and a
cryptexd mount, for `@rpath/libswiftCompatibilitySpan.dylib`. `bundle.sh` now
strips the shell's search paths by the same rule as the Python code, keeping
`/usr/lib/swift`, where macOS 26 and later carry that library; a 27.2 bundle
therefore needs macOS 26 or later (Xcode 27.2 itself does too). With that,
`bundle.sh build` published a bundle that, moved to `/tmp/moved app`, passed
`smoke-bundle.sh`, installed `qwen3-asr-0.6b` through its helper and
transcribed `backend/tests/fixtures/speech.wav` with `network_isolation:
required`. Launched with `open`, the menu-bar popover showed Ready in Liquid
Glass, attached under the item, nothing clipped. uv was Homebrew's 0.13.6, not
CI's 0.12.9. Not run: `bundle-proof.sh`, `BundledBackendTests`, the other
states and a microphone dictation. CI still builds with Xcode 16.4 only.

Models and settings from the UI, 2026-11-21, on a hosted macOS 27.2 arm64
virtual machine (Amp Mac satellite, not a physical Mac or CI) with Xcode 27.2,
uv 0.12.9: `swift test` passed (55 run, 3 skipped). A `bundle.sh build` bundle,
moved to `/tmp/demo`, started with no settings file and no model data and was
driven only through its popover (System Events clicks; speech from `say` into
BlackHole as the default input), recorded on screen: Record showed Settings
need attention; Choose a model listed all three manifests; Download on Qwen3-ASR
0.6B showed the consent page and nothing existed on disk until Download; the
install finished and wrote a 0600 settings file choosing it; a dictation
transcribed; Settings saved Vim and two vocabulary terms and the next dictation
opened in Vim with no terminal step (the idle server had been stopped);
Whisper large-v3 turbo downloaded, converted, became in use through Use and
transcribed. Downloads ran at several hundred MB/s, so a live Cancel and a
failed download were not captured; Cancel, failure and Retry are covered by
`PreferencesTests` and the rendered states only. Synthesized keystrokes did
not reach the popover's vocabulary editor on that VM; the text was set through
its accessibility value. Not run: `bundle-proof.sh`, Xcode 16.4, a physical
microphone.

## Release packaging (stage 0: ad hoc, not notarized; 2026-12-14)

The owner approved this on 2026-12-14 as the immediate distribution, ahead of
Developer ID signing and notarization. The MVP PRD and TDD were amended on
2026-12-17 to include it. Tagging, publishing a release and each tap change
still need explicit approval.

- `HAGIG_VERSION=X.Y.Z bundle.sh build <mode>` stamps CFBundleShortVersionString
  and CFBundleVersion (three integers only, checked before any tool runs);
  without it the committed `Info.plist` is used.
- `bundle.sh` writes `Contents/Resources/THIRD-PARTY-NOTICES.txt` with the
  bundled interpreter: Python's `LICENSE.txt`, every distribution's licence
  files from its `.dist-info`, and the licence files of SwiftPM's checkouts
  (it fails without any).
- `package-dmg.sh /abs/Hagig.app /abs/out` verifies the seal, `ditto`s the app
  (keeping the xattrs that hold the helper script's signature) beside an
  `/Applications` link, `hdiutil create -format ULFO`, and writes
  `Hagig[-Local|-Remote]-X.Y.Z-arm64.dmg` and its `.sha256`, nothing else. It
  never overwrites. Signing is untouched: a Developer ID stage signs and
  notarizes the app before this step and signs, notarizes and staples the DMG
  after it; names and checksum file stay the same.
- Publishing and the tap are two separate steps (owner decision 2026-12-17).
  `write-cask.sh X.Y.Z full|local|remote /abs/tap-checkout` (`just cask`) works
  only from a published release: it downloads `<dmg>.sha256` and the DMG from
  the `vX.Y.Z` release, requires the DMG to hash to the published value, and
  writes or replaces `Casks/<token>.rb` (`hagig`, `hagig-local`,
  `hagig-remote`). It never commits or pushes the tap. The template lives
  here, not in the tap, because the cask's uninstall and zap steps depend on
  this repo's helper and paths; the tap holds only generated casks.
  `HAGIG_RELEASE_BASE` overrides the download base (tests use `file://`).
- The cask: `conflicts_with` the other two, `depends_on arch: :arm64` and
  `macos: :sequoia` (a cask names only a major release; the bundle's
  `LSMinimumSystemVersion` is 15.3, the README's floor and the release that
  fixed CVE-2025-24119), `binary` link to the helper, `uninstall quit:` then
  `script:` the old bundle's `hagig stop` (Homebrew runs them in that order,
  before removing the app), and a caveat about Gatekeeper and the microphone.
  `zap` runs a `/bin/sh` script (`must_succeed: false`) that deletes the
  Keychain item for each of `openai`, `openrouter` and `custom` with
  `/usr/bin/security` and the runtime folder in `DARWIN_USER_TEMP_DIR`, then
  trashes the three XDG directories. A cask cannot remove the `SMAppService`
  login item (only the app can) or the TCC microphone grant. `brew style` and
  `brew audit --strict` clean with Homebrew 7.0.12. Editing a cask in a tap
  resets `brew trust` for it.
- `smoke-dmg.sh /abs/X.dmg`: checksum, image layout, version, seal and notices
  in the mounted image, the CLI's `status` through a symlink in a bin
  directory, then `smoke-bundle.sh` on a copy `ditto`ed out of it.
- `.github/workflows/release.yml` runs `package-dmg.sh` and `smoke-dmg.sh`
  for both full and remote on a `vX.Y.Z` tag and uploads the DMGs and
  checksums as a workflow artifact, read-only; creating the GitHub release and
  writing the tap are manual (README).

Hosted run, 2026-12-14, Amp Mac satellite (macOS 27.2 arm64 VM, Xcode 27.2, uv
0.12.9, Homebrew 7.0.12), not a physical Mac or CI: remote and full built with
`HAGIG_VERSION=0.1.0`; DMGs 53 MB and 383 MB; both passed `smoke-dmg.sh`
(including torch, transformers and MLX imports from the copy). The remote cask
from a local tap (URL rewritten to `file://`) needed `brew trust`, installed to
`/Applications` with a `hagig` link and every file quarantined (`spctl`:
rejected). `hagig status` worked through the link both over SSH and from a
Terminal.app window before any approval. `open` showed “Hagig” Not Opened;
Privacy & Security listed “Hagig” was blocked to protect your Mac., whose Open
Anyway asked for an administrator password (not entered: unknown on the VM).
After `xattr -dr com.apple.quarantine` the app opened to its menu-bar item.
Uninstall quit the app, ran `hagig stop` (the server exited), removed app and
link, kept `config.toml`. Upgrade 0.1.0 → 0.1.1 stopped the old server before
replacing the app, kept settings, then reopened the new app, which Gatekeeper
blocked again; `brew upgrade` waited until that dialog was dismissed. Not
checked: a microphone prompt after upgrade (no per-user TCC on that image), the
Open Anyway path past the password, the app's own helper launch under
quarantine after Open Anyway, and an Xcode 16.4 release build (CI's).

Zap and socket, 2026-12-16, same kind of satellite: with keys saved for all
three providers (in an unlocked test keychain set as the default) and the
service running, `brew uninstall --zap` stopped the service, then left no
Keychain item, runtime folder, XDG directory (moved to the Trash), app or link.
A plain uninstall kept the key; a zap with no keys and no runtime folder exited
0. A second local user could neither list the per-user temp directory nor
connect to `server.sock` (EACCES); the owner could.

macOS 15, 2026-12-17, Amp Mac satellite (macOS 15.8.3 arm64 VM, Xcode 16.4
as in `release.yml`, uv 0.12.9, Homebrew 7.0.21), not a physical Mac or CI:
the remote app built with `HAGIG_VERSION=0.1.0` (`LSMinimumSystemVersion`
15.3; `HagigShell` minos 13.0, SDK 15.5; Python minos 11.0), a 53 MB DMG,
and `write-cask.sh` wrote the cask from a stand-in release over `file://`
with the matching checksum. `brew style` and `brew audit --strict` were clean
(Homebrew 7.0.21 needs `brew trust` before `audit` too). Installed from the
tap, every file was quarantined; `open` suspended `HagigShell` (state T)
behind “Hagig” Not Opened. After `xattr -dr com.apple.quarantine` the app
opened to Ready (External · OpenRouter). Record raised the microphone prompt
with Hagig's usage text; after Allow, speech played by `say` into the VM's
BlackHole loopback input was recorded, Stop returned OpenRouter's transcript
in review, and Copy all put it on the clipboard. `hagig transcribe` from the
`hagig` link also worked. The key was in an unlocked test keychain set as the
default (the login keychain is locked over SSH: `credential_write_failed`).
`brew uninstall --zap` left no app, link, key, XDG directory or process.
The same DMG (same SHA-256), cask and steps on a macOS 27.2.1 satellite
(Homebrew 7.0.21) gave the same results: style and audit clean, Gatekeeper
suspended the quarantined app, then Ready, the microphone prompt, a recorded
`say` sentence transcribed by OpenRouter into review, Copy all, and a clean
zap. A synthetic Return (`cliclick`) did not reach the nonactivating panel
while listening; clicking Stop did. Not checked on either: a physical Mac or
microphone, the full (PyTorch/MLX) cask, Open Anyway past its password, and
macOS 15.0–15.2 refusing to open the app.

## GitHub-hosted Mac evidence, in order

1. Obtain explicit owner permission to commit/push and open a PR. No publishing
   or remote execution is authorized by this guidance.
2. The path-filtered `macos-build.yml` runs on `pull_request` (and matching pushes
   to main). Normal PR CI builds/tests, then runs
   `swift run --skip-build HagigScreenshots proof captures` and uploads exactly
   the two Ready PNGs plus OS, architecture, Xcode, Swift and checked-out commit
   metadata. **No merge or manual dispatch is required for this first proof.**
   GitHub may require maintainer approval for a contributor's Actions run.
   On PRs, the default checkout is GitHub's PR merge ref; the recorded `HEAD`
   identifies the actual code tested, not necessarily the branch head SHA.
3. Download the PR CI artifact and inspect both images with `view_media`, checking
   actual content, legibility, dimensions and clipping. Successful upload alone
   is not a render-quality pass. Fix build/test/render failures on the PR and
   inspect new artifacts before accepting the broader evidence set.
4. After the proof render/upload succeeds, the same normal CI job runs
   `swift run --skip-build HagigScreenshots states state-captures` and uploads the
   bounded 64-image gallery separately. Inspect the Ready proof first, then every
   gallery image before merging. This needs no manual dispatch. The workflow
   collects the gallery automatically; human inspection remains a merge gate.
5. Optional reruns remain manual in `macos-screenshots.yml`. GitHub requires
   a `workflow_dispatch` definition on the default branch before it can be
   dispatched; register it only through separately authorized review/merge, after
   the PR-first proof gate. Once registered, `--ref <branch>` selects that branch's
   implementation. Obtain explicit dispatch permission. `scenario=proof` remains
   available for a small rerun; it is not the bootstrap path.
   Manual dispatch is not authorized for this initial PR verification.
6. Expect 64 gallery PNGs: ready, awaiting admission, recording, near limit,
   transcribing, fallback, copied, cancelled, no speech, thirteen issue states,
   seven setup pages (including Settings on a short screen) and the external
   ready, awaiting admission and fallback states, each light/dark. Inspect every image. Copy/Dismiss must fit, fallback must show
   only the synthetic fixture, recording must have no transcript, and errors must
   provide a recovery path. Share the final inspected images in the report.

Read-only PR artifact discovery/download examples from the repository root:

```sh
gh run list --workflow macos-build.yml --event pull_request --branch <reviewed-branch> --limit 5
gh run download <run-id> --dir <review-directory>
```

Only after registration, proof inspection and explicit dispatch authorization:

```sh
gh workflow run macos-screenshots.yml --ref <reviewed-branch> -f scenario=states
```

Both workflows select `macos-15` and the installed `/Applications/Xcode_16.4.app`
explicitly; neither follows `macos-latest`. GitHub's image itself is mutable: record
the environment, do not claim an immutable OS pin or Apple Silicon acceptance.
Actions are SHA-pinned, credentials are not persisted, permissions are read-only,
`macos-build.yml` jobs time out after 20 minutes (110 for the bundle smoke, which
builds the app twice and compiles, signs and checks the engines, and 60 for
client semantics, which
rebuilds per experiment), and artifact retention is three days. Its build-test job
fails if `swift package resolve` would change the committed `Package.resolved`.
The manual `macos-screenshots.yml` still allows ten minutes, which may be too
short now that SwiftNIO and BoringSSL compile from source. The manual
scenario enum is bounded and never accepts arbitrary fixture content or commands.

## Evidence limits

`swift test` tests presentation actions, cancellation in recording/transcribing,
late and old-generation results, empty text, explicit/failed Copy, Dismiss/reset,
and error recovery. These are not XCTest app-interaction tests: they do not click
buttons, assert accessibility trees, or test keyboard routing in a running app.
Native PNGs establish view rendering only, not popover sizing/positioning, focus,
animation, keyboard behavior, or macOS clipboard behavior. Reduced-motion stills
do not establish the pulse/spinner animation.

Before calling interaction complete, run the shell on macOS, exercise keyboard and
pointer Copy/Dismiss/Escape and error recovery, record/inspect a short interaction
clip, and inspect accessibility names/focus order. Physical-Mac acceptance remains
necessary for nonactivating recording feedback, global shortcuts, microphone and
permissions, Ghostty/Chrome input identity/races, clipboard locality on a second
Apple device, native packaging, privacy and performance. This shell deliberately
does not solve those spikes. Do not claim the ordinary interactive NSPopover is
production-safe nonactivating feedback.

## Editable review (#22, merged)

`ReviewEditor.swift` embeds a real plain NSTextView in the shared HagigView, with
native selection, accessibility, scrolling and in-memory undo. Standard remains
default. `Presentation(editorMode:)` / `begin(editorMode:)` accept the eventual
validated server setting; the real client takes it from `GET /v1/status`
`settings.editor_mode` during reservation, and there is no Swift TOML parsing.
The demo controls' explicitly synthetic mode picker applies to the next request.
In the gallery, fallback is Standard; copied is
Vim Normal with a synthetic edited multiline Unicode fixture. No new render or
interaction evidence has been established merely by adding those fixtures.

The agreed bounded table (TDD §8) implemented for native verification:

| Area | Keys |
| --- | --- |
| Modes | Normal initially; i/a Insert before/after cursor; Escape Normal; v character Visual, V line Visual; visible label |
| Motion | h/j/k/l, w/b/e, 0/$, gg/G, numeric counts |
| Changes | x, dd, dw, cw (enters Insert) |
| Register | yy, p; deletes/yanks/paste use only the ephemeral register |
| History | u, Ctrl-R; native Cmd-Z / Cmd-Shift-Z also available |
| Native | Cmd-A; Cmd-C selection; Cmd-X selection Cut; Copy all / its chord (default Cmd-Shift-C) entire current edited text; native paste / Cmd-V |
| Enter / exit | Enter only inserts in Standard/Insert, never submits; Escape in review never dismisses; explicit Dismiss / its chord (default Cmd-Shift-D) |

This is NOT full Vim: no ex, plugins, macros, dot-repeat or external editor.
Vertical motions follow logical lines, not wrapped display rows. Words group
Unicode letters/numbers/underscore, punctuation and whitespace. Motions and edits
use grapheme boundaries, converting to UTF-16 for AppKit. Counts saturate at 9999;
register paste refuses amplification beyond a 1 MiB buffer. Unsupported keys in
Normal are inert. Standard/Insert retain native text input and accessibility.

This editor expands the earlier shell Copy-only boundary to explicit Copy/Cut:
both use the single `LocalClipboard` currentHostOnly writer. No result, edit,
internal Vim operation, reset or Dismiss writes to the clipboard. Failed Cut
preserves text; empty Copy is inert. Context menu exposes only Cut/Copy/Copy all/
Paste/Select all; inherited drag/Services/rich-text selection exporters are
disabled rather than allowed to bypass the guarded writer. Native paste reads
only into review. Reset/new request synchronously discards the attached editor,
register and undo, invalidates its generation and removes the shared view.

AppKit's separate kill buffer is not review-local. Line/paragraph/mark deletion
therefore selects and replaces through native text editing without invoking the
inherited kill implementations; native `yank:` and the alternate `yankAndSelect:`
key binding are inert. This does not disable the bounded Vim in-memory register.
The regression uses a separate ordinary NSTextView as a receiver so merely
blocking Hagig's yank cannot hide accidental writes into AppKit's kill buffer.

`swift test` adds actual text-view key/responder-action tests with isolated real
pasteboards, not simulated backend or mock editor tests. These still do not prove
pointer/focus/accessibility routing in the running shell. Run them on macOS,
inspect Ready then every gallery image, and record/inspect native Standard/Vim
editing, selection, Copy/Cut, undo, Dismiss and keyboard focus. Second-device
Universal Clipboard and owner physical-Mac checks remain acceptance gates.

## External transcription (opt-in, 2026-12-07)

Settings' Transcription section chooses On this Mac (default) or External API
(provider, Custom base URL, model, Also send vocabulary, API key status with
Replace…/Remove). Keys go to `hagig key set <provider>` on stdin and are never
held by the app; `settings show` reports only `api_keys` booleans, `engines`
and `presets`. Each preset's `models` (backend `config.PROVIDER_MODELS`) fill
the Model menu with Other… for any typed name; a saved name that is not a
suggestion opens as Other…, choosing the default saves no `model`, and a new
provider starts from its default. Each suggestion's `vocabulary` (`used`,
`ignored`, `some_providers`) drives the note under Also send vocabulary
(orange only while sending) and, in external mode, a line under the
vocabulary editor when the terms will not be used. Custom and a helper
without `models` keep the plain name field. While external mode is on, the header shows an orange
**External · provider** badge (from the settings file when idle, the status
`transcription` field during a request) and the menu-bar tooltip and
accessibility value say audio leaves this Mac. New issues: `engineNotInstalled`,
`externalKey`, `externalUnreachable`, `externalFailed`, each offering Open
Settings; none falls back. Hosted run, 2026-12-07, Amp Mac satellite (macOS
27.2 arm64 VM, Xcode 27.2): `swift build` and `swift test` (74 run, 3 skipped,
0 failures); `HagigScreenshots states` rendered 60 PNGs including
`readyExternal`, `fallbackExternal`, `settingsExternal` and the four new
issues, inspected in light and dark; the `just build-remote` app, launched with
an OpenRouter key in the Keychain, showed the badge and Settings' saved key
(synthetic clicks; no microphone recording). Not physical-Mac evidence.

Key changes refresh only `apiKeys`, never `settingsRevision`: a new revision
restarts Settings' draft, so Save key before Save used to reset an unsaved
External API choice to On this Mac and hide the saved key (owner report,
2026-12-14). Hosted run, 2026-12-14, Amp Mac satellite (macOS 27.2 arm64 VM,
Xcode 27.2), `build-remote` app from a local-mode settings file, driven with
accessibility actions: the earlier build reset to On this Mac after Save key;
the fixed build kept External API and OpenRouter, showed Saved, and Save then
wrote `mode = "external"`. Not physical-Mac evidence.
