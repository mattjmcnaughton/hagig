"""Which transcription engines this installation carries (its build mode).

`clients/macos/bundle.sh` writes `hagig/build.json`, `{"engines": [...]}`, into
the bundle it builds: `full` carries every engine, `local` no external engine
and `remote` no local engine (and none of their packages). A checkout or any
other install without the file carries every engine. A file that cannot be
read or parsed carries none, so a damaged bundle never sends audio anywhere.
Standard library only.
"""

import json
from pathlib import Path

LOCAL_ENGINES = frozenset({"qwen3-asr", "mlx-whisper"})
REMOTE_ENGINE = "openai-compatible"
ALL_ENGINES = LOCAL_ENGINES | {REMOTE_ENGINE}

BUILD_FILE = Path(__file__).resolve().parent / "build.json"


def included_engines(path: Path = BUILD_FILE) -> frozenset[str]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return ALL_ENGINES
    except OSError:
        return frozenset()
    engines = None
    try:
        document = json.loads(raw)
        engines = document.get("engines") if isinstance(document, dict) else None
    except ValueError:
        pass
    if not isinstance(engines, list) or not all(isinstance(e, str) for e in engines):
        return frozenset()
    return frozenset(engines) & ALL_ENGINES
