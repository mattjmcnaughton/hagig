# macOS Actions

Follow `clients/macos/AGENTS.md` for commands, evidence gates and limitations.
Keep build/test and the minimal two-Ready-PNG render proof path-filtered in normal
PR CI; no merge or manual dispatch is needed for that first native evidence.
After that proof succeeds, PR CI also renders the bounded representative states
for pre-merge visual inspection. The manual workflow remains an optional rerun.
All screenshots must be synthetic, bounded and short-retained.
No secrets, write token permissions, arbitrary shell
inputs, `pull_request_target`, automatic deployment, or user transcript fixtures.
Owner permission is required before pushes and manual remote dispatches. New
manual workflows must exist on the default branch before GitHub can dispatch them.

`release.yml` runs only on a pushed `vX.Y.Z` tag. It builds, packages and
smokes the release DMGs and their checksums, then uploads them as a workflow
artifact with read-only permissions. It writes no cask. Creating the GitHub
release, and writing a cask into `mattjmcnaughton/homebrew-tap` from that
published release with `clients/macos/write-cask.sh`, stay manual owner steps
(README, "Publishing a release").

`python-backend.yml` runs the backend's locked ruff, ty and pytest checks on
ubuntu-24.04 and macos-15; follow `backend/AGENTS.md` for its commands and
evidence rules. Hosted macOS results there are portable checks, not Seatbelt,
inference or bundle evidence.
