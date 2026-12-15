"""TOML configuration (TDD section 3).

Read only from `config.toml` with stdlib `tomllib`, validated by strict
pydantic models; there are no environment-variable overrides. Errors name the
field and a stable code, never the offending value, an unknown key's name, or
pydantic's messages (which echo input).
"""

import contextlib
import platform
import re
import tomllib
import unicodedata
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

EditorMode = Literal["standard", "vim"]
ModelId = Literal["qwen3-asr-0.6b", "qwen3-asr-1.7b", "whisper-large-v3-turbo"]
NetworkIsolation = Literal["required", "disabled"]
TranscriptionMode = Literal["local", "external"]
Provider = Literal["openai", "openrouter", "custom"]

# External transcription (opt-in). Both presets take OpenAI's multipart
# `POST <base>/audio/transcriptions`; only the base and model names differ.
PROVIDER_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
PROVIDER_DEFAULT_MODELS = {
    "openai": "gpt-transcribe",
    "openrouter": "openai/whisper-large-v3-turbo",
}
# Whether a model uses the vocabulary Hagig sends as `prompt`: "used",
# "ignored", or "some_providers" when OpenRouter routes the model to several
# providers and only some pass `prompt` on (OpenAI, Azure OpenAI, Groq,
# Together and Alibaba endpoints do; others take `keyterms[]`, never sent).
VocabularyUse = Literal["used", "ignored", "some_providers"]


@dataclass(frozen=True)
class PresetModel:
    id: str
    name: str
    vocabulary: VocabularyUse


# Suggestions for Settings, default first; any other model name still works.
# OpenAI's other transcription models shut down on 2027-02-26.
PROVIDER_MODELS: dict[str, tuple[PresetModel, ...]] = {
    "openai": (PresetModel("gpt-transcribe", "GPT Transcribe", "used"),),
    "openrouter": (
        # DeepInfra, PrimeIntellect or Groq; only Groq passes `prompt` on.
        PresetModel(
            "openai/whisper-large-v3-turbo", "Whisper large-v3 turbo", "some_providers"
        ),
        PresetModel("openai/gpt-transcribe", "GPT Transcribe", "used"),
        PresetModel("microsoft/mai-transcribe-2.5", "MAI-Transcribe 2.5", "ignored"),
        PresetModel(
            "mistralai/voxtral-mini-transcribe-3-0",
            "Voxtral Mini Transcribe 3",
            "ignored",
        ),
    ),
}
# Plain http is allowed only to this machine, for a self-hosted server.
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_BASE_URL_CHARS = 2048
_EXTERNAL_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")

APPLE_SILICON_ONLY_MODEL_IDS = frozenset({"whisper-large-v3-turbo"})

IssueCode = Literal[
    "missing",
    "unknown_key",
    "invalid_value",
    "invalid_type",
    "too_many",
    "too_long",
    "too_large",
    "model_unsupported_on_platform",
]
_ISSUE_CODES = frozenset(get_args(IssueCode))

# Far above any real file (vocabulary is capped at 16 KiB); bounds the read.
MAX_CONFIG_BYTES = 1024 * 1024
MAX_TERMS = 200
MAX_TERM_CHARS = 100
MAX_TERMS_UTF8_BYTES = 16 * 1024
# Terms are embedded in model prompts, so no control or line-break characters.
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Zl", "Zp"})


def is_apple_silicon() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def _fail(code: IssueCode) -> PydanticCustomError:
    return PydanticCustomError(code, code)


def _term(value: str) -> str:
    term = value.strip()
    if not term or any(unicodedata.category(c) in _FORBIDDEN_CATEGORIES for c in term):
        raise _fail("invalid_value")
    if len(term) > MAX_TERM_CHARS:
        raise _fail("too_long")
    return term


def _terms(terms: list[str]) -> list[str]:
    if len(terms) > MAX_TERMS:
        raise _fail("too_many")
    if sum(len(term.encode()) for term in terms) > MAX_TERMS_UTF8_BYTES:
        raise _fail("too_large")
    return terms


# Global shortcuts (the macOS app registers them; the server ignores them).
# Lowercase tokens joined by "+": one or more distinct modifiers, in any order,
# and exactly one key. Keys name physical positions on a US layout (macOS
# virtual key codes), so "a" is the key labelled A there whatever the layout.
SHORTCUT_MODIFIERS = frozenset({"cmd", "ctrl", "option", "shift"})
SHORTCUT_KEYS = frozenset(
    [chr(c) for c in range(ord("a"), ord("z") + 1)]
    + [str(d) for d in range(10)]
    + [f"f{n}" for n in range(1, 13)]
    + ["space", "return", "tab", "escape"]
    + ["minus", "equal", "comma", "period", "slash", "semicolon"]
)
DEFAULT_RECORD_SHORTCUT = "ctrl+option+space"
DEFAULT_CANCEL_SHORTCUT = "ctrl+option+escape"
DEFAULT_COPY_SHORTCUT = "cmd+shift+c"
DEFAULT_DISMISS_SHORTCUT = "cmd+shift+d"


