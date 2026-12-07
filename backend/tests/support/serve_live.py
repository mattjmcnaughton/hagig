"""Test-only server launcher for the live external check (`tests/live/`).

The real server and the real worker, with the API key read once from stdin
instead of the macOS Keychain (Linux has none). The key is never in this
process's arguments or environment. Never reachable from the package.
"""

import os
import sys

from hagig.server import run

key = sys.stdin.readline().strip() or None
sys.stdin.close()
raise SystemExit(run(os.environ, read_key=lambda _provider: key))
