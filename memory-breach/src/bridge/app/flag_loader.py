# AERO-03 — ladowanie i walidacja flagi bridge'a.
"""Flaga: wczytana przy starcie z FLAG_FILE (montowane :ro z src/flag.txt).

Brak pliku, zly format lub wartosc przykladowa = kontener nie startuje.
Flaga nigdy nie jest logowana.
"""

import re

FLAG_RE = re.compile(r"^zeroday\{[A-Za-z0-9_-]+\}$")

EXAMPLE_VALUES = {
    "zeroday{aero_memory_breach_example}",
    "zeroday{aero_memory_breach_test}",
    "zeroday{aero_memory_breach_placeholder}",
}


class FlagError(RuntimeError):
    """Niepoprawna konfiguracja flagi."""


def load_flag(path):
    """Wczytuje i waliduje flage; rzuca FlagError przy problemie."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
    except OSError as exc:
        raise FlagError("brak pliku flagi (%s): %s" % (path, exc))
    lines = [ln for ln in content.splitlines() if ln.strip()]
    if len(lines) != 1:
        raise FlagError("plik flagi musi zawierac dokladnie jedna linie "
                        "(znaleziono %d)" % len(lines))
    flag = lines[0].strip()
    if not FLAG_RE.match(flag):
        raise FlagError("flaga nie pasuje do formatu zeroday{...}")
    if flag in EXAMPLE_VALUES:
        raise FlagError("wykryto wartosc przykladowa — ustaw prawdziwa flage")
    return flag
