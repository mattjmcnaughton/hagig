"""The Keychain wrapper against a stand-in for /usr/bin/security.

The stand-in keeps items in a JSON file and records every argument list it
was given, so the tests can check the key never appears in one. Real
Keychain behaviour is macOS evidence, not this.
"""

import json
import stat
import sys
from pathlib import Path

import pytest

from hagig.credentials import KEYCHAIN_SERVICE, CredentialError, Keychain

KEY = "sk-or-v1-SENTINEL0123456789abcdef"

STAND_IN = """\
import json, shlex, sys
from pathlib import Path
state = Path(sys.argv[0]).with_suffix(".json")
items = json.loads(state.read_text()) if state.exists() else {}
with open(state.with_suffix(".argv"), "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if args == ["-i"]:
    args = shlex.split(sys.stdin.read())
def opt(name):
    return args[args.index(name) + 1]
command = args[0]
item = opt("-s") + "/" + opt("-a")
if command == "add-generic-password":
    items[item] = opt("-w")
elif command == "find-generic-password":
    if item not in items:
        sys.exit(44)
    if "-w" in args:
        print(items[item])
elif command == "delete-generic-password":
    if items.pop(item, None) is None:
        sys.exit(44)
state.write_text(json.dumps(items))
"""


@pytest.fixture
def keychain(tmp_path):
    script = tmp_path / "security"
    script.write_text(f"#!{sys.executable}\n{STAND_IN}")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return Keychain(security=script, platform="darwin")


def argument_lists(keychain: Keychain) -> str:
    path = Path(keychain.security).with_suffix(".argv")
    return path.read_text() if path.exists() else ""


def test_round_trip_per_provider_with_the_key_never_in_an_argument(keychain):
    assert keychain.read("openrouter") is None
    assert not keychain.present("openrouter")
    keychain.write("openrouter", KEY)
    assert keychain.read("openrouter") == KEY
    assert keychain.present("openrouter")
    # One item per provider: an OpenRouter key is never an OpenAI key.
    assert keychain.read("openai") is None
    stored = json.loads(Path(keychain.security).with_suffix(".json").read_text())
    assert stored == {f"{KEYCHAIN_SERVICE}/openrouter": KEY}
    keychain.write("openrouter", KEY + "x")
    assert keychain.read("openrouter") == KEY + "x"
    keychain.remove("openrouter")
    keychain.remove("openrouter")  # absent is not an error
    assert keychain.read("openrouter") is None
    assert KEY not in argument_lists(keychain)


@pytest.mark.parametrize(
    "bad", ["short", "has space key 123", 'quote"0123456789', "x" * 513, "ключ12345678"]
)
def test_malformed_keys_are_refused_before_anything_runs(keychain, bad):
    with pytest.raises(CredentialError) as failure:
        keychain.write("openai", bad)
    assert failure.value.code == "api_key_invalid"
    assert argument_lists(keychain) == ""


def test_unknown_provider_is_refused(keychain):
    with pytest.raises(CredentialError) as failure:
        keychain.read("evil -a x")
    assert failure.value.code == "provider_invalid"


def test_no_keychain_off_macos(tmp_path):
    keychain = Keychain(security=tmp_path / "security", platform="linux")
    assert keychain.read("openai") is None and not keychain.present("openai")
    for action in (
        lambda: keychain.write("openai", KEY),
        lambda: keychain.remove("openai"),
    ):
        with pytest.raises(CredentialError) as failure:
            action()
        assert failure.value.code == "credential_unavailable"
