# AERO-02 — Broken Trust — pełne rozwiązanie (prywatne)

> Materiał organizatora. Zawiera pełną analizę i referencyjny solver
> (`solve.py`). Nie może trafić do uczestników — `make -C src dist`
> pakuje wyłącznie `challenge/`.

## 0. Streszczenie

Zadanie to **podatność logiczna w maszynie stanów autoryzacji sesji**.
Wszystkie komendy są jawne; droga do chronionego `ARCHIVE_EXPORT`
prowadzi przez legalne komendy użyte w nietypowej kolejności:

```
SESSION_OPEN                     -> sesja ACTIVE, role_granted = OPERATOR
AUTH_BEGIN(0x02 SERVICE)        -> role_requested = SERVICE, auth = IN_PROGRESS
                                 (autoryzacji NIGDY nie da się zakończyć)
SESSION_SUSPEND                  -> snapshot niedomkniętej autoryzacji
SESSION_RESUME(id)               -> PODATNOŚĆ: role_granted := role_requested
SESSION_STATUS                   -> potwierdzenie: granted=SERVICE, auth=IN_PROGRESS
ARCHIVE_EXPORT                   -> kontrola tylko po role_granted => OK (192 B)
```

Po udanym eksporcie na instancji organizatora bridge (protokół linii hex,
TCP 7332) wydaje flagę `FLAG zeroday{turn_it_off_then_on_it_will_work_trust_me}`.
Lokalna instancja (QEMU) jest treningiem — archiwum jest publiczne
i nie zawiera flagi.

## 1. Analiza statyczna (Ghidra) — realne adresy finalnej binarki

Binarka: `challenge/chall` — ELF32 little-endian ARM Cortex-M3 (Thumb),
bez symboli (`strip --strip-debug --strip-unneeded`), załadowana pod
adres `0x00000000` (linker `src/firmware/linker.ld`: `CODE ORIGIN=0`).
W Ghidrze import z opcją ARM:little:ELF i bazą `0x0`. Wskaźniki funkcji
Thumb mają ustawiony najmłodszy bit; adresy instrukcji w tabeli poniżej
są podane bez tego bitu.

Struktura pliku (z `dev/artifacts/chall.disasm`, wersja finalna):

| Element | Adres (VMA) | Uwagi |
|---|---|---|
| tablica wektorów | `0x00000000` | `SP=0x20400000`, Reset `0xcc` |
| `main` | `0x00000040` | pętla UART -> parser -> dispatcher |
| `uart_read_byte_blocking` | `0x00000126` | polling CMSDK APB UART |
| `crc32_buf` | `0x0000016c` | CRC-32/ISO-HDLC (check `0xCBF43926`) |
| `ltcp_parser_feed` | `0x000001ae` | parser strumieniowy LTCP/1 |
| `ltcp_build_frame` | `0x00000326` | serializer LTCP/1 |
| `session_reset` | `0x000003b0` | |
| `session_open` | `0x00000414` | id od 1, `role_granted:=OPERATOR` |
| `session_close` | `0x00000450` | wymaga `state==ACTIVE` |
| `session_auth_begin` | `0x00000470` | tylko rola `0x02`, wymaga `auth==0` |
| `session_auth_confirm` | `0x0000049c` | **zawsze odmowa** (`BAD_STATE`) |
| `session_suspend` | `0x000004a0` | kopiuje sesję do `g_snap`, `state:=SUSPENDED` |
| `session_resume` | `0x000004e4` | **PODATNOŚĆ** (sekcja 3) |
| `session_export_allowed` | `0x0000052c` | patrz sekcja 4 |
| `handle_archive_export` | `0x00000654` | `id=0x0B` |
| `handle_session_resume` | `0x000006a8` | wywołuje `session_resume` instrukcją `bl` pod `0x6d0` |
| `commands_dispatch` | `0x0000090c` | liniowe przeszukiwanie tablicy |
| `command_table` | `0x00000984` | 11 wpisów × 8 B: `(u32 id, u32 handler)` |
| `archive_blob` | `0x000009dc` | 192 B, zaczyna się od nagłówka misji |
| `"PONG"` | `0x00000944` | |
| `"AERO-RELAY-02 2.0.0"` | `0x0000094c` | odpowiedź `GET_INFO` |
| `"GROUND SEGMENT COUNTERSIGN REQUIRED"` | `0x00000960` | odmowa `AUTH_CONFIRM` |
| `g_snap` | `0x2000043c` | snapshot 12 B (`.bss`) |
| `g_session` | `0x20000448` | sesja bieżąca 12 B (`.bss`) |
| liczniki telemetrii | `0x20000454..` | `rx_frames, rx_bytes, rx_errors, tx_frames, sessions_opened` |

Tablica komend pod `0x984` (klucz do identyfikacji wszystkich handlerów
bez symboli; `commands_dispatch` czyta ją jako `(id, fn)` w pętli `11`
iteracji — dokładnie tyle, ile komend w README zadania):