def parse_shortcut(value: str) -> tuple[frozenset[str], str] | None:
    """The modifiers and key of a shortcut, or None when it is not valid."""
    tokens = value.split("+")
    modifiers = [token for token in tokens if token in SHORTCUT_MODIFIERS]
    keys = [token for token in tokens if token not in SHORTCUT_MODIFIERS]
    if (
        not modifiers
        or len(set(modifiers)) != len(modifiers)
        or len(keys) != 1
        or keys[0] not in SHORTCUT_KEYS
    ):
        return None
    return frozenset(modifiers), keys[0]


def _shortcut(value: str) -> str:
    if parse_shortcut(value) is None:
        raise _fail("invalid_value")
    return value


_TABLE = ConfigDict(extra="forbid", strict=True, frozen=True)


class EditorConfig(BaseModel):
    model_config = _TABLE
    mode: EditorMode = "standard"


class ModelConfig(BaseModel):
    model_config = _TABLE
    # Required, with no default model (owner decision, 2026-11-10).
    id: ModelId

    @field_validator("id")
    @classmethod
    def _platform(cls, value: ModelId, info: ValidationInfo) -> ModelId:
        # load_config always supplies the platform; without it, fail closed.
        apple_silicon = (info.context or {}).get("apple_silicon", False)
        if value in APPLE_SILICON_ONLY_MODEL_IDS and not apple_silicon:
            raise _fail("model_unsupported_on_platform")
        return value


class InferenceConfig(BaseModel):
    model_config = _TABLE
    network_isolation: NetworkIsolation = "required"


class VocabularyConfig(BaseModel):
    model_config = _TABLE
    terms: Annotated[
        list[Annotated[str, AfterValidator(_term)]], AfterValidator(_terms)
    ] = []


Shortcut = Annotated[str, AfterValidator(_shortcut)]


class ShortcutsConfig(BaseModel):
    """`record` and `cancel` are global; `copy` (Copy all) and `dismiss` act
    only while a transcript is in review. All four must differ."""

    model_config = _TABLE
    record: Shortcut = DEFAULT_RECORD_SHORTCUT
    # Later fields are validated even as defaults, so an earlier one equal to a
    # default is refused there.
    cancel: Shortcut = Field(DEFAULT_CANCEL_SHORTCUT, validate_default=True)
    # `copy` would shadow `BaseModel.copy`; the TOML key is still `copy`.
    copy_all: Shortcut = Field(
        DEFAULT_COPY_SHORTCUT, alias="copy", validate_default=True
    )
    dismiss: Shortcut = Field(DEFAULT_DISMISS_SHORTCUT, validate_default=True)

    @field_validator("cancel", "copy_all", "dismiss")
    @classmethod
    def _distinct(cls, value: str, info: ValidationInfo) -> str:
        # The same chord cannot do two things: compared with every earlier
        # field (same modifier set and key). An invalid earlier one is absent
        # from `info.data` and already reported.
        chord = parse_shortcut(value)
        if any(parse_shortcut(other) == chord for other in info.data.values()):
            raise _fail("invalid_value")
        return value


def _base_url(value: str) -> str:
    """An HTTPS base URL, or plain HTTP only to this machine (a local server).

    No credentials, query or fragment; a trailing slash is dropped so
    `<base>/audio/transcriptions` is the only shape a request takes.
    """
    url = value.rstrip("/")
    parts = None
    with contextlib.suppress(ValueError):
        split = urllib.parse.urlsplit(url)
        _ = split.port  # raises on a malformed or out-of-range port
        parts = split
    if (
        parts is None
        or len(url) > MAX_BASE_URL_CHARS
        or any(c.isspace() or unicodedata.category(c) == "Cc" for c in url)
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or url.endswith("?")
        or url.endswith("#")
        or not (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS)
        )
    ):
        raise _fail("invalid_value")
    return url


def _external_model(value: str) -> str:
    if not _EXTERNAL_MODEL.fullmatch(value):
        raise _fail("invalid_value")
    return value


class TranscriptionConfig(BaseModel):
    """Where speech is transcribed. `local` (the default) never uploads audio;
    `external` is the explicit opt-in that sends it to `provider`."""

    model_config = _TABLE
    mode: TranscriptionMode = "local"
    provider: Provider = "openai"
    # Custom only; the presets fix their own.
    base_url: Annotated[str, AfterValidator(_base_url)] | None = Field(
        None, validate_default=True
    )
    # Optional for presets (their default is used); required for custom.
    model: Annotated[str, AfterValidator(_external_model)] | None = Field(
        None, validate_default=True
    )
    # Vocabulary leaves the machine only when this is also on.
    send_vocabulary: bool = False

    @field_validator("base_url", "model")
    @classmethod
    def _for_provider(cls, value: str | None, info: ValidationInfo) -> str | None:
        # `provider` precedes both fields, so it is in `info.data` when valid.
        provider = info.data.get("provider")
        if provider == "custom" and value is None:
            raise _fail("missing")
        if info.field_name == "base_url" and provider != "custom" and value is not None:
            # A preset's address is fixed, so a stray one is never silently used.
            raise _fail("invalid_value")
        return value

    @property
    def endpoint(self) -> str:
        """The base URL requests go to: the preset's, or the custom one."""
        return self.base_url or PROVIDER_BASE_URLS[self.provider]

    @property
    def model_name(self) -> str:
        return self.model or PROVIDER_DEFAULT_MODELS[self.provider]


