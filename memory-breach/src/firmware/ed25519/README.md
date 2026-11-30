# Monocypher 4.0.3 (vendored)

Pochodzenie: https://github.com/LoupVaillant/Monocypher, tag **4.0.3**
(publikacja 2026-06-15). Pliki pobrane 1:1 z katalogu `src/` (bez zmian):

| plik | sha256 |
|------|--------|
| monocypher.c | f1f838cdd483bdebe0df0ff5c5ed60535e496f769c6a2f933ac4c0b114207123 |
| monocypher.h | fcaf6ed771358bb4f40fba016f6518ae86ec02b1b877d2cc35ad92d3a26fd7b3 |
| monocypher-ed25519.c | (ponizej) |
| monocypher-ed25519.h | (ponizej) |

Licencja: **dual BSD-2-Clause / CC-0** — pelny tekst w LICENCE.md.
Copyright (c) 2017-2023 Loup Vaillant, (c) 2017-2019 Michael Savage,
(c) 2017-2023 Fabio Scotoni.

Uzywany wylacznie modul Ed25519 (`crypto_ed25519_check`) do weryfikacji
podpisu Ground Segment w AERO-03. Kryptografia NIE jest zagadka zadania —
to sprawdzona, zewnetrzna implementacja; zadanie polega na exploicie
pamieci, nie na lamaniu podpisow.

Budowanie nie pobiera niczego z internetu — zrodla sa w repozytorium.
ce0d2f8e32ca8f66398ba5b3456cc74327c3eff14e7b950ce7d57be9025cc453  monocypher-ed25519.c
3a3035181f991a158d0e1c7567258f0bae8ba0f1f23c5512b4a1db1b3c9730ce  monocypher-ed25519.h
