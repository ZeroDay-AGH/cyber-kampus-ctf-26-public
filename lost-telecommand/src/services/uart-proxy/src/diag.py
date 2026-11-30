"""Inspect firmware UART lines for diagnostic MODE proof."""

from __future__ import annotations

import re

_STATUS_DIAGNOSTIC = re.compile(
    r"^LTCP/1 OK SEQ=[0-9A-Fa-f]{4} CMD=10 MODE=DIAGNOSTIC\r?$"
)


def is_diagnostic_mode_status(line: bytes | str) -> bool:
    """True for a firmware GET_STATUS success line reporting MODE=DIAGNOSTIC."""

    if isinstance(line, bytes):
        try:
            text = line.decode("ascii", errors="strict")
        except UnicodeDecodeError:
            return False
    else:
        text = line
    text = text.strip("\n")
    if "DATA=" in text:
        return False
    return _STATUS_DIAGNOSTIC.match(text) is not None
