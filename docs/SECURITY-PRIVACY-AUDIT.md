# Security and privacy audit: installing Hagig on a work Mac

Audited: 2026-11-24, at commit `20bf34d` on `main` (2026-11-22), then updated
2026-12-06 for the commit that ships it, which upgrades fastapi to 0.165.0 and
filelock to 4.3.2 to clear their advisories, and again 2026-12-07 for opt-in
external transcription (§2.3.1), which adds no dependency, and again
2026-12-17 for the uninstall's removal of saved API keys and for a check of
the external-only build (`just build-remote`) on a hosted Mac, which
corrected the runtime download source, the socket location and the leftovers
after uninstall. Re-check this document after a
dependency, model or sandbox change; it describes those commits, not later
ones.

This audit has three parts. **Part 1** is a short summary for you and your
security team. **Part 2** is the full record: what was checked, how, and the
evidence. **Part 3** is the dependency inventory (SBOM). Numbered footnotes at
the end give the sources.

What this audit is: a source review of this repository, its lockfiles and the
project's recorded test evidence, plus external research into the dependencies
and macOS mechanisms it relies on. What it is not: a penetration test, a review
of every line of PyTorch or MLX, or a run on a physical work Mac. The
[constitution](CONSTITUTION.md) commits the project to the same caution:
finite tests are not absolute privacy guarantees.

---

## Part 1: Summary

### Verdict

**Reasonable to install, after a quick check with your security team.** Hagig
is a local dictation tool with a small, well-understood network footprint.
It has no code path that sends your speech or transcripts anywhere, and the
process that runs the speech model is blocked from the network by macOS. That
is a design property checked by source review and hosted tests, not a
system-wide guarantee (see §2.3). The one exception is a mode you must turn on
yourself: **external transcription** sends each recording to a speech-to-text
API you configure (§2.3.1). It is off by default, labelled while on, and can
be left out of the build entirely (`just build-local`). The main questions for
a security team are not privacy leaks. They are:

- **an unreviewed binary:** you build it yourself and it is signed ad hoc;
- **a large dependency set:** the default build bundles 62 Python packages,
  including PyTorch, and resolves 19 Swift source packages (the external-only
  build bundles 31 Python packages, without PyTorch, transformers or MLX).
  Two pins (anyio and swift-crypto) are in the range of recently published
  advisories, though neither appears reachable in Hagig's use;
- **an early-stage project:** it has not yet been accepted on a physical Mac.

None of these blocks installation, but each is the kind of thing a corporate
policy may have a rule about.

### What Hagig does on your Mac

| Question | Answer |
| --- | --- |
| Does audio or text leave the Mac? | Not through Hagig in its default local mode. Only if you choose **External API** in Settings does each recording's audio (and your vocabulary, only if you also allow that) go to the provider you configured, which returns the transcript (§2.3.1). In local mode, transcription runs locally, and there is no account, telemetry, analytics or crash reporting.[^code-nonet] Only the speech-model process is blocked from the network by macOS; the app, server and CLI make no requests during dictation by design but are not sandboxed. Once you copy text, the clipboard and the apps you paste into are outside Hagig's control. |
| When does it use the network? | In local mode, twice, both started by you: `just build` downloads the locked packages and the Python runtime, and **Download…** fetches one model from Hugging Face (plus a converter script from GitHub for Whisper).[^installer][^bundle] In external mode, also once per recording, to the configured provider only. |
| Is anything saved? | Settings, models, logs and, only if you save one, an external provider's API key in your login Keychain. Audio is held in memory only, and Hagig writes no transcripts to disk; the optional `hagig transcribe` command prints its transcript to your terminal. Logs never contain transcripts, vocabulary or paths, but they do record usage metadata: when you recorded, how long, byte counts and which model.[^readme-logs][^applog] |
| Which permissions does it ask for? | Microphone only. Global shortcuts use an API that needs no Accessibility or Input Monitoring permission.[^hotkey] It never reads other apps' text and never pastes or presses Return. |
| Does it listen all the time? | No. It records only after you press Record or the shortcut, stops after five minutes at most, and shows a recording indicator in the menu bar. |
| Clipboard? | **Copy** writes with Apple's current-device-only option, so Universal Clipboard does not send the text to your iPhone or other Macs.[^pasteboard] Clipboard managers and the app you paste into can still keep it. |
| Is it running in the background? | A per-user service stays running after the app quits: the server, and after the first dictation the worker with the model loaded (1.6–4 GB of memory, with no idle unloading).[^warm] In external mode, the only mode of the external-only build, the worker loads no model; it holds the API key in memory instead, until the service stops. It is reachable only through a private file socket (no TCP port).[^socket] `just stop` stops it. |
| Can it be fully removed? | Mostly. `just uninstall` lists and removes the app, settings, models, logs, runtime files and any API keys saved in the login Keychain, and tries to reset the microphone permission (it warns if that fails). It leaves the cloned repository, uv's download cache and the Python it downloaded, a small graphics cache macOS creates for the app (`$(getconf DARWIN_USER_CACHE_DIR)com.mattjmcnaughton.hagig`), a disabled login-item record kept by macOS, and the build tools (Xcode, uv, just).[^readme-uninstall][^uninstall] |

### Risk summary

Ranked from most to least likely to matter to a corporate security team.