class Config(BaseModel):
    model_config = _TABLE
    editor: EditorConfig = EditorConfig()
    # Required in local mode only (no default model; owner decision 2026-11-10).
    model: ModelConfig | None = None
    inference: InferenceConfig = InferenceConfig()
    vocabulary: VocabularyConfig = VocabularyConfig()
    shortcuts: ShortcutsConfig = ShortcutsConfig()
    transcription: TranscriptionConfig = TranscriptionConfig()

    @model_validator(mode="before")
    @classmethod
    def _model_table(cls, data: Any) -> Any:
        # A missing [model] table reports `model.id missing`, not `model missing`,
        # unless external mode is chosen, which needs no local model.
        if isinstance(data, dict) and "model" not in data:
            table = data.get("transcription")
            external = isinstance(table, dict) and table.get("mode") == "external"
            if not external:
                return {**data, "model": {}}
        return data

    @property
    def external(self) -> bool:
        return self.transcription.mode == "external"

    @property
    def active_model(self) -> str:
        """What transcribes: the local model alias, or the external model name."""
        if self.external:
            return self.transcription.model_name
        assert self.model is not None  # required in local mode
        return self.model.id

    @property
    def sent_vocabulary(self) -> tuple[str, ...]:
        """The terms given to whatever transcribes; none leave unless allowed."""
        if self.external and not self.transcription.send_vocabulary:
            return ()
        return tuple(self.vocabulary.terms)


@dataclass(frozen=True)
class ConfigIssue:
    field: str
    code: str


class ConfigError(Exception):
    """Configuration was rejected. Every part is content-free.

    `code` is `config_unreadable`, `config_too_large`, `config_syntax` or
    `config_invalid`; the last carries `issues`.
    """

    def __init__(self, code: str, issues: tuple[ConfigIssue, ...] = ()) -> None:
        details = "; ".join(f"{issue.field} {issue.code}" for issue in issues)
        super().__init__(f"{code}: {details}" if details else code)
        self.code = code
        self.issues = issues


# Each step raises its ConfigError after leaving the except block, so no
# content-bearing OS, TOML or pydantic exception is chained onto it.


def load_config(path: Path, *, apple_silicon: bool | None = None) -> Config:
    """Load and validate configuration.

    A missing file is an empty configuration, which fails because `model.id`
    is required; every other field has a default.
    """
    if apple_silicon is None:
        apple_silicon = is_apple_silicon()
    data = _parse(_read(path))
    try:
        return Config.model_validate(data, context={"apple_silicon": apple_silicon})
    except ValidationError as error:
        issues = validation_issues(error)
    raise ConfigError("config_invalid", issues)


def _read(path: Path) -> bytes:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        return b""
    except OSError:
        raw = None
    if raw is None:
        raise ConfigError("config_unreadable")
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError("config_too_large")
    return raw


def _parse(raw: bytes) -> dict[str, Any]:
    try:
        return tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError):
        pass
    raise ConfigError("config_syntax")


def validation_issues(error: ValidationError) -> tuple[ConfigIssue, ...]:
    issues = []
    for detail in error.errors(include_url=False, include_context=False):
        loc = detail["loc"]
        kind = detail["type"]
        if kind == "extra_forbidden":
            # The unknown key is user input; name only its table.
            issues.append(ConfigIssue(_field(loc[:-1]), "unknown_key"))
        elif kind == "literal_error":
            code = (
                "invalid_value" if isinstance(detail["input"], str) else "invalid_type"
            )
            issues.append(ConfigIssue(_field(loc), code))
        elif kind.endswith("_type"):
            issues.append(ConfigIssue(_field(loc), "invalid_type"))
        elif kind in _ISSUE_CODES:
            issues.append(ConfigIssue(_field(loc), kind))
        else:
            issues.append(ConfigIssue(_field(loc), "invalid_value"))
    return tuple(issues)


# Pydantic names a failing default by its attribute, not its alias.
_TOML_NAMES = {"copy_all": "copy"}


def _field(loc: tuple[int | str, ...]) -> str:
    parts = (
        f"[{part}]" if isinstance(part, int) else f".{_TOML_NAMES.get(part, part)}"
        for part in loc
    )
    return "".join(parts).lstrip(".") or "<root>"
