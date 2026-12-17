# Hagig private-alpha technical design

Status: copy-only alpha implementation design, not a working alpha. The native
synthetic shell exists; see [native guidance](../../../clients/macos/AGENTS.md).
The Python backend (server, worker, CLI, TOML configuration, explicit model
installation and both engines), the REST API, the Swift REST client and local
`.app` assembly are implemented with hosted macOS evidence; see
[backend guidance](../../../backend/AGENTS.md). That is development evidence,
not alpha acceptance: no engine has passed the §2 adoption gate, and the
physical-Mac evidence in §13 is still missing. Agreed scope is in the PRD;
details below that are not implemented remain proposals unless explicitly
identified as settled owner choices.

Read the [constitution](../../CONSTITUTION.md) and [MVP PRD](../../product/prds/01-mvp.md) first. This
document does not certify dependency privacy or model performance.

## 1. Architecture and ownership

```text
Swift macOS app ── HTTP/1.1 over Unix socket ──┐
                                               ├── Python server ── private pipes ── Python worker
Python CLI ────── HTTP/1.1 over Unix socket ──┘   (FastAPI, uvicorn)                    │
                                                                      one engine per configured model (§2):
                                                                      Qwen3-ASR via transformers/PyTorch, or
                                                                      Whisper via mlx-whisper/MLX
```

- **Swift app:** AppKit menu-bar Record/Stop lifecycle, permissions, microphone
  capture/conversion, in-memory editor and explicit current-device-only Copy.
- **Python server:** single-request admission, authoritative backend request state,
  configuration/model validation, audio buffering, worker supervision, and cancellation.
  It never imports the inference engine, PyTorch or model code.
- **Python worker:** inference only, through one of two engines behind a shared
  interface (§2). Native crashes remain outside the server and app. No networking, microphone, clipboard, or UI ownership.
- **Python CLI:** explicit model installation, file transcription, start, status,
  and stop. It is a sibling client, not an automation interface into the Swift app.