| # | Risk | Severity | Why it is acceptable, or what to do |
| --- | --- | --- | --- |
| 1 | **Unreviewed, ad-hoc-signed binary.** You build it locally, or install a release DMG or cask that needs a Gatekeeper override; it is not notarized and does not use the hardened runtime. Endpoint tools (Santa, Jamf, CrowdStrike) may block it or flag it.[^santa] | Medium (policy) | Ask before installing. Offer the commit SHA, this document, and the SHA-256 of the built executables for a binary allowlist rule (§2.11). Santa's code-hash (CDHASH) rules do not apply to this build. |
| 2 | **Large dependency set.** 62 Python packages (31 in the external-only build) and 19 resolved Swift packages, with PyTorch, transformers and MLX the largest. Any of them could carry a vulnerability or a compromised release. Maintainers' own advisories, published 2026-10-20 to 2026-11-22, covered four pins; fastapi and filelock have since been upgraded past theirs. Still in range: **anyio 4.16.0** (high, shell injection, no fix yet) and **swift-crypto 4.5.2** (three, one critical). OSV, the usual scanner database, lists none of them.[^py-adv][^swift-crypto] | Medium | Neither appears reachable (§2.6): Hagig calls none of the affected anyio functions, and swift-crypto is not linked into the app (confirmed from the built binary's symbols). Track anyio for a fix; moving to swift-crypto 5.1.2+ needs a check against Xcode 16.4. Python versions and hashes are pinned in `uv.lock`; packages newer than one week are excluded whenever the lock is regenerated.[^exclude-newer] Some build inputs are not pinned (§2.6). |
| 3 | **Network isolation covers networking only, and only for the speech model.** The speech model runs in a separate process that macOS blocks from the network. It can still read and write your files like any program you run. The app, server and CLI have no such block. Apple has deprecated the mechanism (`sandbox-exec`), though Chrome and OpenAI Codex still rely on it.[^seatbelt-profile][^seatbelt-status] | Low–Medium | It stops libraries from using the network incidentally (telemetry, auto-download, update checks). It does not contain deliberately malicious code in a dependency or model loader: an allow-default profile leaves known escapes, and file access allows indirect routes (§2.4). Defense in depth, not a full sandbox. Leave `network_isolation = "required"` (the default) on. |
| 4 | **Model provenance.** You pick between Qwen3-ASR (Alibaba Cloud) and Whisper (OpenAI, converted with Apple's script). Some organizations have rules about Chinese-origin model weights.[^sovereignty] | Low (technical), possibly policy | Weights are data: safetensors files downloaded from a pinned revision and checked against recorded SHA-256 hashes (Whisper's converted weights are hashed at install, not against a published value), loaded without model-supplied Python code.[^manifest] Qwen also ships a Jinja chat template, which transformers renders; the native parsers and the template are trust boundaries that the hash pinning covers. Running them locally sends nothing back to the publisher. If your policy restricts Qwen, choose **Whisper large-v3 turbo**. |
| 5 | **Whisper setup runs a downloaded script.** Installing Whisper runs Apple's `convert.py` from GitHub once, outside the network sandbox, and it imports PyTorch. | Low | It is pinned to one commit and checked by SHA-256 before it runs, and it gets a stripped environment with offline settings.[^installer] Qwen needs no script. |
| 6 | **Experimental build.** It has run end to end only on hosted macOS virtual machines, not on a physical Mac.[^readme-status] | Low (security), Medium (reliability) | This affects reliability more than security. Expect rough edges. |
| 7 | **Local same-user trust.** Hagig trusts every program running as your user. Such a program can use the service socket to transcribe or stop the service, could stand in for the server and receive new recordings (the app checks the socket's owner and permissions, not which program answers), or could inject code into the app, which lacks the hardened runtime. | Low | Software running as you can already read your files and, with the right permissions, your microphone. This is the usual trust model for unsandboxed Mac apps, but state it to your security team. macOS may ask for microphone access again if the main executable changes, but that is unverified, and it would not cover the bundled Python files (which receive every recording) or `config.toml`, which a same-user program could also edit.[^tcc][^same-user] |
| 8 | **External mode, if you turn it on, uploads audio.** Each recording goes to the provider you chose (OpenAI, OpenRouter or a custom address) under that provider's retention terms, from a worker process that is *not* network-blocked. The API key sits in your login Keychain, readable by any program running as you. | Low (off by default), policy if enabled | Leave it off unless your company approves that provider for voice data. It is never selected automatically and never falls back. `just build-local` builds an app without it; `just build-remote` builds one without local models. Details and limits in §2.3.1. |
| 9 | **Building needs Xcode and other tools.** A full Xcode install (16.4 or 27.2), roughly 10 GB or more, from Apple. Its first launch needs an administrator password. Xcode 16.4 runs on macOS up to 26.1.x and 27.2 needs macOS 26.6 or later, so a Mac on macOS 26.2 to 26.5.x cannot build Hagig with either.[^xcode-fl][^xcode-req] | Low (security), possibly policy | Xcode is Apple-signed and widely approved for engineers. If you are not an admin, IT installs it. Hagig needs no simulators, debugging rights or Developer Tools exceptions. Prefer IT-managed installs of uv and just over `curl … \| sh`. See §2.9. |

### What is not a risk here

- **No telemetry or uploads in Hagig's code.** It contains no analytics,
  crash reporting or update checks. The speech process sets Hugging Face's
  offline and no-telemetry switches, and refuses to start if the network
  block cannot be applied.[^code-nonet][^hf-env]
- **No Python code or pickled weights from model files.** Pickle-based formats,
  which can run code when loaded, are refused. Only safetensors weights are
  accepted, and transformers' `trust_remote_code` is always off.[^manifest][^pickle]
- **No surprise downloads.** A missing or corrupt model shows an error; it
  never triggers a download. mlx-whisper's built-in auto-download is
  disabled.[^mlx-dl]
- **No keystroke or screen access.** Hagig does not request Accessibility,
  Input Monitoring or Screen Recording permissions.

### Recommended conditions for installing

1. Check your company's policy on self-built and open-source developer tools,
   and on Chinese-origin AI models if you want Qwen.
2. Build from a commit you have read, such as the one above, and keep the
   build command's output.
3. Keep **Block the transcription worker's network** on (the default), and
   leave Transcription on **On this Mac** (the default) unless your company has
   approved an external speech-to-text provider. To rule it out, build with
   `just build-local`.
4. If your clipboard manager syncs or keeps history, exclude Hagig or turn
   syncing off **before** copying sensitive dictation; clearing the clipboard
   afterwards cannot undo what was already captured.
5. Re-check advisories and Part 3 when you update (`git pull`), using §2.11.

### Questions to bring to your security team

- Can I run a locally built, ad-hoc-signed app, or does it need an allowlist
  entry (by the binaries' SHA-256)?
- Is PyTorch or MLX already approved on developer machines?
- Is Xcode already approved, and if I am not an admin, can IT install it
  (with its first-launch components) for me?
- Is there a rule against Qwen (Alibaba) model weights run locally? If so, I'll
  use Whisper only.
- Is a per-user background service that listens on a Unix socket (no TCP port)
  acceptable?
- If I want external transcription: which speech-to-text providers, if any, are
  approved for voice data, and may an API key live in my login Keychain?

---

## Part 2: Full record

### 2.1 Scope and method

| Evidence type | What was done |
| --- | --- |
| Source review | Read the backend launcher, Seatbelt profile, installer, manifests, engines, server socket and paths code; the macOS pasteboard, hotkey, login-item and logging code; `bundle.sh`; both lockfiles. |
| Recorded project evidence | Read the backend guidance's "Engine auto-download audit (#49)", which records source inspection, runtime observation and blocked-network runs on hosted macOS.[^audit49] **Not re-run for this audit.** |
| External research | OSV queries for every pinned Python version; GitHub repository advisories for all 19 Swift packages; PyPI metadata; vendor documentation; Apple documentation and developer forums. Sources are in the footnotes. |
| Independent review | Two separate reviewer agents checked a draft of this document against the code and primary sources; their corrections are included. |
| Not done | No physical-Mac run, no packet capture, no review of native library code (PyTorch, MLX, tokenizers, hf-xet), no review of model weights. |

The constitution separates three kinds of privacy evidence (§6): source
inspection, runtime observation, and operation with networking blocked.[^const6]
Passing one does not establish the others. The project's own records state that
**no dependency has formally passed its privacy adoption gate yet**.[^readme-privacy]

### 2.2 Architecture and trust boundaries

```
Hagig.app (Swift, menu bar)    ── microphone, editor, Copy
   │  HTTP/1.1 over a Unix socket (0600, in a 0700 per-user runtime dir, §2.8)
   ▼
hagig server (Python, FastAPI/uvicorn)   ── settings, request state, logs
   │  stdin/stdout pipes, length-prefixed frames
   ▼
hagig worker (Python + PyTorch or MLX)   ── speech model, under sandbox-exec (deny network*)
   or, in opt-in external mode only:
hagig worker (Python + httpx)            ── one HTTPS POST per recording to the configured
                                            provider; no model, not network-blocked

hagig CLI  ── `model install`: the only runtime code that makes network requests
              (not sandboxed; Whisper's converter also runs here, unsandboxed)
```

- **Microphone and UI.** Swift captures audio into memory and sends it to the
  server over the socket. The microphone usage string says recordings stay in
  memory.[^infoplist]
- **Server.** Listens only on a Unix socket created with umask `0177`; it checks
  that the socket is `0600` and owned by you, inside a `0700` directory it also
  checks. A symlink or wrong owner fails closed.[^socket]
- **Worker.** Launched as `sandbox-exec -f seatbelt-v1.sb python -I -m
  hagig.worker`. The environment is an allowlist of `HOME`, `TMPDIR` and `PATH`
  plus the offline variables, so no proxies, tokens or `PYTHON*` settings pass
  through. stderr is discarded so nothing can leak to logs.[^launcher]
- **Installer.** Runs in the CLI process, not the worker or server.[^installer]

### 2.3 Network behavior

| When | Destination | Initiated by | Verification |
| --- | --- | --- | --- |
| `just build` | PyPI (`files.pythonhosted.org`), uv's Python runtime download (a python-build-standalone build from Astral's mirror, `releases.astral.sh`, unless `UV_PYTHON_INSTALL_MIRROR` names another),[^pbs] SwiftPM fetches from GitHub | You | `uv sync --frozen` installs exactly the lockfile's versions and SHA-256 hashes; Swift resolves from `Package.resolved`, but plain `swift build` may update it, so check `git status` after building. The `hatchling` build backend is resolved at build time and not locked (§2.6).[^bundle][^unpinned] |
| **Download…** a model | `huggingface.co` and its CDN (`*.hf.co`, `*.huggingface.co`); `raw.githubusercontent.com` for Whisper's converter | You, after a confirmation dialog | HTTPS only, default port only, at most five redirects, each checked against the allowed hosts; the size and SHA-256 of every file are checked while streaming.[^installer] |
| Behind a corporate proxy | same hosts | n/a | The downloader ignores proxy variables and `SSL_CERT_FILE` (`trust_env=False`) and uses certifi's CA bundle, so a required proxy or TLS-inspecting gateway makes the download fail rather than pass through. Allow `huggingface.co`, its CDN hosts (a reviewer saw `us.gcp.cdn.hf.co`) and `raw.githubusercontent.com`.[^proxy] |
| External mode (opt-in) | The configured provider's `<base>/audio/transcriptions` only | You, by choosing External API; then each recording | The remote worker's one outbound connection; see §2.3.1. |
| Normal dictation (local mode) | none | n/a | The worker runs under `(deny network*)`. Recorded runs on hosted macOS show both engines transcribing with the network blocked, and no DNS lookups or socket events with it available.[^audit49] |

What the installer sends to Hugging Face: ordinary HTTPS `GET` requests from
`httpx`. It does not use the Hugging Face Hub client, its cache or your HF
token,[^installer] so the `transformers/...; session_id/...` user agent that
transformers sends to the Hub is never used.[^hf-ua] uv adds OS, CPU and
Python version metadata to its User-Agent when downloading packages during
the build ("linehaul").[^uv-linehaul]

Known limit of the runtime observation: the Python audit hook does not see
native code that bypasses Python, so a direct-IP connection from native code
would not show in that observer. The Seatbelt block covers that case for the
worker's incidental network use (§2.4), and is why it is on by default.[^audit49] The app, server and CLI are
not network-blocked; the claim for them rests on source review (they contain
no outbound request except the installer's) and on the hosted test runs, which
are finite.

### 2.3.1 External transcription (opt-in)

Added 2026-12-07 under the constitution's amendment of that date. Local is the
default; the server uses external mode only when `[transcription] mode =
"external"` is in the settings file, which only the user's own choice in
Settings (or a hand edit) writes.

**What leaves the Mac, and when.** One HTTPS `POST <base>/audio/transcriptions`
per recording, after you press Stop, as `multipart/form-data`: the recording
as 16-bit 16 kHz mono WAV (at most about 9.6 MB for the five-minute cap), the
model name, `language=en` and `response_format=json`. Your vocabulary goes as
`prompt` only when **Also send vocabulary as a hint** (`send_vocabulary`) is
also on. The API key goes in `Authorization: Bearer`. The transcript comes
back in the response. Nothing else is sent: no logs, settings, device or
user identifiers. The provider's own logging and retention apply to what it
receives.[^remote-engine]

| Provider | Base URL | Notes |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` (fixed) | Default model `gpt-transcribe`. |
| OpenRouter | `https://openrouter.ai/api/v1` (fixed) | Same path as OpenAI. OpenRouter documents base64 JSON (`input_audio`) as its own format and also accepts the OpenAI-style multipart upload Hagig sends, up to 25 MB; it routes to an upstream provider (OpenAI, Groq and others), so audio reaches that provider too.[^openrouter-stt] |
| Custom | Your URL | `https://` only, or `http://` to `localhost`, `127.0.0.1` or `::1`; no credentials, query or fragment in the URL. |

**Which process makes the call.** Neither the app, the server nor the CLI.
The server starts a *separate* worker for external mode (`python -I -m
hagig.worker` with the same allowlisted environment, no `sandbox-exec`) and
gives it the address, model, key and (if allowed) vocabulary in its first
pipe frame. That worker imports only `httpx`, not PyTorch, transformers or
MLX, and loads no model. httpx ignores proxy and `.netrc` settings
(`trust_env=False`) and follows no redirects, so audio and the key reach only
the configured address. A recorded run against OpenRouter on 2026-12-07 found
that this worker was the only Hagig process with a TCP socket during
dictation.[^live-run] In local mode nothing here runs: the local worker is
started exactly as before, under `(deny network*)`, and §2.4 is unchanged.

**The API key.** Saved with `hagig key set <provider>` (the app's
**Replace…** calls it), which reads the key from stdin and stores it with
Apple's `/usr/bin/security` as a generic password in the login Keychain:
service `com.mattjmcnaughton.hagig.api-key`, account the provider name, so a
key is only sent to the provider it was saved for. It never appears in a
command line, an environment variable, `config.toml`, a log or an error. The
server reads it each time it starts a remote worker and passes it on the pipe.
Limits: because the item trusts `security` itself, any program running as you
can read it without a prompt (the same-user trust in risk 7), and it is in
the worker's memory while it runs; a warm worker keeps it until the service
stops. `hagig key remove <provider>` (the app's **Remove**) deletes one item,
and `hagig uninstall`, which `just uninstall` runs, deletes the items for all
three providers.[^credentials][^uninstall]

**No fallback.** If the provider is unreachable, refuses the key or returns
an error, the recording ends with `external_unreachable`,
`external_unauthorized`, `external_rejected` or `external_failed` (a missing
key is `credential_unavailable`). Hagig retries nothing, never transcribes on
the Mac instead and never downloads a model in response. Switching back to
local is a choice in Settings.[^protocol]

**What external mode skips.** No model download, no model in memory (local
models take 1.6–4 GB; the remote worker's own memory use has not been
measured), and no network sandbox for that worker, because it
needs the network. These are skipped per launch, from the settings. To skip
them at install time, `just build-remote` builds an app without PyTorch,
transformers, MLX or local models; `just build-local` builds one without the
external engine, so external mode cannot be turned on at all. Each bundle
records which engines it carries, and a mode its build lacks fails with
`engine_not_installed`.[^bundle]

### 2.4 The network sandbox in detail

The whole policy is:[^seatbelt-profile]

```scheme
(version 1)
(allow default)
(deny network*)
```

- **What it does.** The kernel refuses network operations for the worker and
  anything it starts. If `sandbox-exec` or the profile is missing, the worker
  does not start (`isolation_unavailable`); it never silently runs
  unsandboxed. Disabling it takes an explicit setting.[^launcher][^const5]
- **What it does not do.** It does not restrict file access, process creation
  or IPC. The worker can read anything you can. The profile's own comment says
  it is "Not a filesystem, process-creation or general application sandbox."
  Security researchers have shown that under an `(allow default)` profile,
  sandboxed code can mount devfs, build an app bundle and `open` it, so Launch
  Services starts a process entirely outside the sandbox that can reach the
  network; Apple's fix for CVE-2023-32364 does not help under allow-default.
  File access also allows indirect routes, such as writing into synced folders
  or `~/Library/LaunchAgents`, or editing `config.toml` to set
  `network_isolation = "disabled"`. None of this was tested against
  Hagig.[^pillar]
- **Platform status.** Apple's man page marks `sandbox-exec` deprecated.
  OpenAI notes that "third-party software, including Google Chrome and
  Chromium, continues to rely on Seatbelt", and plans to keep using it in
  Codex.[^seatbelt-status] Third-party testing reports that it still enforces
  on macOS 15 and macOS 26.[^seatbelt-26] The Mac's own sandbox flaws, such as
  CVE-2025-24119 (fixed in macOS 15.3), are patched through normal macOS
  updates.[^cve-sbx]

**Assessment:** a sound, narrow control for what it is good at: stopping
libraries in the speech-model process from using the network incidentally,
such as telemetry, auto-downloads and update checks. It does not contain
deliberately malicious code in a dependency or model loader, and a security
team should not mistake it for an App Sandbox.

### 2.5 Model provenance and loading

| Model | Publisher | License | Pinned revision | Files | Size |
| --- | --- | --- | --- | --- | --- |
| Qwen3-ASR 0.6B | Qwen (Alibaba Cloud) | Apache-2.0 | `7f1569a4…` | safetensors + JSON/Jinja configs | ~1.6 GB |
| Qwen3-ASR 1.7B | Qwen (Alibaba Cloud) | Apache-2.0 | `bcd2b5b7…` | safetensors + JSON/Jinja configs | ~4.1 GB |
| Whisper large-v3 turbo | OpenAI; converted by Apple's `mlx-examples` script at `c1af8c46…` | MIT (model and script) | `41f01f3f…` | safetensors + config; converter output is safetensors | ~1.6 GB |

Sources: the manifests in `backend/src/hagig/manifests/`,[^manifest] checked
against the Hugging Face API, which confirms the license and safetensors-only
weights for each repository.[^hf-repos]

Loading controls:

- A manifest that lists any `.bin`, `.pt`, `.pth`, `.pkl`, `.pickle` or `.ckpt`
  file is rejected (`manifest_pickle`), and one without safetensors is rejected
  too.[^manifest] This matters because pickle loading can run arbitrary code;
  PyTorch's own documentation says to never load such data from an untrusted
  source.[^pickle]
- Qwen loads with `local_files_only=True`, `trust_remote_code=False` and
  `use_safetensors=True`. The pinned configs have no `auto_map`, so no Python
  code ships with the model.[^engines]
- Whisper's loader is patched so its Hugging Face auto-download cannot be
  reached. mlx-whisper's tokenizer reads its own bundled vocabulary files by
  design, so tiktoken's download path is never used.[^mlx-dl]
- Installs are atomic. A new version is published by renaming a directory and
  swapping a `current` symlink, so a failed download never damages a working
  model. Downloaded files and the install record are created `0600` with
  `O_NOFOLLOW` in `0700` directories. Whisper's converted files are written by
  `convert.py` with ordinary permissions; Hagig hashes them after conversion,
  and that install record, not an upstream hash, is their pin.[^installer][^model-perms]

**Data-sovereignty note on Qwen.** Australia's ASD warns that open-weight
models carry provenance and supply-chain risk, and that "tampered weights …
may introduce hidden behaviours … or backdoors that routine testing is unlikely
to detect". Stanford HAI notes that the data-transfer risk "is significantly
mitigated by running the model locally".[^sovereignty] For a speech-to-text
model whose output you read before using, the most direct harm from a
tampered model is wrong or misleading text. Data theft is less likely: it
would first need a flaw in the native weight or template parsing, and the
worker has no direct network access. It could still read files, and escape
routes exist (§2.4), which is why the hash pinning matters. A
policy that bans the model by origin still applies regardless; Whisper is the
alternative.

### 2.6 Dependency inventory

Runtime package versions are pinned in [`backend/uv.lock`](../backend/uv.lock)
and [`clients/macos/Package.resolved`](../clients/macos/Package.resolved). The
build excludes development tools (pytest, ruff, ty) and platform-only packages that
macOS does not install: `torch+cpu` (Linux), `httpx2-jsfetch` (browser
WebAssembly) and `colorama` (Windows).

The default build (`just build`) and the local-only build (`just
build-local`) ship **62 third-party Python packages** and a Python 3.12
runtime. The external-only build (`just build-remote`) ships only the 31
server and CLI packages and the runtime; its bundle step fails if torch,
transformers or MLX is present. Every build's Swift side resolves **19 source
packages**, of which 12 are linked into the app according to the package
manifests (Part 3). [Part 3](#part-3-software-bill-of-materials-sbom) lists
each one with its publisher, what it does and why it is included. In short:

| Group | Count | Largest or most security-relevant |
| --- | --- | --- |
| Server and CLI (every build) | 31 | fastapi, uvicorn, pydantic, httpx |
| Qwen engine (PyTorch; not in the external-only build) | 20 | torch, transformers, tokenizers, safetensors, huggingface-hub |
| Whisper engine (MLX; not in the external-only build) | 11 | mlx, mlx-whisper, numba/llvmlite, scipy, tiktoken |
| Swift app (resolved) | 19 | async-http-client, swift-nio, swift-nio-ssl (bundles BoringSSL) |

**Build-only tools** (not shipped): Xcode 16.4 or 27.2, uv and just; and the
`hatchling` build backend with its dependencies, resolved at build time and not
locked.

**Notable packages**

- **httpx2 / httpcore2** look like typosquats but are legitimate. They are
  Pydantic's maintained fork of httpx, adopted officially by
  huggingface_hub 2.0. One caveat: their PyPI wheels carry no publish
  attestation, whereas huggingface-hub's and hf-xet's do.[^httpx2]
- **hf-xet** is Hugging Face's own transfer library. Hagig reaches it only
  through Hub downloads, which no engine path calls.[^audit49][^hf-env]
- **opentelemetry-api** is pulled in by fastapi. Without an SDK and exporter it
  is a documented no-op and sends nothing.[^otel]

**Known vulnerabilities.** As of 2026-11-24, rechecked for the upgraded
packages on 2026-12-06:

- **Python:** OSV returned no advisories for any of the 62 pinned versions,
  but the packages' own GitHub repository advisories covered three of them.
  OSV does not yet carry these records, so its silence is not enough on its
  own.[^osv][^py-adv]
  - **fastapi:** GHSA-f56c-v883-vx8r (high, 2026-11-17), denial of service via
    quadratic processing of request parameters, affected 0.162.0 and was fixed
    in 0.163.2. **Resolved:** upgraded to 0.165.0.
  - **anyio 4.16.0:** GHSA-g36m-r6gw-cj73 (high, 2026-11-19), `run_process`
    and `open_process` run a single `PathLike` command through the shell; no
    fix yet. Hagig's code does not call anyio's process functions; whether
    starlette or httpx reach them was not checked.
  - **filelock:** GHSA-386w-3w6q-9c53 (low; fixed 4.2.12),
    GHSA-jcf5-mpj4-xfg8 (medium), GHSA-69rv-9gxw-r2jh and GHSA-gvhc-qmqx-22pq
    (low; fixed 4.3.0) affected 4.2.7. **Resolved:** upgraded to 4.3.2, which
    is outside every published range.
- **Swift:** GitHub repository advisories show the pinned **swift-crypto 4.5.2**
  in the affected range of three Apple advisories, all fixed in 5.1.2 or
  earlier: GHSA-rch3-xxjq-365j (critical; X25519 accepts low-order public
  keys), GHSA-jwv7-rv4f-rff2 (high; VOPRF input length) and GHSA-c24m-vphm-p22w
  (medium; scrypt `maxMemory`). OSV did not report these, so its silence is not
  enough on its own.[^swift-crypto] Reachability is a separate question:
  Hagig's code uses none of these APIs, and swift-crypto is not linked into
  the app: a release `HagigShell` built on 2026-12-06 has no swift-crypto,
  swift-certificates or swift-asn1 symbols, while it has thousands from
  `NIOSSL` (Part 3, §3.5). The other 18 Swift pins are outside every published
  advisory range.

Several older advisories were fixed at or before the pins, for example:

- transformers: CVE-2026-4372 (RCE, fixed 5.3.0) and CVE-2026-80047 (affected
  4.57.0 to 5.16.1);
- torch: CVE-2025-32434 (`torch.load` RCE, fixed 2.6.0) and CVE-2026-24747
  (checkpoint RCE, fixed 2.10.0);
- mlx: CVE-2025-62608 and CVE-2025-62609 (fixed 0.29.4);
- urllib3: three advisories, all fixed in 2.8.0;
- swift-nio-ssl: GHSA-xfxg-9975-pc2j (fixed 2.37.2).

Some pins trail the latest release with no advisory in between, for example
transformers 5.24.0 and pyyaml 6.0.4. Advisory databases lag,
so re-check on update.

**Supply-chain controls in the repository**

- Lockfile hashes: `uv sync --frozen` refuses runtime packages that do not
  match `uv.lock`.[^bundle]
- **Not pinned:** the build backend (`hatchling`, unversioned in
  `pyproject.toml`) that uv uses to build Hagig's own wheel on every
  `just build`, along with its dependencies (a reviewer saw hatchling 1.33.0
  with packaging, pathspec, pluggy, tomlkit and trove-classifiers); these run
  with your privileges and network access, without lockfile hashes. Also the
  exact Python patch version (`requires-python ==3.12.*`, so whichever
  uv-managed 3.12.x your uv selects: 3.12.14, released 2026-08-12, with uv
  0.12.9, which predates the 3.12.15 and 3.12.16 security releases of
  2026-09-30 and 2026-10-25; the interpreter was not covered by the advisory
  check); and the versions of uv, just and
  Homebrew. For an approval, verify the specific built artifact, not only the
  lockfiles.[^unpinned]
- A one-week cooldown (`exclude-newer = "1 week"`), with a recorded exception
  for transformers 5.22.2. It applies when the lock is regenerated, not at
  `uv sync --frozen`.[^exclude-newer]
- The bundle build removes uv's `_virtualenv.pth` and setuptools'
  `distutils-precedence.pth`, then refuses any remaining `.pth`,
  `sitecustomize.py` or `usercustomize.py` file, which Python would run at
  startup. It also checks byte-for-byte that the
  bundled backend matches the checkout.[^bundle]
- Every process uses `python -I` (isolated mode), so `PYTHONPATH`, user
  site-packages and the current directory are ignored.[^launcher]
- CI actions are pinned to commit SHAs (`.github/workflows/`).

### 2.7 macOS integration

| Area | Behavior | Evidence |
| --- | --- | --- |
| Code signing | Ad hoc (`codesign --sign -`), no hardened runtime, not notarized. Built locally, so no quarantine flag and no Gatekeeper prompt. A release DMG or Homebrew cask is quarantined, so Gatekeeper blocks its first launch, and each new version's, until the user chooses Open Anyway or removes the quarantine flag (observed on a hosted macOS 27.2 VM). | `bundle.sh`[^bundle]; Apple: ad-hoc binaries "cannot pass through Gatekeeper".[^adhoc] |
| Microphone (TCC) | Requested on first recording. An ad-hoc signature's identity is tied to that exact code, so macOS asks again whenever the code changes, such as after a rebuild with changes. Not yet observed on a physical Mac. | Apple TN3127.[^tcc] |
| Endpoint allowlisting | Santa cannot match ad-hoc code by signing ID, and its CDHASH rules apply only under the hardened runtime, which this build lacks, so use BINARY (file SHA-256) rules. Each rebuild changes the hashes. | Santa docs.[^santa] No primary docs were found for CrowdStrike or Jamf, and behavior on your work Mac is unverified. |
| Code injection | No hardened runtime, so other software running as you can inject libraries into the app. | `clients/macos/AGENTS.md`[^same-user] |
| Global shortcuts | Carbon `RegisterEventHotKey`; no Accessibility or Input Monitoring. | Code[^hotkey]; supported by developer documentation, but no Apple primary source was found. |
| Clipboard | `prepareForNewContents(with: .currentHostOnly)`; the editor's own copy paths are routed through it so none bypass it. | Code and Apple docs.[^pasteboard] The project has not yet verified this on a second device.[^readme-status] |
| Login item | `SMAppService.mainApp`, off by default; macOS may ask for approval. | `Shell.swift` |
| Paste | Never automatic. Hagig does not read the focused app's content. | README, constitution §3 |

### 2.8 Data at rest

| Path | Contents | Permissions |
| --- | --- | --- |
| `~/.config/hagig/config.toml` | Model choice, editor mode, vocabulary terms, shortcuts, isolation mode, transcription mode, provider, custom base URL and external model (never the API key) | Written atomically as `0600` by the bundled helper the app calls[^settings] |
| `~/.local/share/hagig/models/` | Model files and an install record with their hashes | Hagig-created directories `0700` and downloads `0600`; Whisper's converted files use ordinary permissions[^model-perms] |
| Login Keychain, service `com.mattjmcnaughton.hagig.api-key` | External providers' API keys, only if you save one (account `openai`, `openrouter` or `custom`) | Keychain item; readable by programs running as you (§2.3.1). Deleted by `hagig uninstall` |
| `~/.local/state/hagig/logs/` | `app.log` and `server.log`: fixed event names and error codes, plus content-free usage metadata (timestamps, durations, byte counts, model, input source); about 1 MiB each plus one rotation | `0700` directory[^applog] |
| `$XDG_RUNTIME_DIR/hagig/` when `XDG_RUNTIME_DIR` is an absolute path to a `0700` directory you own; otherwise the per-user temp dir's `hagig/` (`$(getconf DARWIN_USER_TEMP_DIR)hagig`) | Socket and lock files (`server.sock`, `server.lock`) | `0700` directory, `0600` files[^socket] |
| `$TMPDIR/torchinductor_<user>` | An empty directory that PyTorch creates on import (default and local-only builds) | Content-free; recorded, not prevented; uninstall leaves it[^audit49] |
| `$(getconf DARWIN_USER_CACHE_DIR)com.mattjmcnaughton.hagig/` | `com.apple.metalfe`, a graphics shader cache macOS creates when the app draws; no Hagig data | Created by macOS, seen with the external-only build; uninstall leaves it |

Paths are the XDG defaults; `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and
`XDG_STATE_HOME` move them. The vocabulary list is the only potentially
sensitive configuration (for
example, internal project names). It is kept out of logs and error
messages.[^readme-logs]

### 2.9 Build prerequisites: Xcode, uv and just

Hagig has no prebuilt release, so you build it. `bundle.sh` accepts only Xcode
16.4 or 27.2, selected through `DEVELOPER_DIR` or `xcode-select`; the
Command Line Tools alone do not pass that check.[^bundle] Apple supports
Xcode 16.4 on macOS 15.3 through 26.1.x, and Xcode 27.2 on macOS 26.6 or
later.[^xcode-req] A Mac running macOS 26.2 to 26.5.x therefore has no
supported Xcode that the build accepts. That limits where you can build, not
where the built app runs. The README and `clients/macos/AGENTS.md` now say
the same.

What installing Xcode does to the Mac:

| Effect | Detail | Needs admin |
| --- | --- | --- |
| Download | From the Mac App Store (latest version only, auto-updates) or Apple's developer downloads page (any version; free Apple Developer sign-in). Hagig needs a specific version, so use the downloads page or `xcodes`. The `.xip` archive's signature is verified as it expands.[^xcode-fl] | Copying into `/Applications` usually does; `~/Applications` does not |
| Disk | Roughly 10 GB or more once expanded (Xcode 15 was about 11.7 GB in a 2023 article; 16.4 and 27.2 were not measured), plus `~/Library/Developer` caches. Simulator runtimes are optional components that Hagig does not need.[^xcode-fl][^xcode-components] | No |
| First launch | Accept the Xcode and SDK license, and install "additional components" into system locations. On a standard (non-admin) account, these steps prompt for an administrator; IT can run `xcodebuild -license accept` and `xcodebuild -runFirstLaunch` as root instead. The license must be re-accepted after major updates.[^xcode-fl] | Yes |
| Default toolchain | Only changes if you run `sudo xcode-select -s`. `just build` can use `DEVELOPER_DIR` instead, which leaves the system default alone; without it, `bundle.sh` uses `/Applications/Xcode_16.4.app` if present. | Only for `xcode-select` |
| Debugging rights | Using the debugger or Instruments on a process prompts for authorization unless `DevToolsSecurity` is enabled. Hagig's build does not debug anything, so leave it off.[^xcode-fl] | Yes, to enable |
| Developer Tools privacy pane | macOS lets apps listed under Privacy & Security › Developer Tools "run software that doesn't meet the system's security policy." Hagig needs no app listed there.[^devtools-pane] | Yes, to change |

**Assessment:** Xcode is Apple's own signed toolchain, required here by
Hagig's build script, so it adds little supply-chain risk. Its ramifications are practical: disk space, admin rights on first
launch, and a compiler toolchain on the machine, which some organizations
track. The non-default developer relaxations (`DevToolsSecurity`, the
Developer Tools pane, and making every user a member of `_developer`) are not
needed for Hagig.

uv and just are small command-line tools. The README suggests
`curl -LsSf https://astral.sh/uv/install.sh | sh`, which runs a script fetched
at that moment, unpinned, as your user; `brew install uv` is the alternative.
Prefer IT-managed or version-pinned, verified installs of both. Homebrew's
own first install asks for an admin password. Homebrew collects "aggregate,
anonymous usage analytics" unless turned off (`brew analytics off`); that
traffic is Homebrew's, not Hagig's.[^brew-analytics] uv downloads Python
packages and the Python runtime only during `just build`.

To remove Xcode later, delete the app. Leave `~/Library/Developer` alone unless
you know nothing else uses it: it holds shared data for every Xcode project,
such as archives and simulators, not just Hagig's. The system components
installed at first launch remain until IT or an admin removes them.

### 2.10 Residual risks and open items

- No physical-Mac acceptance yet, including microphone, permission and rebuild
  behavior, and Universal Clipboard on a second device.[^readme-status]
- No primary vendor statement was found that PyTorch, MLX, numba or tiktoken
  collect no telemetry. The worker's network block covers incidental use; it
  would not contain deliberately malicious code (§2.4).
- Native code inside the worker (PyTorch, MLX) is not observed by the Python
  audit hook; the Seatbelt block is the control, with the limits in §2.4.
- Model weights cannot be audited for hidden behavior. The most direct impact
  is on transcript content, which you review before pasting.
- anyio and swift-crypto pins are in the range of published advisories
  (anyio's has no fix yet). anyio's reachability was assessed from source;
  swift-crypto is confirmed not linked.
- The bundled Python patch release (3.12.14 with uv 0.12.9) predates two
  CPython security releases.
- Some build inputs are unpinned: the hatchling build backend, the Python patch
  version, and the uv and just versions.
- httpx2 and httpcore2 have no PyPI provenance attestations.
- Whisper's converter runs outside the network sandbox, under a pinned hash.
- External mode (off by default) sends audio to a third party under its terms,
  from an unsandboxed worker; its API key is readable by same-user programs
  until you remove it or uninstall.
  The OpenRouter evidence is one recorded run on Linux plus hosted-macOS
  Keychain and bundle checks, not physical-Mac acceptance.
- The sandbox mechanism is deprecated by Apple; a future macOS could remove it.
  In that case required mode fails closed rather than running unsandboxed.

### 2.11 How to re-check

```sh
# Known vulnerabilities: OSV for every pinned Python package, failing loudly on
# errors, with a positive control. Covers the universal lock, which includes a
# few packages macOS never installs.
cd backend && uv export --frozen --no-dev --extra qwen3-asr --extra mlx-whisper --no-hashes \
  | python3 -I -c '
import json, sys, urllib.request
pins = [l.split(";")[0].strip() for l in sys.stdin if "==" in l]
pins.append("jinja2==3.1.4")  # positive control: must report advisories
for pin in pins:
    name, version = pin.split("==")
    body = json.dumps({"package": {"name": name, "ecosystem": "PyPI"}, "version": version}).encode()
    reply = json.load(urllib.request.urlopen("https://api.osv.dev/v1/query", body, timeout=30))
    ids = [v["id"] for v in reply.get("vulns", [])]
    if ids: print("ADVISORY", pin, ids)
print("queried", len(pins))
'

# Repository advisories, which OSV can miss: for each package's GitHub repository
# (Part 3 names the publisher), list advisories and compare ranges with the pin.
gh api repos/apple/swift-crypto/security-advisories \
  --jq '.[] | [.ghsa_id, .severity, (.vulnerabilities[] | .vulnerable_version_range)] | @tsv'

# Watch the worker's connections while you dictate (macOS). The worker exists
# only after the first dictation. This shows attempts it observes; it cannot
# prove that none happened.
nettop -p "$(pgrep -f hagig.worker)"

# SHA-256 of the executables, for a Santa BINARY rule (changes on every rebuild)
shasum -a 256 ~/Applications/Hagig.app/Contents/MacOS/HagigShell \
  ~/Applications/Hagig.app/Contents/Helpers/hagig \
  ~/Applications/Hagig.app/Contents/Resources/python/bin/python3.12
```

---

## Part 3: Software bill of materials (SBOM)

This is a **lockfile inventory**: the third-party packages that
[`backend/uv.lock`](../backend/uv.lock) and
[`clients/macos/Package.resolved`](../clients/macos/Package.resolved) resolve
for macOS on Apple Silicon at `20bf34d`.[^sbom-method] It is not a complete
binary SBOM. The Python wheels and the interpreter vendor further libraries
that are not listed separately (for example OpenSSL, SQLite and zlib in the
interpreter, LLVM in llvmlite, compiler runtimes in scipy, and Rust crates in
tokenizers, pydantic-core, hf-xet, safetensors, watchfiles and tiktoken) (`bundle.sh` enumerates the Mach-O
files it signs), and for Swift, a resolved package is not necessarily linked
into the app. It leaves out development tools (pytest, ruff, ty) and
packages macOS never installs: `torch+cpu` (Linux), `httpx2-jsfetch` (browser
WebAssembly) and `colorama` (Windows).

It lists the default build. The local-only build (`just build-local`) ships
the same packages. The external-only build (`just build-remote`) ships §3.1,
§3.2 and the Swift app, and none of §3.3 or §3.4.

Column guide:

- **Publisher:** the organization or maintainer behind the package, from its
  PyPI metadata and source repository.
- **Pulled in by:** `Hagig` means a direct dependency of Hagig itself; otherwise
  the package or packages that require it.
- **Attested:** ✅ means the wheel Hagig installs has a PyPI publish
  attestation, which proves it was uploaded through a specific Trusted
  Publisher (the GitHub repository and workflow listed in the footnote). It is
  a publishing attestation, not necessarily a build-provenance one. ❌ means
  PyPI has no attestation for that file; it says nothing about how it was
  uploaded or whether other provenance exists. Swift packages are fetched from
  Git at a pinned commit, so this column does not apply to them.

For a machine-readable SBOM, run `uv export --frozen --no-dev --extra
qwen3-asr --extra mlx-whisper --format cyclonedx1.5` in `backend/`. That
format is still experimental in uv 0.12.9; it covers the Python packages only,
and the universal lock rather than just what macOS installs.

### 3.1 Runtime

| Component | Version | Publisher | What it does | Why included |
| --- | --- | --- | --- | --- |
| CPython (python-build-standalone) | 3.12.x: the patch your uv selects (3.12.14 with uv 0.12.9; the build prints it) | Astral, from Gregory Szorc's project[^pbs] | The Python interpreter | Runs the server, worker and CLI; copied into the bundle so nothing depends on the system Python |

### 3.2 Python: server and CLI (31)

| Package | Version | Publisher | What it does | Pulled in by | Attested |
| --- | --- | --- | --- | --- | --- |
| fastapi | 0.165.0 | FastAPI org (Sebastián Ramírez) | Web API framework (upgraded from 0.162.0 past GHSA-f56c-v883-vx8r[^py-adv]) | Hagig: the server's REST API on the Unix socket | ❌ |
| uvicorn | 0.54.0 | Kludex (Marcelo Trylesinski); originally Encode | ASGI web server | Hagig: serves the API on the Unix socket | ✅ |
| pydantic | 2.14.2 | Pydantic Services | Data validation | Hagig: validates requests, configuration and model manifests; also fastapi | ✅ |
| structlog | 26.1.0 | Hynek Schlawack | Structured logging | Hagig: writes the allowlisted log events | ✅ |
| typer | 0.27.3 | FastAPI org (Sebastián Ramírez) | Command-line framework | Hagig: the `hagig` CLI; also transformers | ❌ |
| httpx | 0.28.1 | Encode (Tom Christie) | HTTP client | Hagig: the CLI's socket client and the model downloader | ❌ |
| numpy | 2.5.4 | NumPy Developers (NumFOCUS) | Numeric arrays | Hagig: audio buffers; also transformers, mlx-whisper, numba, scipy | ✅ |
| starlette | 1.10.0 | Kludex (Marcelo Trylesinski) | ASGI toolkit under FastAPI | fastapi | ✅ |
| pydantic-core | 2.50.2 | Pydantic Services | Rust validation core of pydantic | pydantic | ❌ |
| annotated-types | 0.8.0 | annotated-types org (Adrian Garcia Badaracco) | Constraint metadata for type hints | pydantic | ❌ |
| typing-inspection | 0.4.4 | Pydantic Services (Victorien Plot) | Runtime type-hint inspection | pydantic, fastapi | ✅ |
| annotated-doc | 0.0.5 | FastAPI org (Sebastián Ramírez) | Documentation metadata in type hints | fastapi, typer | ❌ |
| opentelemetry-api | 1.45.2 | OpenTelemetry (CNCF) | Tracing API; a no-op without an SDK, which Hagig does not install[^otel] | fastapi | ❌ |
| typing-extensions | 4.16.0 | Python core developers (`python/typing_extensions`) | Backports of typing features | many (pydantic, fastapi, starlette, anyio, torch, …) | ✅ |
| anyio | 4.16.0 | Alex Grönholm | Async compatibility layer. **In range of GHSA-g36m-r6gw-cj73**[^py-adv] | starlette, fastapi, httpx, httpx2, watchfiles | ✅ |
| h11 | 0.16.0 | python-hyper (Nathaniel J. Smith) | Pure-Python HTTP/1.1 protocol | uvicorn, httpcore, httpcore2 | ❌ |
| httpcore | 1.0.9 | Encode (Tom Christie) | HTTP transport under httpx | httpx | ❌ |
| idna | 3.20 | Kim Davies | Internationalized domain names | anyio, httpx, httpx2, requests | ✅ |
| certifi | 2026.10.23 | certifi project (originally Kenneth Reitz) | Mozilla's CA certificate bundle | httpx, httpcore, requests | ✅ |
| httptools | 0.9.0 | MagicStack (Yury Selivanov) | Fast HTTP parser (C) | uvicorn's `standard` extra; uvicorn's default `http="auto"` selects it | ✅ |
| uvloop | 0.23.0 | MagicStack (Yury Selivanov) | Fast event loop on libuv | uvicorn's `standard` extra. **Installed but not selected:** Hagig starts uvicorn with `asyncio.run` and `Server.serve`, which does not install uvloop's loop[^unused] | ✅ |
| websockets | 17.4 | Aymeric Augustin | WebSocket protocol | uvicorn's `standard` extra. **Unused:** the server sets `ws="none"`[^unused] | ✅ |
| watchfiles | 1.3.0 | Samuel Colvin | File-change watcher (Rust) | uvicorn's `standard` extra, for auto-reload. **Unused:** Hagig does not enable reload[^unused] | ❌ |
| python-dotenv | 1.2.4 | Saurabh Kumar | Loads `.env` files | uvicorn's `standard` extra, for `--env-file`. **Unused:** Hagig passes none[^unused] | ✅ |
| pyyaml | 6.0.3 | The YAML project (originally Kirill Simonov) | YAML parser | uvicorn's `standard` extra (log config, which Hagig sets to `None`), huggingface-hub, transformers | ❌ |
| click | 8.5.0 | Pallets | Command-line toolkit | uvicorn, huggingface-hub | ✅ |
| rich | 15.0.0 | Textualize (Will McGugan) | Terminal formatting | typer | ❌ |
| markdown-it-py | 4.2.0 | Executable Books | Markdown parser | rich | ❌ |
| mdurl | 0.1.2 | Executable Books | URL utilities for Markdown | markdown-it-py | ❌ |
| pygments | 2.21.0 | Pygments team (Georg Brandl) | Syntax highlighting | rich | ❌ |
| shellingham | 1.5.4 | sarugaku (Tzu-ping Chung) | Detects the current shell | typer, for shell completion | ❌ |

### 3.3 Python: Qwen engine on PyTorch (20)

Installed by Hagig's `qwen3-asr` extra. These run in the sandboxed worker,
and `torch` also runs in Whisper's unsandboxed converter at install time.
`huggingface-hub` and its HTTP stack are imported by transformers but never
asked to download; the installer uses plain `httpx`.[^installer]

| Package | Version | Publisher | What it does | Pulled in by | Attested |
| --- | --- | --- | --- | --- | --- |
| torch | 2.15.0 | PyTorch Foundation (Linux Foundation; originally Meta) | Tensor and neural-network runtime | Hagig (`qwen3-asr`); also mlx-whisper | ❌ |
| transformers | 5.22.2 | Hugging Face | Model library; loads and runs Qwen3-ASR | Hagig (`qwen3-asr`) | ✅ |
| tokenizers | 0.23.3 | Hugging Face | Fast text tokenizers (Rust) | transformers | ✅ |
| safetensors | 0.8.0 | Hugging Face | Safe, data-only tensor file format | transformers | ❌ |
| huggingface-hub | 2.4.0 | Hugging Face | Hub download client; kept offline in the worker and unused by the installer | transformers, tokenizers, mlx-whisper | ✅ |
| hf-xet | 1.8.0 | Hugging Face | Large-file transfer for the Hub (Rust) | huggingface-hub; reached only through Hub downloads, which Hagig never makes | ✅ |
| httpx2 | 2.16.0 | Pydantic Services (fork of Encode's httpx)[^httpx2] | HTTP client | huggingface-hub | ❌ |
| httpcore2 | 2.16.0 | Pydantic Services (fork of Encode's httpcore) | HTTP transport under httpx2 | httpx2 | ❌ |
| truststore | 0.10.5 | Seth Michael Larson | TLS verification with the OS trust store | httpx2, httpcore2 | ✅ |
| regex | 2026.9.29 | Matthew Barnett | Extended regular-expression engine | transformers, tiktoken | ❌ |
| tqdm | 4.70.1 | tqdm developers | Progress bars | huggingface-hub, transformers, mlx-whisper | ✅ |
| packaging | 26.3 | Python Packaging Authority | Version parsing | huggingface-hub, transformers | ✅ |
| filelock | 4.3.2 | tox-dev (Bernát Gábor) | Cross-process file locks (upgraded from 4.2.7 past four advisories[^py-adv]) | huggingface-hub, torch | ✅ |
| fsspec | 2026.9.0 | fsspec project (Martin Durant) | Filesystem abstraction | huggingface-hub, torch | ❌ |
| jinja2 | 3.1.6 | Pallets | Template engine | torch (code generation); transformers renders the model's chat template with it | ✅ |
| markupsafe | 3.0.4 | Pallets | Safe string escaping | jinja2 | ✅ |
| sympy | 1.14.0 | SymPy development team | Symbolic mathematics | torch (shape reasoning in its compiler) | ✅ |
| mpmath | 1.3.0 | Fredrik Johansson | Arbitrary-precision arithmetic | sympy | ❌ |
| networkx | 3.7 | NetworkX developers | Graph algorithms | torch (graph tooling) | ✅ |
| setuptools | 84.2.1 | Python Packaging Authority | Packaging tools | torch, which imports it at runtime | ❌ |

### 3.4 Python: Whisper engine on MLX (11)

Installed by Hagig's `mlx-whisper` extra, on Apple Silicon only. These run in
the sandboxed worker. Installing Whisper also runs Apple's pinned `convert.py`
once, outside the sandbox, using MLX and PyTorch.

| Package | Version | Publisher | What it does | Pulled in by | Attested |
| --- | --- | --- | --- | --- | --- |
| mlx | 0.32.4 | Apple (`ml-explore`) | Array framework on the Apple GPU | Hagig (`mlx-whisper`), mlx-whisper | ✅ |
| mlx-metal | 0.32.4 | Apple (`ml-explore`) | MLX's compiled Metal backend | mlx | ✅ |
| mlx-whisper | 0.4.3 | Apple (`ml-explore/mlx-examples`) | Whisper speech recognition on MLX | Hagig (`mlx-whisper`) | ❌ |
| tiktoken | 0.14.0 | OpenAI | BPE tokenizer; mlx-whisper loads its own bundled vocabulary files into it | mlx-whisper | ❌ |
| numba | 0.68.1 | Numba project (Anaconda, NumFOCUS) | JIT compiler for numeric Python | mlx-whisper: imported whenever Whisper loads; its JIT runs only for word timestamps, which Hagig never requests | ✅ |
| llvmlite | 0.50.0 | Numba project | LLVM bindings used by numba | numba | ✅ |
| scipy | 1.18.1 | SciPy developers (NumFOCUS) | Scientific computing | mlx-whisper | ✅ |
| more-itertools | 11.2.1 | more-itertools project (Erik Rose, Bo Bayles) | Iterator utilities | mlx-whisper | ❌ |
| requests | 2.34.2 | Python Software Foundation | HTTP client | tiktoken, whose download path Hagig never calls | ✅ |
| urllib3 | 2.8.0 | urllib3 project (Seth Michael Larson) | HTTP connection pooling | requests | ✅ |
| charset-normalizer | 3.5.2 | jawah (Ahmed R. Tahri) | Text-encoding detection | requests | ✅ |

**Python totals:** 62 packages; 35 attested and 27 not. Notable unattested
packages are torch, fastapi, safetensors, mlx-whisper and httpx2/httpcore2.

### 3.5 Swift: resolved source packages (19)

Pinned to exact Git revisions in `Package.resolved` and fetched from GitHub
during `swift build`. SwiftPM resolves whole packages, but only the targets the
app depends on are compiled into the `HagigShell` binary. **Linked** below is
derived from the target dependencies in each `Package.swift` at its pinned
revision: async-http-client's `AsyncHTTPClient` target and the NIO products
Hagig names. A release build on 2026-12-06 (Xcode 27.2) agrees: the
`HagigShell` binary has symbols from `NIOSSL` but none from swift-crypto,
swift-certificates or swift-asn1.
The app uses these packages only to speak HTTP to the local server over its
Unix socket. The TLS code in swift-nio-ssl is linked because
async-http-client requires it, but Hagig never opens a remote
connection.[^swift-deps]

| Package | Version | Publisher | What it does | Pulled in by | Linked |
| --- | --- | --- | --- | --- | --- |
| async-http-client | 1.28.0 | Swift Server Workgroup (`swift-server`) | HTTP client | Hagig: requests to the local server (owner-approved, AGENTS.md) | Yes |
| swift-nio | 2.105.0 | Apple | Event-driven networking | Hagig (socket and HTTP types), async-http-client | Yes |
| swift-nio-ssl | 2.37.6 | Apple | TLS for NIO, with a vendored copy of BoringSSL | async-http-client | Yes (`NIOSSL`) |
| swift-nio-http2 | 1.46.0 | Apple | HTTP/2 protocol | async-http-client | Yes |
| swift-nio-extras | 1.35.2 | Apple | Extra NIO handlers | async-http-client | Partly (`NIOHTTPCompression`, `NIOSOCKS`) |
| swift-nio-transport-services | 1.28.0 | Apple | NIO on Apple's Network.framework | async-http-client | Yes |
| swift-log | 1.15.1 | Apple | Logging API | async-http-client, swift-nio-extras, swift-service-lifecycle | Yes |
| swift-atomics | 1.3.1 | Apple | Atomic operations | async-http-client, swift-nio and its transports | Yes |
| swift-algorithms | 1.2.1 | Apple | Sequence and collection algorithms | async-http-client, swift-nio-extras | Yes |
| swift-numerics | 1.1.1 | Apple | Numeric protocols | swift-algorithms | Yes |
| swift-collections | 1.6.0 | Apple | Data structures (deque, ordered set, …) | swift-nio, swift-async-algorithms | Yes |
| swift-system | 1.8.1 | Apple | Idiomatic system-call wrappers | swift-nio | Yes |
| swift-certificates | 1.21.1 | Apple | X.509 certificate handling | swift-nio-ssl (test target only), swift-nio-extras | No |
| swift-crypto | 4.5.2 | Apple | Cryptography (CryptoKit API; BoringSSL off Apple platforms). **In range of three advisories**[^swift-crypto] | swift-certificates, swift-nio-extras | No |
| swift-asn1 | 1.7.4 | Apple | ASN.1 encoding | swift-certificates, swift-crypto, swift-nio-extras | No |
| swift-http-types | 1.8.0 | Apple | Shared HTTP request and response types | swift-nio-extras | No |
| swift-http-structured-headers | 1.7.0 | Apple | HTTP structured-header parsing | swift-nio-extras | No |
| swift-service-lifecycle | 2.12.1 | Swift Server Workgroup (`swift-server`) | Service start and stop | swift-nio-extras | No |
| swift-async-algorithms | 1.1.5 | Apple | Algorithms for async sequences | swift-service-lifecycle, swift-nio-extras | No |

The app also links Apple system frameworks (AppKit, SwiftUI, AVFoundation,
Carbon and ServiceManagement), which ship with macOS and are not third-party
dependencies.

### 3.6 Model and converter assets

These are downloaded only when you choose a model. They are listed in §2.5.

| Asset | Publisher | Format | Pinned by |
| --- | --- | --- | --- |
| Qwen3-ASR 0.6B or 1.7B | Qwen (Alibaba Cloud) | safetensors, JSON and Jinja | Hugging Face commit and per-file SHA-256 |
| Whisper large-v3 turbo | OpenAI | safetensors and JSON | Hugging Face commit and per-file SHA-256 |
| `whisper/convert.py` | Apple (`ml-explore/mlx-examples`) | Python script, run once at install | GitHub commit and SHA-256 |

---

## Sources

[^sbom-method]: Package list: `uv export --frozen --no-dev --extra qwen3-asr
    --extra mlx-whisper --no-hashes`, without the Linux, Windows and Emscripten
    packages. Publisher and license come from the PyPI JSON API
    (`https://pypi.org/pypi/<name>/<version>/json`) and the linked source
    repositories. Attestation comes from the PyPI integrity API
    (`https://pypi.org/integrity/<name>/<version>/<wheel>/provenance`), queried
    2026-11-24 for the CPython 3.12 macOS arm64 wheel, else the `abi3` or
    pure-Python wheel; a 404 (no attestation on PyPI) is recorded as ❌.
    Attested publishers include
    `huggingface/transformers` `release.yml`, `ml-explore/mlx` `release.yml`
    and `numpy/numpy-release` `wheels.yml`. "Pulled in by" comes from the
    dependency edges in `uv.lock`.

[^unused]: `backend/src/hagig/server.py` configures uvicorn with `ws="none"`,
    `lifespan="off"`, `log_config=None` and no reload or env file, so uvicorn's
    WebSocket, auto-reload and `.env` support are installed but not used. It
    runs `asyncio.run(...)` and awaits `server.serve(...)`; in uvicorn 0.54.0,
    `Server.run` is what applies the configured loop factory
    (`asyncio_run(self.serve(...), loop_factory=self.config.get_loop_factory())`),
    so uvloop is not selected. `serve` calls `config.load()`, which picks the
    HTTP protocol, so httptools is used.

[^swift-deps]: Dependency edges come from each package's `Package.swift` at its
    pinned revision on `raw.githubusercontent.com`. The direct dependencies are
    in `clients/macos/Package.swift`: async-http-client (exact 1.28.0) and
    swift-nio. async-http-client 1.28.0's `AsyncHTTPClient` target depends on
    NIO, NIOTLS, NIOCore, NIOPosix, NIOHTTP1, NIOConcurrencyHelpers, NIOHTTP2,
    NIOSSL, NIOHTTPCompression, NIOSOCKS, NIOTransportServices, Logging,
    Atomics and Algorithms. In swift-nio-extras 1.35.2, `NIOHTTPCompression`
    and `NIOSOCKS` depend only on NIO products and zlib. In swift-nio-ssl
    2.37.6, `X509` (swift-certificates) appears only under the `NIOSSLTests`
    test target.

[^swift-crypto]: GitHub repository advisories for apple/swift-crypto, read
    2026-11-24 through the GitHub API: GHSA-rch3-xxjq-365j, critical, "X25519
    key agreement accepts low-order public keys and returns an all-zero shared
    secret", affected `<=5.1.1`, patched 5.1.2, and noted as not affecting Apple
    platforms; GHSA-jwv7-rv4f-rff2, high, "VOPRF blind and evaluate APIs do not
    enforce the RFC 9497 input length limit", affected `>= 3.10.0, <= 5.0.2`,
    patched 5.0.3; GHSA-c24m-vphm-p22w, medium, "KDF.Scrypt.deriveKey does not
    enforce the provided maxMemory parameter" ("Only applications that pass
    `maxMemory` are affected"), affected `>= 4.0.0, <= 5.1.1`, patched 5.1.2.
    Hagig's Swift sources contain no `import Crypto`, VOPRF, scrypt or X25519
    use. `clients/macos/Package.swift` keeps older pins so Xcode 16.4 can still
    resolve them, so upgrading needs a check against both Xcode versions.

[^py-adv]: GitHub repository advisories, read 2026-11-24 with
    `gh api repos/<owner>/<repo>/security-advisories` for every package's
    repository and compared with each pin: fastapi/fastapi
    GHSA-f56c-v883-vx8r (high, ">= 0.157.0, < 0.163.2", patched 0.163.2,
    "Denial of Service via quadratic processing of request parameters");
    agronholm/anyio GHSA-g36m-r6gw-cj73 (high, ">= 4.5.0, <= 4.16.0", no
    patched version, "AnyIO runs a single `PathLike` command through the shell,
    so an untrusted path component is command injection"); tox-dev/filelock
    GHSA-386w-3w6q-9c53 (low, ">= 3.13.2, <= 4.2.11", patched 4.2.12),
    GHSA-jcf5-mpj4-xfg8 (medium, "ReadWriteLock can remove unrelated empty
    directories"), GHSA-69rv-9gxw-r2jh and GHSA-gvhc-qmqx-22pq (low,
    SoftFileLock recovery), each ">= 4.2.1, <= 4.2.12", patched 4.3.0. Other
    range matches (certifi, fsspec, torch, tqdm) were loosely written ranges
    whose patched version is at or below the pin. OSV's API returned 404 for
    the advisory IDs spot-checked, which is why an OSV-only check misses them.
    On 2026-12-06 the upgraded fastapi 0.165.0 and filelock 4.3.2 were outside
    every range in their repositories' advisories, and OSV listed nothing for
    them.

[^warm]: `backend/PROTOCOL.md`: "A successful worker stays warm with its loaded
    model. There is no idle" eviction.

[^proxy]: `backend/src/hagig/cli.py`: `httpx.Client(trust_env=False,
    follow_redirects=False, ...)` for `model install`.

[^applog]: `clients/macos/Sources/HagigPresentation/AppLog.swift` (each line has
    `timestamp`, `level` and `event`, and optionally `code`, `stage`, `source`,
    `mode`, `model`, `duration_ms`, `count` and `bytes`) and
    `DictationController.swift`, which logs a recording's duration and byte
    count. `backend/src/hagig/cli.py` (`transcribe`) writes the transcript to
    stdout.

[^uninstall]: `justfile` (`uninstall`): `tccutil reset Microphone` with the
    warning "Could not reset microphone access; remove Hagig under Privacy &
    Security > Microphone", and "The clone and uv's download cache are left
    alone." It runs the helper's `uninstall --yes`, and
    `backend/src/hagig/cli.py` (`uninstall`) deletes the Keychain items for
    `openai`, `openrouter` and `custom` after the directories.
    `clients/macos/AGENTS.md`: "macOS keeps the record as disabled",
    and the microphone reset "could not be observed" on the hosted VM. A
    hosted-Mac run of the external-only build on 2026-12-17 found
    `DARWIN_USER_CACHE_DIR`'s `com.mattjmcnaughton.hagig/com.apple.metalfe`,
    `~/.cache/uv` and `~/.local/share/uv/python/cpython-3.12.14-…` left after
    `just uninstall`.

[^same-user]: `clients/macos/Sources/HagigPresentation/SocketRequest.swift`
    checks that the runtime directory is `0700` and the socket `0600` and owned
    by the user, not which process serves it. `backend/src/hagig/routers/v1.py`
    exposes a stop endpoint. `clients/macos/AGENTS.md`: ad-hoc signing
    "without the hardened runtime … gives no resistance to same-user dyld
    injection."

[^model-perms]: `backend/src/hagig/models.py` (`private_dir`: "A real directory
    owned by `uid`, not writable by group or others", which is weaker than
    `0700`) and the comment "Converted files are hashed at install; the record
    is their pin." `backend/src/hagig/installer.py` creates the converter's
    output directory `0700` but does not change the modes of the files
    `convert.py` writes.

[^settings]: `backend/src/hagig/cli.py` (`settings set`: "written atomically
    (0600)", `os.open(..., 0o600)`); the app runs `settings set` through the
    helper (`Preferences.swift`).

[^unpinned]: `backend/pyproject.toml`: `requires = ["hatchling"]` and
    `requires-python = "==3.12.*"`. `clients/macos/bundle.sh` builds the local
    project with `uv sync` (`--refresh-package hagig`) and copies whichever
    uv-managed interpreter that environment uses.

[^brew-analytics]: Homebrew, "Anonymous Analytics"
    (<https://docs.brew.sh/Analytics>): "Homebrew collects aggregate, anonymous
    usage analytics".

[^xcode-fl]: Jamf, "Deploying Xcode on managed devices"
    (<https://www.jamf.com/blog/managed-xcode-deployment>): "Xcode 15 [expands]
    to ~11.7 GB"; "When you launch a new version of Xcode for the first time on
    a new system, it will prompt for the installation of additional components
    that require administrator privileges", listing "Accept Xcode and Apple SDKs
    agreement", "Install additional components" and "Enable developer tools
    security for non-admin users"; Mac App Store installs "always receive the
    latest, non-beta version"; older versions need "an Apple Developer account
    … the free tier is sufficient"; "the signature and integrity of the archive
    is verified before expanding." Workbrew
    (<https://workbrew.com/blog/homebrew-xcode-license-management>): "the
    license must be re-accepted every time there's a new Xcode major version."
    `DevToolsSecurity(8)`, quoted by Delinea
    (<https://docs.delinea.com/online-help/privilege-manager/computer-groups/policies/platform-specific/macos/examples/elevate-xcode.htm>):
    the first use of a debugger on a process prompts "for an administrator
    password for authorization."

[^xcode-components]: Apple, "Downloading and installing additional Xcode
    components"
    (<https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components>):
    "install only the components you use and remove the ones you don't", such
    as simulator runtimes.

[^xcode-req]: Apple, "SDK and system requirements"
    (<https://developer.apple.com/support/xcode/>), read 2026-11-24: Xcode
    27.2 supports "macOS Tahoe 26.6 or later"; Xcode 16.4 supports "macOS
    Sequoia 15.3 - macOS Tahoe 26.1.x".

[^devtools-pane]: Apple Support, "Change Privacy & Security settings on Mac"
    (<https://support.apple.com/guide/mac-help/change-privacy-security-settings-on-mac-mchl211c911f/mac>):
    Developer Tools: "Allow apps to run software that doesn't meet the system's
    security policy."

[^code-nonet]: Repository search at `20bf34d`: the only outbound HTTP client
    use is in `backend/src/hagig/installer.py`; the Swift app uses
    AsyncHTTPClient only over the Unix socket. Worker offline variables:
    `backend/src/hagig/framing.py` (`OFFLINE_ENV` = `HF_HUB_OFFLINE`,
    `TRANSFORMERS_OFFLINE`, `HF_HUB_DISABLE_TELEMETRY`, `DO_NOT_TRACK`).

[^installer]: `backend/src/hagig/installer.py`: "No Hugging Face Hub client,
    cache or token is used. Redirects are followed only to the allowed origins
    … at most five times." Allowed hosts are `huggingface.co`,
    `raw.githubusercontent.com`, `*.hf.co` and `*.huggingface.co`, over HTTPS
    on the default port. The Whisper converter runs as `python -I convert.py`
    with `worker_env` (allowlisted environment plus offline variables), stdio
    discarded, with a 30-minute timeout, and not under `sandbox-exec`.

[^remote-engine]: `backend/src/hagig/engines/openai_compatible.py`: the
    multipart fields, `trust_env=False`, no redirects, a 100 s timeout, and
    "Every failure is an EngineError with a stable code … Nothing is retried
    and nothing falls back to a local model."

[^openrouter-stt]: OpenRouter, "Speech-to-Text"
    (<https://openrouter.ai/docs/guides/overview/multimodal/stt>): "The
    endpoint also accepts OpenAI-style `multipart/form-data` requests, so
    clients built for OpenAI's `/v1/audio/transcriptions` … work by pointing
    their base URL at `openrouter.ai/api/v1`"; API reference
    (<https://openrouter.ai/docs/api/api-reference/stt/create-transcription>):
    the multipart `file` is "Max 25 MB". Read 2026-12-07.

[^live-run]: `backend/tests/live/test_openrouter.py`, run once on 2026-12-07
    (Linux orb, temporary $1-limit key, since revoked): the real CLI, server
    and remote worker transcribed the fixture speech through OpenRouter; only
    the `python -I -m hagig.worker` process held a TCP socket, and the key was
    in no process's arguments or environment, log or settings file. Skipped
    without `HAGIG_LIVE_OPENROUTER_KEY`, so never run in CI.

[^credentials]: `backend/src/hagig/credentials.py`: "the key travels on its
    stdin or stdout, never in an argument list, an environment variable, the
    settings file or a log. Items created this way trust `security` itself,
    so reading one back needs no prompt".

[^protocol]: `backend/PROTOCOL.md`, error codes `credential_unavailable`,
    `engine_not_installed` and `external_*`.

[^bundle]: `clients/macos/bundle.sh`: `uv sync --frozen --no-dev --no-editable
    … --extra qwen3-asr --extra mlx-whisper` for `full` (the default; `remote`
    takes neither extra and asserts no torch, transformers or MLX is present,
    and writes `hagig/build.json` naming the engines); the
    `.pth`/`sitecustomize`/`usercustomize` refusal; the byte comparison of
    backend files; `codesign --force --sign - --timestamp=none` (no
    `--options runtime`).

[^exclude-newer]: `backend/pyproject.toml`, `[tool.uv] exclude-newer = "1 week"`
    and `exclude-newer-package = { transformers = "2026-11-07T00:00:00Z" }`.

[^readme-logs]: [README, Logs](../README.md#logs) and
    [constitution §2](CONSTITUTION.md#2-no-application-maintained-content-history).

[^readme-uninstall]: [README, Updating and uninstalling](../README.md#updating-and-uninstalling).

[^readme-status]: [README, Project status](../README.md#project-status):
    "Not yet established: physical-Mac microphone, permission and rebuild
    behavior; second-device clipboard locality; model quality; privacy and
    inference adoption".

[^readme-privacy]: [README, Privacy](../README.md#privacy): "no dependency has
    passed its privacy adoption gate, and finite tests cannot prove absolute
    privacy."

[^const5]: [Constitution §5](CONSTITUTION.md#5-inference-failures-stay-isolated):
    "In required mode, establish isolation before loading native inference code
    or model assets. If isolation cannot be established, refuse worker startup.
    Never automatically fall back from required to disabled mode".

[^const6]: [Constitution §6](CONSTITUTION.md#6-privacy-claims-require-evidence).

[^audit49]: [backend/AGENTS.md, "Engine auto-download audit (#49)"](../backend/AGENTS.md#engine-auto-download-audit-49):
    records source inspection of transformers 5.22.2, huggingface-hub 2.4.0,
    mlx-whisper 0.4.3 and tiktoken 0.14.0; runtime observation through
    mDNSResponder lookups and a Python audit hook ("no socket event and no
    process creation"); and blocked-network operation of both engines. Its
    stated limit: "The audit hook does not see native code (PyTorch, MLX,
    tokenizers, hf-xet) that never calls into Python; a direct-IP connection
    from native code would show in neither observer." Hosted macOS runs, not
    re-run for this audit.

[^launcher]: `backend/src/hagig/launcher.py`: `WORKER_COMMAND = (sys.executable,
    "-I", "-m", "hagig.worker")`; required mode returns
    `[sandbox-exec, "-f", profile, *command]` on macOS or `None`, meaning
    refuse, elsewhere; `worker_env` passes only `HOME` and `TMPDIR`, sets
    `PATH=/usr/bin:/bin`, and adds the offline variables.
    `backend/src/hagig/services/supervisor.py` discards the worker's stderr.

[^seatbelt-profile]: `backend/src/launcher/seatbelt-v1.sb`, whose header
    comment reads "sandbox-exec is deprecated. Not a filesystem,
    process-creation or general application sandbox."

[^seatbelt-status]: `sandbox-exec(1)` man page
    (<https://keith.github.io/xcode-man-pages/sandbox-exec.1.html>): "The
    sandbox-exec command is DEPRECATED." OpenAI, "Inside the Codex sandbox"
    (<https://openai.com/index/inside-the-codex-sandbox>): "third-party
    software, including Google Chrome and Chromium, continues to rely on
    Seatbelt. As such, we plan to continue to use Seatbelt for the foreseeable
    future."

[^seatbelt-26]: Third-party reports, not Apple statements:
    <https://github.com/astrid-runtime/astrid/issues/855> ("sandbox-exec still
    enforces on current macOS", tested on Darwin 25.2) and
    <https://github.com/apple/containerization/issues/737> (deprecation
    warning on macOS 15, still enforced).

[^pillar]: Pillar Security, "Escaping Antigravity's allow-default Seatbelt"
    (<https://www.pillar.security/blog/escaping-antigravitys-allow-default-seatbelt>):
    "A sandbox-exec profile cannot grant the process privileges it does not
    already have … It can't override … System Integrity Protection and TCC."

[^cve-sbx]: CVE-2025-24119 (<https://www.cve.org/CVERecord?id=CVE-2025-24119>):
    "An app may be able to execute arbitrary code out of its sandbox or with
    certain elevated privileges", fixed in macOS Sequoia 15.3. The README
    states macOS 15.3 or later, and the app's `LSMinimumSystemVersion` is
    15.3, which tells macOS not to open it on an earlier release (Apple's
    documented behavior; not tested on an earlier release).

[^manifest]: `backend/src/hagig/manifest.py` (`PICKLE_SUFFIXES = (".bin",
    ".pt", ".pth", ".pkl", ".pickle", ".ckpt")`, with the `manifest_pickle` and
    `manifest_no_safetensors` errors) and the manifests in
    `backend/src/hagig/manifests/`, which give the repository, the commit
    revision, and the size and SHA-256 of every file.

[^engines]: `backend/src/hagig/engines/qwen3_asr.py` (`local_files_only=True`,
    `trust_remote_code=False`, `use_safetensors=True`).

[^mlx-dl]: `backend/src/hagig/engines/mlx_whisper.py`:
    `load_models.snapshot_download = _refuse_download`; "The tokenizer reads
    mlx-whisper's bundled assets/*.tiktoken … tiktoken's downloading
    get_encoding and its cache are never called." mlx-whisper's README:
    "the model will be automatically downloaded" for a Hugging Face repository
    name (<https://github.com/ml-explore/mlx-examples/blob/main/whisper/README.md>).

[^pickle]: Hugging Face, "Pickle scanning" (<https://huggingface.co/docs/hub/security-pickle>):
    "There are dangerous arbitrary code execution attacks that can be
    perpetrated when you load a pickle file." PyTorch serialization notes
    (<https://docs.pytorch.org/docs/2.15/notes/serialization.html>): "Starting
    in version 2.6, torch.load will use weights_only=True" and "weights_only=True
    narrows the surface of remote code execution attacks". Safetensors
    (<https://huggingface.co/docs/safetensors/index>): "storing tensors safely
    (as opposed to pickle)".

[^hf-repos]: Hugging Face model API (`https://huggingface.co/api/models/<repo>`),
    queried 2026-11-24: `openai/whisper-large-v3-turbo` (license mit, only
    `model.safetensors`, sha `41f01f3f…`); `Qwen/Qwen3-ASR-0.6B-hf` and
    `Qwen/Qwen3-ASR-1.7B-hf` (license apache-2.0, `model.safetensors`, sha
    `7f1569a4…` and `bcd2b5b7…`). Qwen org page (<https://huggingface.co/Qwen>):
    "built by Alibaba Cloud."

[^hf-env]: huggingface_hub environment variables
    (<https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables>):
    `HF_HUB_OFFLINE`: "no HTTP calls will be made to the Hugging Face Hub";
    `HF_HUB_DISABLE_TELEMETRY`: "By default, some data is collected by HF
    libraries … to monitor usage"; `DO_NOT_TRACK`: "Equivalent to
    HF_HUB_DISABLE_TELEMETRY". In huggingface_hub 2.4.0 `constants.py`,
    `TRANSFORMERS_OFFLINE` is accepted as an alias of `HF_HUB_OFFLINE`.

[^hf-ua]: transformers 5.22.2 `utils/hub.py` builds a user agent with
    `session_id/{SESSION_ID}` for Hub requests. Hagig's installer does not use
    the Hub client, so this is not sent.

[^uv-linehaul]: uv source `crates/uv-client/src/linehaul.rs`: "This metadata is
    added to the user agent to enrich PyPI statistics." `UV_OFFLINE` disables
    network access (<https://docs.astral.sh/uv/reference/environment>).

[^pbs]: <https://github.com/astral-sh/python-build-standalone> ("maintained by
    Astral, the team behind uv"); its releases are immutable, with per-asset
    SHA-256 digests and SLSA provenance attestations. uv 0.12.9 downloads
    them from Astral's mirror rather than GitHub: `uv python list
    --show-urls` gives `https://releases.astral.sh/github/python-build-standalone/releases/download/…`,
    and a 2026-12-17 `just build-remote` log fetched
    `cpython-3.12.14+20260901-aarch64-apple-darwin-install_only_stripped.tar.gz`
    from there. `UV_PYTHON_INSTALL_MIRROR` or `uv python install --mirror`
    changes the source.

[^otel]: opentelemetry-api `trace/__init__.py`: "a concrete no-op
    NonRecordingSpan that allows applications to use the API package alone
    without a supporting implementation".

[^httpx2]: <https://github.com/pydantic/httpx2> README: "Pydantic is picking up
    stewardship under the HTTPX2 name". huggingface_hub v2.0.0 release notes
    (<https://github.com/huggingface/huggingface_hub/releases/tag/v2.0.0>):
    "huggingface_hub v2.0 replaces its HTTP dependency with httpx2". The PyPI
    integrity API returned no attestations for httpx2 2.16.0 or httpcore2
    2.16.0, but did for huggingface-hub 2.4.0 and hf-xet 1.8.0.

[^osv]: OSV API (<https://api.osv.dev/v1/query>), queried 2026-11-24 for every
    pinned PyPI version listed in §2.6: no results. The query was checked
    against a known-vulnerable control (jinja2 3.1.4 returned six advisories).
    Swift, from the GitHub repository advisories of all 19 pins: swift-crypto
    4.5.2 is in range of three (see the swift-crypto note). Of the others,
    swift-nio's newest advisory,
    GHSA-qcc5-f287-vgmq, affects ≤ 2.100.0; swift-nio-ssl GHSA-xfxg-9975-pc2j
    affects ≤ 2.37.1; async-http-client GHSA-v3r5-pjpm-mwgq was fixed in
    1.13.2. Fixed-before-pin examples: GHSA-29pf-2h5f-8g72 / CVE-2026-4372
    (transformers, fixed 5.3.0); GHSA-53q9-r3pm-6pq6 / CVE-2025-32434 (torch,
    fixed 2.6.0); GHSA-63cw-57p8-fm3p / CVE-2026-24747 (torch, fixed 2.10.0);
    GHSA-w6vg-jg77-2qg6 / CVE-2025-62608 (mlx, fixed 0.29.4).

[^adhoc]: Apple, macOS Big Sur 11.0.1 universal-apps release notes
    (<https://developer.apple.com/documentation/macos-release-notes/macos-big-sur-11_0_1-universal-apps-release-notes>):
    "a simple ad-hoc signature is sufficient … binaries signed this way cannot
    pass through Gatekeeper." Apple DTS
    (<https://developer.apple.com/forums/thread/706442>): command-line tools
    like curl "don't quarantine the files they download"; a locally built app
    is likewise not quarantined.

[^tcc]: Apple TN3127 (<https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements>):
    ad hoc signed code's designated requirement is "tied to that specific
    version of the code … If you tweak the code and run it again, macOS repeats
    that prompt."

[^santa]: Santa binary authorization (<https://northpole.dev/features/binary-authorization/>):
    "SIGNINGID rules only apply to applications signed with a production
    certificate … use a CDHASH or BINARY rule", "Santa only considers CDHash
    rules for processes that run under Apple's Hardened Runtime", and "Binary
    rules use the SHA-256 hash of the entire binary file". Lockdown mode: "All
    unknown executions are blocked."

[^hotkey]: `clients/macos/Sources/HagigShell/GlobalShortcuts.swift`
    (`RegisterEventHotKey`). No Apple primary source states the permission
    behavior; developer sources say it is "the only public macOS API for global
    hotkeys that does not require Accessibility permission"
    (<https://docs.rs/carbonhotkey/latest/carbonhotkey>) and that Electron's
    `globalShortcut` uses it (<https://github.com/blackboardsh/electrobun/issues/334>).

[^pasteboard]: `clients/macos/Sources/HagigPresentation/ReviewEditor.swift`
    (`pasteboard.prepareForNewContents(with: .currentHostOnly)`, with the text
    view's own copy and services overrides). Apple
    (<https://developer.apple.com/documentation/appkit/nspasteboard/contentsoptions/currenthostonly>):
    "The pasteboard contents are available only on the current device, and not
    on any other devices."

[^socket]: `backend/src/hagig/server.py` (bind under umask `0o177`, then check
    for mode `0600` and the owner's uid) and `backend/src/hagig/paths.py`
    (runtime directory `0700`, checked with `lstat`; symlinks and wrong
    ownership fail closed). `paths.runtime_dir` uses `$XDG_RUNTIME_DIR/hagig`
    when that variable is absolute and names a `0700` directory you own,
    otherwise `confstr(_CS_DARWIN_USER_TEMP_DIR)` plus `hagig` on macOS; a
    hosted-Mac run on 2026-12-17 found `server.sock` and `server.lock` in
    `/var/folders/…/T/hagig/`.

[^infoplist]: `clients/macos/Info.plist`, `NSMicrophoneUsageDescription`: "Hagig
    uses the microphone only when you choose Record. Recordings stay in memory
    and are not saved by Hagig. They are transcribed on this Mac unless you
    chose an external API in Settings."

[^sovereignty]: Australian Signals Directorate, "Open-weight AI models:
    opportunities and cyber security risks"
    (<https://www.cyber.gov.au/publication/open-weight-ai-models-opportunities-and-cyber-security-risks>).
    Stanford HAI / DigiChina, "Beyond DeepSeek"
    (<https://hai.stanford.edu/assets/files/hai-digichina-issue-brief-beyond-deepseek-chinas-diverse-open-weight-ai-ecosystem-policy-implications.pdf>).
    US House Select Committee on the CCP joint report, 2026-11-16
    (<https://chinaselectcommittee.house.gov/sites/evo-subsites/selectcommitteeontheccp.house.gov/files/evo-media-document/2026.11.16-joint-report-prc-ai-models-signed-final-1.pdf>):
    "Self-hosting can reduce direct data exposure … but neither resolves risks
    arising from model behavior … developer provenance".
