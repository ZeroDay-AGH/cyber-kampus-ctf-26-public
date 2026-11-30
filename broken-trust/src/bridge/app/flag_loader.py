# AERO-02 — ladowanie i walidacja flagi bridge'a.
"""Flaga: wczytana przy starcie z FLAG_FILE (montowane :ro z src/flag.txt).

Brak pliku, zly format lub wartosc przykladowa = kontener nie startuje.
Flaga nigdy nie jest logowana.
"""

import re

FLAG_RE = re.compile(r"^zeroday\{[A-Za-z0-9_-]+\}$")

EXAMPLE_VALUES = {
    "zeroday{aero_broken_trust_example}",
    "zeroday{aero_broken_trust_test}",
    "zeroday{aero_broken_trust_placeholder}",
}


class FlagError(RuntimeError):
    """Niepoprawna konfiguracja flagi."""


def load_flag(path):
    """Wczytuje i waliduje flage; rzuca FlagError przy problemie."""
    try:
        with open(path, "rb") as fh:
            content = fh.read(514)
        if len(content) > 512:
            raise FlagError("flag file is too large")
        flag = content.removesuffix(b"\n").removesuffix(b"\r").decode("ascii")
    except (OSError,UnicodeError):
        raise FlagError("cannot read a valid ASCII flag file") from None
    if not FLAG_RE.fullmatch(flag):
        raise FlagError("flag file must contain one zeroday{...} value")
    if flag in EXAMPLE_VALUES:
        raise FlagError("replace the example flag before starting")
    return flag