```
0x984: 01 00 00 00  [handle_ping]
       ...           (11 wpisów: 0x01..0x0B)
```

Z `SESSION_STATUS` (odpowiedź 9 B wraz ze statusem: `status, state, id,
role_requested, role_granted, auth_status`) oraz z porównań w kodzie rekonstruujemy
strukturę 12-bajtową (`g_session`/`g_snap`, identyczna offsetowo):

| offset | pole | wartości |
|---|---|---|
| `+0` | `state` | `0`=NONE, `1`=ACTIVE, `2`=SUSPENDED |
| `+4` | `id` | u32 LE, nadawane od 1 |
| `+8` | `role_requested` | rola żądana w `AUTH_BEGIN` |
| `+9` | `role_granted` | rola **obowiązująca** |
| `+10` | `auth_status` | `0`=NONE, `1`=IN_PROGRESS |

## 2. Model autoryzacji (rekonstrukcja z dezasemblacji)

* `session_open` (`0x414`): nowa sesja startuje z `role_granted=OPERATOR(1)`,
  `role_requested=NONE`, `auth=NONE`. ID nadawane sekwencyjnie od 1.
* `session_auth_begin` (`0x470`): przyjmuje **wyłącznie** rolę `0x02`
  (SERVICE) — każda inna wartość to `ERR_BAD_LENGTH(0x02)`. Ustawia
  `role_requested=SERVICE`, `auth=IN_PROGRESS(1)`. **Nie zmienia
  `role_granted`.**
* `session_auth_confirm` (`0x49c`): przechwycony moduł nie ma kluczy
  Ground Segment, więc potwierdzenie **zawsze** kończy się odmową —
  handler (`0x760`) odpowiada status `0x03` + ASCII
  `"GROUND SEGMENT COUNTERSIGN REQUIRED"` (string @ `0x960`), w **każdym**
  stanie urządzenia. Autoryzacji SERVICE nie da się legalnie zakończyć.
* `session_suspend` (`0x4a0`): kopiuje całą strukturę sesji (12 B,
  `ldmia/stmia` pod `0x4b4/0x4b8`) do `g_snap@0x2000043c`, ustawia
  `g_snap.state:=SUSPENDED(2)` i czyści `g_session`.
* `session_resume` (`0x4e4`): wymaga `g_snap.state==SUSPENDED`
  oraz zgodnego `id`, po czym przywraca snapshot do `g_session`
  z `state:=ACTIVE(1)`.

## 3. Podatność — `session_resume` @ `0x4e4`

Dezasemblacja finalnej binarki (`dev/artifacts/chall.disasm`):

```
000004e4 <session_resume>:            ; thumb
 4e4: 4b0f   ldr  r3, [pc, #60]        ; -> 0x2000043c (g_snap)
 4e6: 781b   ldrb r3, [r3, #0]         ; g_snap.state
 4e8: 2b02   cmp  r3, #2               ; SUSPENDED?
 ...
 4f8: b410   push {r4}
 4fa: 4c0b   ldr  r4, [pc, #44]        ; -> 0x20000448 (g_session)
 4fc: 4b09   ldr  r3, [pc, #36]        ; -> g_snap
 4fe: e893 0007 ldmia.w r3, {r0,r1,r2} ; skopiuj 12 B snapshotu
 502: e884 0007 stmia.w r4, {r0,r1,r2} ; do g_session
 506: 2201   movs r2, #1               ; ACTIVE
 508: 7022   strb r2, [r4, #0]         ; g_session.state := ACTIVE
 50a: 7a1a   ldrb r2, [r3, #8]         ; g_snap.role_requested   <<<
 50c: 7262   strb r2, [r4, #9]         ; g_session.role_granted   <<<
 50e: 2000   movs r0, #0               ; OK
 ...
```

**To jest zamierzona, jedyna podatność zadania**: instrukcje `0x50a/0x50c`
nadpisują **przyznawaną** rolę wznawianej sesji rolą, która była tylko
**żądana** w snapshocie. Poprawny kod wg specyfikacji przywracałby
`role_granted` bez zmian — pole to jest zresztą częścią kopii
`ldmia/stmia` (`0x4fe/0x502`), więc `0x50a/0x50c` to czyste, wykrywalne
w RE odchylenie (jedna para `ldrb/strb` na offsetach `+8/+9`).

Skutek: sesja **zawieszona w trakcie autoryzacji SERVICE** po
`SESSION_RESUME` pracuje w stanie **niespójnym**:

```
state=ACTIVE, role_requested=SERVICE, role_granted=SERVICE, auth=IN_PROGRESS
```

czyli pełne uprawnienia SERVICE przy formalnie niedomkniętej
autoryzacji. Odwrotnie: `resume` bez uprzedniego `AUTH_BEGIN(SERVICE)`
**odejmuje** rolę (`role_granted:=NONE`) — nieintuicyjne, ale bez
eskalacji (pokrywają to testy anty-skrotowe).

