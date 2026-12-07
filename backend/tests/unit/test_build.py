"""The build-mode file `bundle.sh` writes (`hagig/build.json`)."""

import pytest

from hagig.build import ALL_ENGINES, included_engines


def test_no_file_carries_every_engine(tmp_path):
    assert included_engines(tmp_path / "build.json") == ALL_ENGINES


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b'{"engines": ["openai-compatible"]}', {"openai-compatible"}),
        (b'{"engines": ["qwen3-asr", "mlx-whisper"]}', {"qwen3-asr", "mlx-whisper"}),
        (b'{"engines": ["qwen3-asr", "unknown"]}', {"qwen3-asr"}),
        (b'{"engines": "openai-compatible"}', set()),
        (b"not json", set()),
        (b"[]", set()),
    ],
)
def test_a_damaged_file_carries_nothing(tmp_path, content, expected):
    path = tmp_path / "build.json"
    path.write_bytes(content)
    assert included_engines(path) == expected
