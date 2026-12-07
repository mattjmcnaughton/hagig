"""API keys for external transcription, kept in the macOS login Keychain.

One generic-password item per provider: service `KEYCHAIN_SERVICE`, account
the provider name, so a key is only ever sent to the provider it was saved
for. Every operation runs Apple's `/usr/bin/security`; the key travels on
its stdin or stdout, never in an argument list, an environment variable, the
settings file or a log. Items created this way trust `security` itself, so
reading one back needs no prompt (and any program running as this user could
do the same; see docs/SECURITY-PRIVACY-AUDIT.md). There is no store on other
platforms: keys are reported absent and saving fails `credential_unavailable`.

Errors are stable codes only, raised outside their `except` blocks.
"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

KEYCHAIN_SERVICE = "com.mattjmcnaughton.hagig.api-key"
SECURITY = Path("/usr/bin/security")
PROVIDERS = ("openai", "openrouter", "custom")
# Printable ASCII without spaces or quotes: every real key format fits, and
# such a key needs no quoting in `security -i`'s command line.
API_KEY = re.compile(r"[A-Za-z0-9._~+/=:-]{8,512}")
# `security` exits 44 when the item does not exist.
_NOT_FOUND = 44
_SECONDS = 10


class CredentialError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Keychain:
    security: Path = SECURITY
    platform: str = sys.platform

    @property
    def available(self) -> bool:
        return self.platform == "darwin" and self.security.is_file()

    def read(self, provider: str) -> str | None:
        """The saved key, or None when there is none or no Keychain."""
        if not self.available:
            return None
        result = self._run("find-generic-password", "-w", *self._item(provider))
        if result is None or result.returncode != 0:
            return None
        key = result.stdout.decode("ascii", "replace").rstrip("\n")
        return key if API_KEY.fullmatch(key) else None

    def present(self, provider: str) -> bool:
        """Whether a key is saved, without reading it."""
        if not self.available:
            return False
        result = self._run("find-generic-password", *self._item(provider))
        return result is not None and result.returncode == 0

    def write(self, provider: str, key: str) -> None:
        """Save or replace the key. Raises CredentialError."""
        if not API_KEY.fullmatch(key):
            raise CredentialError("api_key_invalid")
        if not self.available:
            raise CredentialError("credential_unavailable")
        _s, service, _a, account = self._item(provider)
        # `-i` reads commands from stdin, so the key is never an argument.
        command = f"add-generic-password -U -s {service} -a {account} -w {key}\n"
        result = self._run("-i", stdin=command.encode())
        if result is None or result.returncode != 0 or self.read(provider) != key:
            raise CredentialError("credential_write_failed")

    def remove(self, provider: str) -> None:
        """Delete the key; deleting an absent one is not an error."""
        if not self.available:
            raise CredentialError("credential_unavailable")
        result = self._run("delete-generic-password", *self._item(provider))
        if result is None or result.returncode not in (0, _NOT_FOUND):
            raise CredentialError("credential_write_failed")

    @staticmethod
    def _item(provider: str) -> tuple[str, str, str, str]:
        if provider not in PROVIDERS:
            raise CredentialError("provider_invalid")
        return ("-s", KEYCHAIN_SERVICE, "-a", provider)

    def _run(
        self, *arguments: str, stdin: bytes | None = None
    ) -> "subprocess.CompletedProcess[bytes] | None":
        try:
            return subprocess.run(
                [str(self.security), *arguments],
                input=stdin if stdin is not None else b"",
                capture_output=True,
                timeout=_SECONDS,
                # HOME locates the user's login keychain; nothing else passes.
                env={"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "")},
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