## 4. Kontrola eksportu — `session_export_allowed` @ `0x52c`

```
 52e: 781b   ldrb r3, [r3, #0]         ; g_session.state
 530: 2b01   cmp  r3, #1               ; ACTIVE?
 ...
 536: 7a5b   ldrb r3, [r3, #9]         ; g_session.role_granted
 538: 2b02   cmp  r3, #2               ; SERVICE?
 53a: bf14   ite  ne
 53c: 2005   movne r0, #5              ; ERR_FORBIDDEN
 53e: 2000   moveq r0, #0               ; OK
```

Kontrola sprawdza **wyłącznie** `role_granted` — nie bada spójności
`auth_status` z przyznaną rolą. Dlatego stan wyprodukowany przez
`SESSION_RESUME` otwiera archiwum: `handle_archive_export` (`0x654`)
odpowiada `OK` + `archive_len=0x00C0 (192)` + blob z `archive_blob`
pod adresem `0x9dc` (publiczna treść misji — bez flagi; lokalny eksport jest
tylko treningiem).

## 5. Exploit krok po kroku (Groundstation)

Wszystko wykonalne z jawnej dokumentacji — komendy GS: `open`,
`auth-begin service`, `auth-confirm`, `suspend`, `resume`, `status`,
`export` (pełna lista: `challenge/README.md`):

```text
aero> open                          -> session_id=1, role_granted=OPERATOR
aero> auth-begin service            -> role_requested=SERVICE, auth=IN_PROGRESS
aero> auth-confirm d41d8cd9         -> ERR_BAD_STATE (oczekiwane; ślepy zaułek)
aero> suspend                       -> session_id=1, state=SUSPENDED
aero> resume 1                      -> state=ACTIVE role_requested=SERVICE
                                        role_granted=SERVICE  <-- ESKALACJA
                                        auth=IN_PROGRESS
aero> status                        -> potwierdzenie stanu
aero> export                        -> OK, archive (192 B)
```

Na instancji organizatora (`--remote HOST:7332`) po udanym eksporcie
bridge dokleja linię `FLAG zeroday{...}` (dokładnie raz na
połączenie). Każde połączenie dostaje świeżą maszynę — cała sekwencja
musi zostać wykonana w jednym połączeniu.

## 6. Referencyjny solver — `writeup/solve.py`

```sh
# lokalnie: QEMU + pełny łańcuch + wydruk archiwum (trening)
python3 writeup/solve.py

# zdalnie: ten sam łańcuch przeciw bridge'owi organizatora
python3 writeup/solve.py --remote ctf.example.org:7332
```

Solver: wyłącznie stdlib (własny kodek LTCP/1 z CRC wg specyfikacji);
lokalnie uruchamia własne QEMU (`-chardev socket`, prywatny tmpdir),
wykonuje pełny łańcuch z asercjami każdego kroku (w tym `SESSION_STATUS`
jako potwierdzenie `role_granted=SERVICE` przy `auth=IN_PROGRESS`),
lokalnie drukuje archiwum, zdalnie odbiera flagę. **Nie czyta
`src/flag.txt` i nie ma zaszytej flagi** — flaga może pochodzić tylko
z odpowiedzi bridge'a.

## 7. Dlaczego to jedyna droga (audyt)

Pełna analiza alternatywnych ścieżek jest dostępna w pełnym repozytorium
w `dev/docs/VULN.md`. W skrócie:

* `AUTH_CONFIRM` zawsze odmawia — legalne uzyskanie `SERVICE` jest
  niemożliwe (przechwycony moduł nie ma kluczy Ground Segment),
* `session_open` nadaje `role_granted=OPERATOR`, a `session_resume`
  może nadać SERVICE przez podatność; czyszczenie sesji zeruje rolę,
* brak ukrytych komend: `command_table@0x984` ma dokładnie 11 wpisów
  identycznych z README zadania; nieznane ID → `ERR_UNKNOWN`,
* brak podatności pamięciowych: parser/handlery przechodzą ASan+UBSan
  (`make -C src test-sanitize`); bufor parsera ma sztywną deklarowaną
  wielkość, resync nie wychodzi poza ramkę,
* liczniki i ID sesji przepełniają się w RAM bez efektu uprawnieniowego;
  restart kasuje cały stan (RAM), brak trwałego magazynu,
* bridge wydaje flagę **wyłącznie** po ramce odpowiedzi `ARCHIVE_EXPORT`
  (typ `0x02`) ze statusem `OK` po realnym eksporcie w QEMU. CRC żądań
  sprawdza firmware; parser bridge'a sprawdza CRC odpowiedzi z UART.

Wymienione testy z `dev/` uruchamia się w pełnym repozytorium;
paczka organizatora zawiera rozwiązanie i solver, a pomija testy wewnętrzne.
