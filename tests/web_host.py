"""web_boot imported on the host, where the tests drive the browser's console:
beside it the browser's board_values (tools/board_config.py's, from its
board.toml), which only the web build stages. The caller puts web_boot's
folders on sys.path."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def import_web_boot():
    """The web_boot module, imported over the browser's board_values the
    first time (another test's board may hold the name meanwhile)."""
    if "web_boot" not in sys.modules:
        sys.path.insert(0, ROOT)
        from tools import board_config
        held = sys.modules.get("board_values")
        sys.modules["board_values"] = board_config.board_values_as_module(
            os.path.join(ROOT, "firmware", "web_runner"))
        try:
            import web_boot  # noqa: F401
        finally:
            if held is None:
                del sys.modules["board_values"]
            else:
                sys.modules["board_values"] = held
    return sys.modules["web_boot"]