`backend/` is one uv project generated from the owner's
[`python-service` template](https://github.com/mattjmcnaughton/templates) at a
pinned commit, with OpenTelemetry, database and Docker files omitted and a typer
CLI added. It has one package with `hagig` (CLI and internal server entry point)
and `hagig-worker` entry points. Do not split packages per process. The Swift app
lives in `clients/macos/`. Complete app build/terminal launch commands belong to
#23 once validated; do not invent them as working instructions now.

Keep portable backend code free of AppKit, Accessibility, and macOS permission
logic. This preserves a credible Linux path without a Linux desktop implementation.

### Inference network-isolation decision

Owner decision, revised 2026-10-28: two explicit modes, `required` and `disabled`.
Default to `required`; omission must not disable enforcement. Users may explicitly
select `disabled` as a supported product mode, not just a development exception.
There is no automatic mode or fallback. Reject unknown mode values rather than
loosening isolation. In required mode, unavailable or failed enforcement refuses
worker startup with an actionable, content-free error. In disabled mode, keep the
separate worker, private pipes, diagnostic containment, and environment/descriptor
hygiene, but do not claim OS-enforced network blocking. Neither mode permits
uploads, telemetry, automatic model downloads, or network-dependent inference.

The boundary remains the inference worker, not the entire app/server/CLI.
On macOS, required mode launches the worker as
`sandbox-exec -f seatbelt-v1.sb <bundled python> -I -m hagig.worker`, so the
policy applies before the interpreter, PyTorch or model files load. `sandbox-exec`
is deprecated; treat availability and behavior on supported macOS versions as a
validation gate, not a stable long-term platform guarantee. Disabling isolation is
an intentional configuration choice, never an implicit retry after setup fails.

Owner decision, 2026-11-10: Linux has no required-mode implementation initially.
Required mode refuses worker startup there with `isolation_unavailable`, the same
way any unsupported platform behaves; Linux users set `network_isolation =
"disabled"` explicitly. Disabled Linux relies on offline settings and process
separation only.

In both modes, the worker communicates through private pipes, not the server's
Unix socket. Launch it with an environment allowlist (offline and telemetry
settings below, no inherited proxies or credentials), `close_fds`, working
directory `/`, and stderr discarded. It writes a fixed ready acknowledgment before
importing an engine (worker protocol in §6). Explicit model installation remains a separate operation
outside this boundary. A network sandbox alone does not restrict filesystem access
or prove absence of network attempts, diagnostic leakage, or other privacy violations.

Before adoption, exercise the real worker under the policy: successful inference,
missing/corrupt assets, worker restart, blocked outbound IPv4/IPv6 and DNS paths,
and an independent connectivity control outside the sandbox. Verify pipe IPC still
works and denied networking cannot escape through inherited resources. Record the
selected mode, policy, OS/tool versions, and observed denials separately from
source inspection. Disabled-mode success must not count as required-mode
enforcement evidence. Neither these documents nor workflow definitions establish
runtime enforcement.

## 2. Inference adoption gate

Owner decision, 2026-11-10: the first draft ships two engines behind one
interface, so the boundary is shown with real implementations. Both are evaluation
targets, not adopted, benchmarked, or privacy-cleared dependencies.

- **`qwen3-asr`:** Qwen3-ASR (`Qwen/Qwen3-ASR-0.6B-hf` or `Qwen/Qwen3-ASR-1.7B-hf`)
  through Hugging Face transformers on PyTorch. Vocabulary biasing passes the
  configured terms through the model's documented free-form context prompt.
- **`mlx-whisper`:** OpenAI Whisper large-v3-turbo through Apple's mlx-whisper on
  MLX (Metal). Vocabulary biasing uses Whisper's `initial_prompt`. Apple Silicon
  macOS only; on other platforms configuration validation rejects its model IDs.

The interface is a `typing.Protocol` in the worker: load a model from a local
directory, then transcribe canonical float32 PCM with a vocabulary list into
text. Each model manifest names its engine. The worker maps that name to a
constructor through a fixed table and imports only the selected engine's module,
so the other stack never loads. The test fake implements the same Protocol. This
is a closed set of in-tree engines, not a plugin framework: no entry points,
dynamic discovery or user-supplied engines (constitution §7). The server never
imports either engine.

Hosted macOS evidence ([run 42636236736](https://github.com/mattjmcnaughton/hagig/actions/runs/42636236736),
Apple M1 virtual machine): Qwen3-ASR ran on CPU (transformers 5.22.2, torch
2.15.0), because PyTorch could not use the virtual GPU, so its latencies are not
representative. Both sizes recovered 9 of 9 vocabulary terms with the prompt and
2–3 without, with no control regressions. mlx-whisper 0.4.3 ran on Metal at about
1.5–2 seconds per clip and recovered 6 of 9 terms with the prompt and 3 without.
Both engines produced text on digital silence (biased Qwen echoes its prompt), an
open risk for PRD AC9; the owner chose not to run a further silence check in the
spike (2026-11-10). The server now answers no-speech for audio whose peak is
below -60 dBFS and for a worker text that is exactly the configured vocabulary
(section 6); room noise from a real microphone and Whisper's "Thank you." on
non-silent noise still reach the user. A physical-Mac run chooses the Qwen size and the default engine.

The adoption spike must establish:

1. A reproducible locked uv environment on Apple Silicon and Linux.
2. Actual decoding with each engine, with vocabulary biasing and paired
   non-vocabulary controls.
3. Accuracy, release-to-text latency, cold load time, resident/peak memory, and
   behavior up to the five-minute input cap, on MPS or Metal where available.
4. Loading from a relocated app bundle without checkout paths.
5. Source, runtime-network/write, and blocked-network evidence as separate records.
6. Each engine's GPU path (MPS for PyTorch, Metal for MLX) under `seatbelt-v1.sb`,
   or a record of exactly what the policy must additionally allow.

Model-file hardening:

- Track a manifest with the model repository, pinned revision, an allowlist of
  files and SHA-256 for **every** file (weights, `config.json`, tokenizer,
  processor and chat template), plus licenses and download sources.
- Load from local paths only with `use_safetensors=True`; never set
  `trust_remote_code`. Refuse repositories that offer only pickle formats.
- MLX uses only weights `hagig model install` converts itself: OpenAI's
  safetensors at a pinned revision, converted with Apple's `convert.py` pinned by
  `ml-explore/mlx-examples` commit and SHA-256, in the CLI process. Record the
  converted files' SHA-256 at install and verify them at load. No community
  conversions.
- Set `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1`
  and `DO_NOT_TRACK=1` before import; Seatbelt is the backstop if a library ignores them.
- Accept only official publishers (Qwen, OpenAI, Apple). Safetensors prevents code execution on load,
  not a backdoored model.

Pin transformers, PyTorch, MLX, mlx-whisper and every transitive wheel in
`uv.lock`; mlx-whisper itself also pulls in PyTorch, numba, scipy and tiktoken. No dtype,
thread count, quantization or device policy is settled here. Do not claim MPS or
Neural Engine acceleration without observing the actual path.

## 3. Configuration and filesystem locations

Use TOML only for the alpha. Schema (`model.id` is required; owner decision
2026-11-10, pending the physical-Mac choice of a default engine):

```toml
# $XDG_CONFIG_HOME/hagig/config.toml
# Default: ~/.config/hagig/config.toml, including on macOS.
[editor]
mode = "standard" # Default. Optional "vim" selects the bounded table in §8.

[model]
id = "qwen3-asr-0.6b" # Or "whisper-large-v3-turbo" (Apple Silicon only). Manifest alias.

[inference]
network_isolation = "required" # Default. "disabled" is an explicit opt-out; required on Linux.

[vocabulary]
terms = ["Hagig", "Ghostty", "Qwen", "Amp"]

[shortcuts]
record = "ctrl+option+space"  # Default. Global shortcut; see §8.
cancel = "ctrl+option+escape" # Default.
copy = "cmd+shift+c"          # Default. Review's Copy all, in review only.
dismiss = "cmd+shift+d"       # Default. Review's Dismiss, in review only.

[transcription]               # Added 2026-12-07; constitution amendment of that date.
mode = "local"                # Default. "external" is the explicit opt-in upload.
provider = "openai"           # "openai", "openrouter" or "custom".
# base_url = "https://…/v1"   # Custom only (https, or http to loopback); presets fix theirs.
# model = "whisper-1"         # Optional for presets, required for custom.
send_vocabulary = false       # Default. true also sends [vocabulary] terms as `prompt`.
```

In external mode `[model]` is optional and the server starts a separate,
unsandboxed remote worker (`load_remote`, backend/PROTOCOL.md) that sends one
`POST <base_url>/audio/transcriptions` per request; the API key comes from the
macOS login Keychain (`hagig key set|remove`), never this file. External
failures (`credential_unavailable`, `external_*`) never fall back, retry or
download. A bundle records its engines in `hagig/build.json` (`bundle.sh
build full|local|remote`); a mode the build lacks is `engine_not_installed`.

The Python server parses configuration with stdlib `tomllib` and validates it
with pydantic; Swift receives only its needed settings through the API, not the
vocabulary. Reject unknown keys, unsupported model aliases, unknown editor modes,
and invalid types with field names and error codes, never raw offending values or
pydantic's default messages, which echo input. Configuration comes only from this
file, not environment variables. Read it at server startup. For the alpha, apply
edits by quitting the app, running `hagig stop`, and relaunching the app. No file
watcher or live reload command is needed; an active request's settings never
change. Invalid startup configuration returns an actionable error instead of
silently falling back to different settings.

`inference.network_isolation` selects the mode contract above. Apply it at
server/worker startup, not per request or from an untrusted client. Report the
selected mode in content-free status so explicit opt-out cannot be mistaken for
sandbox enforcement.

The settled editor choices are Standard by default and explicit Vim opt-in.
Reject unknown values. Native key routing and the bounded command table are in §8.

`[shortcuts]` (added 2026-11-22) is read only by the macOS app, through
`hagig settings show`; the server ignores it. A shortcut is lowercase tokens
joined by `+`: one or more distinct modifiers from `cmd`, `ctrl`, `option`,
`shift`, in any order, and exactly one key from `a`–`z`, `0`–`9`, `f1`–`f12`,
`space`, `return`, `tab`, `escape`, `minus`, `equal`, `comma`, `period`, `slash`,
`semicolon`. Keys are physical positions on a US layout (macOS virtual key codes).
Anything else is `invalid_value` naming the field. All four must be pairwise
distinct as a modifier set and key (`copy` and `dismiss` added 2026-11-22); a
duplicate is `invalid_value` naming the later field in the order `record`,
`cancel`, `copy`, `dismiss`, including a field equal to a later one's default.
`settings show|set` use the flat keys `record_shortcut`, `cancel_shortcut`,
`copy_shortcut` and `dismiss_shortcut`.

| Purpose | Proposed location/policy |
| --- | --- |
| Configuration | `$XDG_CONFIG_HOME/hagig/config.toml`, default `~/.config/hagig/config.toml` |
| Models | `$XDG_DATA_HOME/hagig/models/<manifest-id>/`, default `~/.local/share/hagig/models/<manifest-id>/` |
| Runtime socket/lock | Private per-user runtime directory; see below |
| Recordings/transcripts | In memory only; no history directory or temporary audio files |
| Logs | `$XDG_STATE_HOME/hagig/logs/`, default `~/.local/state/hagig/logs/`: content-free `app.log` (Swift app) and `server.log` (server), each 0600 in a 0700 directory, rotated at about 1 MiB to `<name>.1`; see §10 |

Prefer a valid, owner-only `$XDG_RUNTIME_DIR/hagig/`. On macOS without it, use the
OS-provided per-user temporary directory and a `hagig/` child. On Linux without it,
use an owner-validated `/tmp/hagig-<uid>/` directory. Require owner-only directory
permissions (0700), socket permissions (0600), no symlink substitution, and the
expected owner. Fail closed on an unsafe preexisting path rather than chmod or
delete another owner's object. Check Unix-socket path length before binding.

The private-alpha threat boundary is other OS users and accidental exposure, not
a malicious process already running as the same user. File permissions are not
authentication against that process. Do not listen on TCP.

## 4. Installation and model acquisition

Proposed command: `hagig model install <manifest-id>`. It is the explicit network
action, run in the CLI process; starting the app, server or worker never downloads
or repairs a model. Download only the manifest's allowlisted files at the pinned
revision into a model-only staging directory, verify every SHA-256, then atomically
publish the validated installation. A failed install must not replace a valid one.

Normal loading resolves only installed manifest entries, validates the expected
files, and returns `model_missing` or `model_invalid` without attempting recovery
networking. A versioned installation must not change beneath a warm worker.

Local-first plan (#23), not an implemented build/install recipe: build from a
clone and launch the resulting relocatable `.app` from a terminal. The eventual
verified instructions must name prerequisites, exact build command, artifact,
terminal launch command, explicit model install and stop/relaunch procedure.
No `/Applications` placement, Homebrew or public release is required. #24 owns
distribution; it is not a prerequisite for this source-build workflow.

Stage 0 distribution (#24, PRD amended 2026-12-17): on a `vX.Y.Z` tag,
`release.yml` builds the full and external-only bundles with that version,
packages each as an ad-hoc-signed, un-notarized DMG with its SHA-256, smokes
them and uploads them as a read-only workflow artifact. The owner publishes the
GitHub release from those files. Separately, `write-cask.sh` writes each
Homebrew cask for `mattjmcnaughton/homebrew-tap` from the published release,
checking the DMG against its published checksum; the owner approves each tap
change. The bundle declares `LSMinimumSystemVersion` 15.3 and the casks
`depends_on macos: :sequoia`. `clients/macos/AGENTS.md` records the details
and evidence.

The build runs `uv sync --frozen --no-dev`, the explicit build-time network step,
then copies the uv-managed interpreter (python-build-standalone) and the locked
environment into the bundle beside the app. Sign every bundled `.so` and `.dylib`.
At runtime the app and CLI exec the bundled interpreter directly with
`UV_OFFLINE=1` and `UV_PYTHON_DOWNLOADS=never`; launch never resolves, syncs or
downloads anything. Resolve helper paths relative to the installed bundle, not
ambient PATH or the developer checkout. Model files remain separate to keep
downloads explicit. No automatic updates for the alpha. Open at login is an
opt-in `SMAppService.mainApp` login item the user turns on in Settings.

The packaging spike must test relocation (uv environments are not relocatable by
default), architecture compatibility, native loader paths, required local signing,
permission stability across rebuilds, and installation without developer
runtimes. Developer ID signing and notarization remain deferred.

## 5. Server startup and lifecycle

On app launch or a CLI operation needing the server, try the private socket. If
absent, spawn the bundled server and wait until `GET /v1/status` answers, with a
bounded deadline. Use an OS advisory lock (`fcntl.flock` on a persistent 0600
`server.lock`, never unlinked) held for the server's lifetime to arbitrate
simultaneous startup. Only the lock holder may remove an owner-validated stale
socket. The server binds the validated socket itself, 0600 from creation, and
hands it to uvicorn. A second startup must attach to the winner, not launch
another worker. Never kill a PID just because it appears in a stale file.

Proposed startup/connect deadline: 5 seconds. This covers server readiness, not
model loading. Return a clear startup error on timeout; no unbounded spawn loop.
API version mismatch returns an explicit incompatibility error instead of
restarting or killing an active server from another installation.

The server is per-user and on demand. It remains alive after clients exit. The
worker loads on first transcription, stays warm with its validated configuration,
and has no idle eviction in the alpha. This intentionally retains model memory;
`hagig stop` is the release mechanism. Logout/OS process termination ends the
session; the server needs no login registration or durable recovery state.

`hagig stop` does not start a missing server. It stops admission, invalidates active
work, requests worker exit, escalates if necessary, cleans up its owned runtime
socket, and exits. Closing a non-owning client must not cancel another client's work.

## 6. Client API and request ownership

HTTP/1.1 over the private Unix socket; no TCP listener. All paths are under `/v1`.
The app uses swift-server AsyncHTTPClient with `http+unix://` URLs; the CLI uses
httpx with a Unix-socket transport. JSON bodies are at most 64 KiB and carry
`Content-Length`; audio uploads may instead be chunked (below). No WebSockets.
FastAPI's documentation and OpenAPI routes and
uvicorn access logs are disabled. Errors are `{"code": "<stable code>"}` with no
free-form message, raw input or native diagnostics.

| Method and path | Contract |
| --- | --- |
| `GET /v1/status` | `api_version`, `state` (`idle` or `busy`), `worker`, `network_isolation`, `config_generation`, app settings (`editor_mode`, `model_id`, `language`), audio format, limits and deadlines. No content or vocabulary. Never starts a server |
| `POST /v1/requests` | Reserve the single active slot before app recording or CLI decoding → `201 {request_id, config_generation, model_id}`, or `409 {"code":"busy"}`. No queue or preemption |
| `PUT /v1/requests/{id}/audio` | Raw canonical audio (`application/octet-stream`). The app streams it with `Transfer-Encoding: chunked` from recording start; the CLI may send one `Content-Length` body. The end of the body starts inference → `200 {"text": ...}` or an error. At most one upload per request. This connection owns the request: losing it before the response cancels |
| `DELETE /v1/requests/{id}` | Cancel → `204`, also for terminal, expired or unknown IDs. Not proof the request existed |
| `POST /v1/stop` | Invalidate work, stop admission → `202`, then reap the worker, remove the socket and exit |

Request IDs are server-generated, random and opaque. The client must open the
upload within 5 seconds of `201`; otherwise the server releases the slot and a
late upload fails `404 request_not_found`. The app opens it immediately after
admission, before the microphone starts and including any permission prompt, and
writes chunks as capture produces them. From then on the upload connection owns
the request, so closing it, including the kernel closing a crashed app's socket,
cancels at once (PRD P5). `DELETE` remains an explicit cancel from any connection.

Reservation lasts at most 330 seconds from `201` until the body ends, enforced by
the server because uvicorn has no body-read timeout. Inference then has a separate
120-second hard deadline, including worker launch and model load. Clients wait up
to 125 seconds for the response after the body ends. These are failure bounds,
not acceptable interactive latency. The handler waits for the worker result and
for client disconnect together, and a disconnect cancels the worker; Starlette
does not interrupt a handler on disconnect by itself.

Audio is canonical mono 16 kHz float32 little-endian PCM: nonempty, 4-byte
aligned, every sample finite and in [-1, 1], at most 19,200,000 bytes (300
seconds). Chunk boundaries are arbitrary: the server validates samples as they
arrive, carries an incomplete trailing sample into the next chunk, counts bytes
against the cap (and rejects an oversized `Content-Length` before reading), and
fails a misaligned or empty body at its end. Swift converts microphone audio;
the CLI decodes supported WAV input into the same format. Do not pass filesystem
paths, vocabulary, model paths or configuration overrides to the server. Reserve
before capture to avoid five minutes of recording followed by busy rejection.
Swift keeps no full recording buffer. The server holds the audio in memory, since
the engine does not stream, then forwards it over private worker pipes using
bounded framing. Peak memory includes multiple buffers and the model, and must
be measured.

The result's serialized response must fit 64 KiB; otherwise fail with
`result_too_large` and never truncate. Preserve Unicode and newlines; normalize
whitespace-only recognition to `""`, which is successful no-speech and authorizes
no review, Copy or stdout. The same `""` answers audio whose peak |sample| is
below 10^(-60/20) = 0.001 (no worker is launched; this is a muted-input guard,
not voice-activity detection) and a worker text that is exactly the configured
vocabulary terms in order, ignoring case, punctuation and a leading
"Vocabulary" (the prompt echoed back; a user dictating only their whole list
gets no-speech). Proposed codes and statuses: `invalid_request` 400,
`invalid_audio` 400 or 413, `request_not_found` 404, `busy` 409, `cancelled` 409,
`model_missing`/`model_invalid`/`isolation_unavailable`/`server_stopping` 503,
`worker_failed`/`result_too_large` 500, `deadline_exceeded` 504,
`incompatible_api` client-local. Unknown codes are generic failures, never success.
Model errors never trigger acquisition. Contract fixtures (request and response
bytes, expected client outcomes) are shared by pytest and Swift tests; they prove
codec and state expectations only.

### Worker protocol

The server sends work to the worker over two anonymous pipes, the worker's stdin
and stdout, created by `asyncio.create_subprocess_exec`. There are no sockets, so
the Seatbelt policy can deny all networking, including Unix sockets. Do not use
`multiprocessing`: it exchanges pickles, so a compromised worker could execute
code in the server, and its spawn method cannot start a child under `sandbox-exec`.

Frames are `kind:u8 | length:u32 big-endian | payload`: kind 1 is a JSON object of
at most 64 KiB, kind 2 is canonical PCM of at most 19,200,000 bytes. Both sides
validate the header before allocating and read fully across partial reads.

1. The worker starts and writes the fixed line `HAGIG-WORKER-READY-v1` before
   importing any engine.
2. The server sends `load` with `version`, `generation`, `engine`, model
   directory and vocabulary. Vocabulary never travels in arguments or
   environment, which other local users can read with `ps`. The worker imports
   only that engine, loads the model and replies `loaded` or an error code.
3. For each request the server sends `transcribe` with `generation`, `request_id`
   and `sample_count`, then one PCM frame. The worker replies `result` with text,
   or `error` with a stable code, echoing `generation` and `request_id`.

One request is in flight at a time, and the worker stays warm between requests.
The server accepts only a reply whose generation and request ID match exactly;
any mismatch, malformed or oversized frame, or stray stdout byte fails the request
and retires the worker. There is no in-band cancel, because inference cannot be
interrupted safely: the server invalidates the request, then terminates and reaps
the worker (§7), and the next request starts a fresh one. The server enforces the
120-second computation deadline on the reply.

## 7. State machine and cancellation

Server request lifecycle:

```text
Idle -> Reserved -> Receiving audio -> Loading worker -> Transcribing -> Result returned -> Idle
                    any active state -> Cancelled/Expired/Failed -> Idle
```

Only one admitted request exists, including its recording. An invalid or
busy request must not disturb it. Each terminal transition releases buffers and
the active slot exactly once. Cancellation is `DELETE`, loss of the upload
connection, a missed upload-start or reservation deadline, or stop. Worker replies carry a server-assigned
generation as well as the request ID; a stale worker reply cannot match a new
request.

Swift additionally owns local states: ready, awaiting admission, recording,
uploading/transcribing, review/editing, copy initiated, and cancelled.
The server cannot enforce final UI delivery; **both sides must invalidate work**.

- On Escape/Cancel during capture or transcription, first invalidate the local
  generation and discard pending display/delivery work, then close the upload
  connection. Do not wait for an acknowledgment before preventing delivery.
- Serialize cancel, result handling, editor changes and Copy initiation through
  the app's main-actor state. Recheck the live generation immediately before any
  display or clipboard write. Vim review Escape is mode switching, not Cancel.
- Stop/cancellation before admission completes must not later start
  microphone capture. Cancel a subsequently granted reservation.
- Server cancellation invalidates the request before stopping native computation.
  If inference cannot be interrupted safely, terminate the worker; never call
  native inference concurrently with teardown inside the same process.
- Proposed escalation: request exit, wait up to 1 second, terminate, then kill after
  another 1 second if needed. Reap the child before admitting work to its successor.
- A worker crash fails that request. Do not retry the recording automatically;
  restart lazily for the next user request and avoid an automatic crash loop.

Cancellation that wins before display/Copy initiation prevents that effect. Cancellation
after a clipboard write cannot undo that effect or the user's later paste; communicate
the boundary accurately. Tests must exercise both orderings rather than promise
an impossible rollback.

The review transcript, Vim register and undo state are app-owned memory after
server completion. Dismiss, a new recording or app exit discards them; do not
accumulate a transcript list or serialize editor state.

## 8. macOS capture, editable review and Copy

Use native microphone capture and sample-rate conversion. Check permissions before
recording, handle device loss/interruption explicitly, and never persist captured
audio. An interruption cancels capture rather than delivering an unexplained
partial prompt. The five-minute cap intentionally produces a partial recording;
it is a separate, documented completion path. Warn at 4:45; Stop and 5:00 cap
firing must converge on one completion. Cancel discards rather than transcribes.
Record/Stop are menu-bar controls and global shortcuts; there is no key injection.

Global shortcuts (owner-approved 2026-11-22). The app registers `[shortcuts]`
record and cancel with Carbon `RegisterEventHotKey`, which needs no Accessibility
or Input Monitoring permission and delivers press and release of those chords
only. It reads them at launch with `settings show` (defaults when the file is
missing, does not load or a value is invalid) and re-registers after each read,
including a save; a chord another app holds is reported in Settings. Record while
idle (Ready, Cancelled, No speech) starts the Record button's path. Released at
least 0.35 s after that press it stops (hold to talk); a shorter tap keeps
recording until the next press and release. Releasing a hold before admission
cancels. Record is ignored while transcribing, in review and on an issue. Cancel
cancels preparing, recording or transcribing; otherwise it is ignored.

A shortcut-started request shows in a nonactivating, floating panel near the top
of the screen with the pointer, on a system material, hosting the same single
surface as the popover (moved between them, never two at once). While preparing,
recording and transcribing it is ordered front without becoming key, so the
frontmost application keeps typing. Review and issues make it key without
activating Hagig; the editor is first responder and Return, Escape and the
review's Copy all and Dismiss chords keep their meanings. A successful Copy all closes the panel and
discards the review; Dismiss closes it; a failed Copy keeps it. Cancelled and
No speech show for about 1.5 s. Clicking the menu-bar item moves the surface to
the popover. After a panel that took the keyboard closes, if the application the
shortcut was pressed in lost the keys (it is not frontmost, or Hagig became
active), the app activates that application and no other. No native evidence yet.

Review's Copy all and Dismiss (owner-approved 2026-11-22) take `[shortcuts]`
`copy` and `dismiss` (defaults Cmd-Shift-C and Cmd-Shift-D) as SwiftUI key
equivalents on those buttons, in the popover and panel alike, falling back to
the default for a missing or invalid value; their tooltips name the chord. They
are not global hot keys and act only while review shows. A chord without Cmd
may be consumed by the editor first (for example a Vim key). No native evidence
yet.

Every live nonempty result enters editable review. Standard native editing is the
default. Optional Vim mode is selected by the TOML schema in §3. This table is the
bounded agreed command set, not a promise of full Vim compatibility:

| Area | Supported keys / behavior |
| --- | --- |
| Modes | Vim starts in Normal with a visible mode label; Normal, Insert, character Visual and line Visual; `i`/`a` enter Insert before/after cursor, Escape returns to Normal, `v`/`V` enter character/line Visual |
| Motions | `h`/`j`/`k`/`l`, `w`/`b`/`e`, `0`/`$`, `gg`/`G`, counts for supported motions/commands |
| Changes | `x`, `dd`, `dw`, `cw`; `cw` enters Insert |
| Register | `yy`, `p`; Vim deletes/yanks/paste use an in-memory register, never the macOS clipboard |
| History | `u`, `Ctrl-R`; in-memory undo/redo, cleared with the transcript |
| Native editing | Cmd-A selects all; Cmd-C copies selected text; Copy all / its chord (default Cmd-Shift-C) copies the entire edited buffer. Native paste and undo remain available; every system clipboard cut/copy route uses the currentHostOnly writer |
| Enter | Inserts a newline only in Standard editing or Vim Insert mode; never submits |
| Excluded | Ex commands, plugins, macros, dot-repeat, external editor integration and broader Vim emulation |

Fixtures must exercise the entire table in multiline and empty text, word/line
boundaries, counts, mode transitions, Visual selections, undo/redo and register
lifetime; unsupported commands must not invoke an external editor or write the
clipboard. Escape in review is an editor-mode action; Dismiss is explicit and
keyboard-accessible. Standard editing and native Command routes must remain usable
with Vim enabled. #22 implements/tests these details, not this document.

One app-owned clipboard adapter must mediate the Copy button, keyboard equivalents,
menu/context-menu Copy and Cut, and native Command-C/Command-X in either editor
mode. Use `NSPasteboard` current-device-only writes (`currentHostOnly`); do not let
a default text-view responder bypass that policy. Explicit Copy all / Cmd-Shift-C
copies the entire current edited buffer; Cmd-C and native selection Copy/Cut act
on the selected text. Empty text must not clobber the clipboard.
Vim's register operations never use that adapter. Native paste reads the clipboard
into review only; it never targets another application. No clipboard change on
result display, edits, internal Vim operations or Dismiss. Copy feedback reflects
write success and is invalidated by edits; failure retains text for retry.

Do not restore or clear the user's clipboard. Current-device-only writes do not
control local clipboard managers or destination retention/transmission. Require
the second-device check with an ordinary-copy positive control in PRD AC5.

No Accessibility destination inspection, app/window/input identity snapshot,
simulated paste, or automatic submission is in this milestone; the only focus
restoration is the shortcut panel's return of keys described above.
The constitution's stricter rules still govern any future automatic delivery;
AC1/AC2 destination work is deferred, not a blocking feasibility spike for Copy.
Review can take editor focus intentionally. Routine feedback must not activate a
destination. Respect reduced motion, native accessibility names and model display.

The surface paints no background of its own and uses system colours, materials
and stock controls, so each macOS draws it in its own design language. While
recording it shows the capture's own loudness (one value per converted chunk,
kept in memory for that request only) and the elapsed time; the level is measured,
never generated. The menu-bar item shows the stage. The macOS microphone prompt
closes the popover; only for the request that showed the prompt does the app show
the popover again. No result, error or recording start otherwise opens it or takes
focus. A settings failure shows the paired helper's own single stderr line (a
stable code and the settings path, never file content); a missing model shows
the explicit install command; neither is ever run by the app.

## 9. CLI contract

Alpha command surface (typer):

```text
hagig start
hagig transcribe <audio.wav>
hagig model install <manifest-id> [--json]
hagig model list [--json]
hagig settings show
hagig settings set [--replace]   # JSON object on stdin
hagig key set <provider>         # API key on stdin, into the login Keychain
hagig key remove <provider>
hagig status
hagig stop
```

`start` starts or attaches to the server and exits after readiness, without
loading a model or downloading. `status` and `stop` never start an absent server.
There are no public fake-worker commands; the test fake is test-only.

Accept PCM WAV at 16-bit integer or 32-bit float, mono/stereo, 16/44.1/48 kHz,
maximum five minutes. Decode with a bounded parser using `struct` and numpy
(stdlib `wave` cannot read float32), average stereo, and resample with
deterministic linear interpolation. Reject unsupported or malformed formats
without attempting downloads.

`transcribe` starts/connects to the server, reserves a request, decodes and uploads
canonical audio, prints only the final text plus newline on stdout, and sends
safe diagnostics to stderr. Ctrl-C invalidates the client's request and cancels
it. No microphone, clipboard, or paste operations. Never change the input file.

Proposed exit codes: 0 success, 1 transcription/server failure, 2 usage/configuration
error, 3 busy, 130 interruption. An empty recognized result is success with empty
stdout. `status` reports stopped without starting a server; `stop` on a stopped
server succeeds. Model installation is separate from transcription-server startup.

## 10. Privacy, errors, and diagnostics

Never log transcript, audio, vocabulary terms, raw config, request bodies, or
full worker messages. Use stable codes, stage names, durations, versions, and
bounded numeric counters. Do not echo a filename or native error string that may
contain sensitive input without deliberate sanitization. Worker stdout is
protocol-only and stderr is discarded; set transformers logging to errors only
and confirm no library prints prompts, tokens or vocabulary before adoption.

Persistent logs (owner decision, 2026-11-22). The app and the server each keep
a content-free log in `$XDG_STATE_HOME/hagig/logs/` (default
`~/.local/state/hagig/logs/`, relative XDG values ignored) on macOS and Linux
alike: `app.log` and `server.log`, one JSON object per line with an ISO
timestamp, a level, a fixed event name and allowlisted scalar fields (stable
codes, stages, modes, versions, counts, byte counts, durations, a model alias).
Never transcripts, audio, vocabulary, settings content, raw OS or library error
text, or file paths. Each file is 0600 in 0700 `hagig/` and `logs/`; an
existing symlinked, foreign or group/other-accessible directory or file is
refused untouched. At about 1 MiB a file is renamed to `<name>.1`, replacing
the previous one. A log that cannot be opened or written is skipped: logging
never stops the server or the app. The worker's stderr stays discarded (it runs
third-party libraries); the server logs worker lifecycle on its behalf. The
backend computes the directory and reports it as `settings show`'s `logs_dir`,
so the app has no path rules of its own. `hagig uninstall` removes the state
directory `hagig/`.

Ordinary errors must be actionable without leaking content: permission needed,
model missing/invalid, busy, no speech, worker failed, or deadline exceeded. A result
is not success if decoding failed. No crash dump or diagnostic export is enabled
by default. OS swap/crash services and third-party clipboard/destination retention
are separate boundaries; finite application tests cannot promise secure erasure
or control of all OS-managed storage.

Dependency review must cover native wheels, model loaders, tokenizers, processors,
chat templates, transitive dependencies, build hooks, and every automatic download
or telemetry path, including Hugging Face Hub and tokenizer download fallbacks.
Explicit installer traffic is distinct from forbidden runtime traffic. Observe
actual network attempts and local writes, not just successful connections. Test
missing/corrupt models with networking both available and blocked.

### Tool and dependency approval inventory

Repository guidance owns approval policy; this inventory records its application
to the milestone, not an additional grant:

| Surface | Approval / constraint |
| --- | --- |
| Python runtime | uv-managed CPython (python-build-standalone), pinned in the project; `uv.lock` committed |
| Server/CLI starting set | fastapi, uvicorn, pydantic, typer, httpx, numpy; stdlib `tomllib`; structlog from the template, configured for content-free fields only. No OpenTelemetry or pydantic-settings |
| Inference | transformers and PyTorch with their locked transitives (huggingface_hub, tokenizers, safetensors) for Qwen3-ASR; mlx and mlx-whisper (Apple Silicon only) for Whisper. Both subject to the §2 adoption gate; two in-tree engines behind one Protocol, no plugin framework |
| Swift client | swift-server AsyncHTTPClient for HTTP over the Unix socket; review its SwiftNIO transitives, including vendored BoringSSL, before adoption |
| Native editor/UI | Existing Swift/AppKit/SwiftUI and shared render harness; no external editor, Vim dependency or new tool |
| Build/test | uv, ruff, ty, pytest and just; copier for generating `backend/` from the template; existing Swift/Xcode commands; GitHub-hosted native CI; ask before any manual workflow dispatch |
| Network observation | Distro-packaged strace approved for Linux observation only, not an app dependency; other new development tools need specific approval |
| Not selected | Anything else, including audio/resampling libraries, needs owner approval first |
| Packaging | Ad-hoc signing; stage 0 DMG releases and casks in `mattjmcnaughton/homebrew-tap` (PRD amended 2026-12-17), each tag, release and tap change owner-approved; Developer ID certificates and notarization deferred |

## 11. Verification strategy

Map implementation tickets to the PRD's AC identifiers. Keep enduring tests at
public interfaces: API operations, CLI outcomes, and app-visible delivery
effects. Use temporary probes freely for spike evidence; do not retain tests of
private call order or decorative formatting.

| Layer | Evidence |
| --- | --- |
| Portable Python (pytest unit/integration/e2e) | Request limits, busy admission, upload-start and reservation deadlines, chunk-boundary validation, startup contention, configuration validation, malformed audio, upload disconnect, cancellation/late results, worker crash/deadline recovery, CLI stdout/errors/input preservation, Linux required-mode refusal |
| Inference integration | Each engine's actual pinned model through the same worker protocol; paired biased/unbiased fixtures and controls, supported WAV variants, long audio, cold/warm latency and memory; silence and noise outcomes for AC9, including the known prompt echo |
| macOS isolation | Real worker under `seatbelt-v1.sb`: outbound IPv4/IPv6/DNS denied while pipe IPC and inference work, with an unsandboxed connectivity control |
| macOS build | Swift target and the bundled interpreter/environment, signing and loading on macOS; Linux success is not a macOS build |
| Physical Mac | Record/Stop, permissions, microphone/device loss, native editor/keyboard routing, cancel/Copy races, second-device clipboard control, relocated local app and human usefulness; owner final tests deferred |
| Privacy | Distinct source inspection, observed network/write behavior, blocked-network operation; include failure and recovery paths |

Automated fake-worker tests should intentionally return results after cancellation,
reuse stale generations, crash while active, and stall. At least one real-worker
test must establish recovery after process death. Verify service/process cleanup,
not just returned text. An additional Apple device is needed for the observational
Universal Clipboard check; API inspection alone is not that evidence.

The prototype's browser checks establish only the HTML artifact's behavior.
GitHub-hosted macOS build, shared-view rendering and feasible automated native
interaction checks are the development path. Prove/inspect the Ready artifact
path before representative state collection; the synthetic shell has historical
render evidence, not real capture/editing evidence. Hosted checks do not replace
physical-Mac, second-device or human-corpus acceptance. Use synthetic non-sensitive
public fixtures only; do not assume acceleration availability in a VM. PRD §5
owns the AC-to-ticket/environment evidence matrix; do not duplicate it here.

## 12. Implementation sequence

| Risk investigation | Question, evidence, and exit decision | Unblocks |
| --- | --- | --- |
| Inference (S2 spike, `spike/inference-s2` branch) | Hosted macOS runs are done (§2). Remaining: a physical-Mac run of both Qwen3-ASR sizes and mlx-whisper for MPS/Metal latency and memory, which picks the Qwen size and the default engine. | Model manifest, worker |
| Native copy-only path (#21/#22) | Validate Record/Stop/cap/Cancel, editable Standard/Vim review, all currentHostOnly cut/copy routes and keyboard/accessibility behavior. No destination-identity or automatic-paste work in this milestone. | Usable capture/review/Copy, final platform acceptance |
| Packaging and privacy (#10/#23) | Can the bundled interpreter, environment and model run from a relocatable bundle without forbidden runtime behavior? Produce loader/install evidence plus separate source/network/write/blocked-network findings. Proceed, patch dependencies, or reject adoption. | Distribution layout, alpha installation |

Stop early on a privacy violation rather than spending effort on speed measurements.

Then implement vertical slices:

1. **Python backend:** generate `backend/` from the template; real CLI → REST
   server → isolated worker, explicit model install, WAV input, one active request,
   errors and cancellation, macOS Seatbelt enforcement. The Swift client switches to
   the REST API in the same change. AC8–AC13 as applicable.
2. **Record to review:** #21 Swift capture → same server → #22 editable in-memory
   transcript, explicit Copy/Dismiss, cap and permissions. AC3–AC5, AC9, AC14.
3. **Local bundle:** #23 can begin bundle feasibility early; its built artifact
   against integrated capture/editor/backend feeds final #10 acceptance. Do not
   make their issue closure dependencies circular.
4. **Daily-use alpha:** #10 held-out human measurements and mandatory privacy/
   failure evidence; owner physical Mac/second-device tests remain deferred, not
   satisfied by CI. #24 stage 0 distribution follows separately.

Each ticket should name a user-visible or risk-retirement outcome, relevant
ACs/constitutional boundaries, dependencies, bounded scope, verification environment,
and required evidence. Do not organize tickets as isolated Swift/server/CLI silos.
Create external tracker issues only when requested.

## 13. Decisions to review, and evidence still missing

Settled owner choices: Standard default, optional bounded Vim, menu-bar Record/
Stop plus (2026-11-22) configurable global shortcuts and a nonactivating panel,
5:00 cap/4:45 warning, local bundle before separate distribution,
required-default/explicit-disabled isolation, functionality-first numeric
measurements, and (2026-11-10) a Python backend managed with uv and
generated from the owner's template, REST over the private Unix socket with no
TCP, Swift AsyncHTTPClient, no Linux required-mode implementation initially,
and two engines behind one worker Protocol (Qwen3-ASR through transformers,
Whisper through mlx-whisper). Do not
reopen these as unanswered gates. Streamed uploads owning the request (§6),
WAV formats, restart-to-apply configuration, remaining resource caps and hard
deadlines retain their proposed status until implementation evidence validates
them; changes must not silently
alter safety/privacy commitments.

No review can substitute for these still-unverified facts:

- Qwen3-ASR size, the default engine, and each engine's latency, memory and
  long-input behavior on a physical Mac.
- MPS access from the worker under `seatbelt-v1.sb`. Hosted macOS VMs report no
  MPS device in either isolation mode; MLX Metal works under the policy there
  (#49).
- Silence/noise behavior for AC9: digital silence and an echo of the vocabulary
  prompt now answer no-speech in the server (Linux fake-engine tests); real
  microphone room noise, Whisper's "Thank you." on non-silent noise and a
  physical-Mac run remain unverified.
- Seatbelt enforcement for the Python worker, and Hugging Face/transformers
  offline behavior under it, on a physical Mac. Hosted macOS evidence (#49)
  shows outbound IPv4, IPv6 and DNS denied in the sandboxed worker against an
  unsandboxed control; the Python audit hook cannot observe native code.
- The relocated, ad-hoc-signed bundle (#48) on a physical Mac with TCC
  permissions; hosted relocation evidence exists.
- The AsyncHTTPClient and Python dependency privacy reviews.
- Native capture/editor/clipboard routing and cancellation boundary behavior.
- Global shortcut registration and conflicts, the shortcut panel's key and focus
  behavior (including whether keys return without the activation fallback) and
  the login item on a real Mac.
- Validated local app build/terminal launch recipe, hosted exact-head evidence,
  and owner final physical-Mac/human/second-device tests and consented fixtures.

If evidence contradicts an agreed product or constitutional requirement, document
the conflict and obtain an explicit decision; do not relabel an unsafe
implementation as satisfying the requirement. Missed numeric performance/usefulness
targets must be reported as measurements, not misrepresented as either passing
results or unagreed first-working-app blockers.
