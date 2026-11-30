# AERO-03 — Final Orbit

**Zeroday CTF · Embedded Security · poziom Hard**

Przechwyciliśmy komputer sterujący satelity AERO-CORE-03. Urządzenie chroni
procedurę autodestrukcji autoryzacją kryptograficzną Ground Segment, której
nie posiadamy. Przeanalizuj firmware, przejmij kontrolę nad jego wykonaniem
i uruchom procedurę autodestrukcji.

Format flagi: `zeroday{...}`. Flagę wydaje wyłącznie instancja
organizatora, dostępna przez `./run.sh --remote`. Lokalna instancja służy
do analizy i testowania.

## Co dostajesz i jak z tego korzystać

| Plik | Do czego służy |
|---|---|
| `chall` | Firmware satelity: plik ELF dla ARM Cortex-M3, bez symboli. Uruchamiasz go w QEMU, analizujesz w Ghidrze lub debugujesz przez GDB. |
| `groundstation.py` | Stacja naziemna w Pythonie. Udostępnia konsolę `aero>` i komunikuje się z firmware'em lokalnie albo zdalnie. |
| `run.sh` | Uruchamia stację naziemną z dołączonym firmware'em. |
| `server_url.txt` | Adres instancji organizatora. Wpisuje go organizator. |

Polecenia wpisujesz w konsoli **stacji naziemnej**. Dla poleceń urządzenia,
takich jak `ping` i `status`, stacja buduje binarne ramki protokołu LTCP/1
i wysyła je do `chall`. Polecenie `help` wyświetla pomoc samej stacji.
Sam firmware obsługuje ramki LTCP/1; tekstową konsolę zapewnia
`groundstation.py`.

Poniższe polecenia systemowe wykonuj w katalogu zawierającym `run.sh`,
`groundstation.py` i `chall`. W repozytorium jest to katalog `challenge/`.

## Szybki start

### Lokalna analiza

Wymagania: Python >= 3.10 oraz `qemu-system-arm` z maszyną `mps2-an385`.
Stacja korzysta wyłącznie z biblioteki standardowej Pythona.

W terminalu uruchom:

```sh
./run.sh
```

Po pojawieniu się konsoli możesz wpisać:

```text
aero> ping
[PING] seq=257 status=0x00 (OK)
  text: PONG
aero> status
[SYSTEM_STATUS] seq=258 status=0x00 (OK)
  mode=0x02 power=88% temp=21C
  rx_frames=2 tx_frames=1 err_frames=0 profiles=0
aero> config
```

`aero>` oznacza znak zachęty — wpisujesz tylko tekst po nim. Polecenie
`help` wyświetla listę poleceń konsoli, a `quit` kończy pracę stacji.

Te same polecenia możesz wykonać bez interaktywnej konsoli:

```sh
./run.sh --eval 'ping; status; config'
```

### Instancja organizatora

Do połączenia zdalnego wystarczy Python >= 3.10. QEMU działa po stronie
organizatora.

Gdy adres jest zapisany w `server_url.txt`, uruchom:

```sh
./run.sh --remote
```

Możesz też podać adres bezpośrednio. Zastąp `HOST:PORT` adresem organizatora:

```sh
./run.sh --remote HOST:PORT
./run.sh --remote HOST:PORT --eval 'ping; status'
```

Polecenia konsoli są takie same w trybie lokalnym i zdalnym. Każde nowe
połączenie korzysta ze świeżej kopii firmware'u, uruchamianej przez serwer
po odebraniu pierwszej linii danych. Po zamknięciu sesji przez serwer
uruchom stację ponownie; stan poprzedniej sesji jest tracony.

## Co wpisać w konsoli `aero>`

Nazwy zapisane wielkimi literami, np. `SYSTEM_STATUS`, oznaczają operacje
protokołu. W konsoli używasz krótszych poleceń z pierwszej kolumny:

| Polecenie w konsoli | Operacja protokołu | Command ID | Działanie |
|---|---|---|---|
| `ping` | `PING` | `0x01` | Sprawdza komunikację; urządzenie odpowiada `PONG`. |
| `status` | `SYSTEM_STATUS` | `0x02` | Odczytuje stan urządzenia i liczniki sesji. |
| `config` | `READ_CONFIGURATION` | `0x03` | Odczytuje konfigurację. |
| `upload <hex>` | `UPLOAD_MISSION_PROFILE` | `0x04` | Wysyła bajty profilu zapisane szesnastkowo. |
| `upload-file <path>` | `UPLOAD_MISSION_PROFILE` | `0x04` | Odczytuje profil z pliku na komputerze, na którym działa stacja, i wysyła jego bajty. |
| `scuttle [nonce+sig-hex]` | `SCUTTLE` | `0x05` | Wysyła żądanie autodestrukcji z opcjonalnym payloadem. Wymagania autoryzacji opisano niżej. |

Przykłady poleceń konsoli:

```text
ping
status
config
upload 01 02 03 04
upload-file profile.bin
raw 0x02
raw 0x04 01020304
help
quit
```

`upload 01 02 03 04` wysyła cztery bajty `01 02 03 04`. Spacje w danych
hex są dozwolone. W `upload-file` podajesz ścieżkę do własnego pliku;
`profile.bin` w przykładzie jest nazwą przykładową. Stacja rozpoznaje
zawartość pliku jako hex, jeśli po usunięciu separatorów i opcjonalnego
początkowego `0x` pozostaje parzysta liczba cyfr szesnastkowych. W pozostałych
przypadkach wysyła zawartość pliku jako surowe bajty.

O sposobie odczytu decyduje zawartość, a nie rozszerzenie pliku. Na przykład
plik zawierający tekst `4142` zostanie wysłany jako dwa bajty `41 42`.
Ścieżka w `upload-file` musi być jednym argumentem bez spacji; konsola
stacji dzieli polecenie po białych znakach i nie obsługuje cytowania ścieżek.

### Polecenia pomocnicze stacji

| Polecenie | Działanie |
|---|---|
| `raw <command-id> [payload-hex]` | Wysyła operację o podanym ID z opcjonalnymi danymi hex. Stacja sama buduje nagłówek LTCP/1 i oblicza CRC32. |
| `help` | Wyświetla polecenia konsoli. |
| `quit` | Kończy pracę stacji. |

`raw` przyjmuje ID dziesiętnie lub szesnastkowo z prefiksem `0x`.
Przykładowo `status`, `raw 2` i `raw 0x02` wywołują tę samą operację
`SYSTEM_STATUS`. `raw 0x04 01020304` wysyła taki sam profil jak
`upload 01 02 03 04`.

`upload-file` i `raw` są funkcjami klienta wykorzystującymi komendy
protokołu. `help` i `quit` są obsługiwane lokalnie przez stację.

## Opcje uruchamiania stacji

Opcje z prefiksem `--` podajesz w terminalu przy uruchamianiu `run.sh`.

| Opcja | Działanie |
|---|---|
| `--help` | Wyświetla opcje uruchamiania stacji i kończy program. |
| `--remote [HOST:PORT]` | Łączy z instancją organizatora. Bez adresu używa `AERO_CORE_URL`, a następnie `server_url.txt`. |
| `--eval 'ping; status; config'` | Wykonuje polecenia konsoli rozdzielone średnikami i kończy program. |
| `--gdb [PORT]` | Włącza gdbstub lokalnego QEMU; domyślny port to `1234`. |
| `--chall PATH` | Wybiera plik firmware'u do uruchomienia lokalnego. |

**Dwa rodzaje pomocy:** `./run.sh --help` pokazuje opcje uruchamiania,
a `help` wpisane przy `aero>` pokazuje polecenia konsoli.

## Debugowanie lokalne

Opcjonalne narzędzia: `gdb-multiarch` lub `arm-none-eabi-gdb` oraz Ghidra.
W pierwszym terminalu uruchom:

```sh
./run.sh --gdb 1234
```

QEMU udostępni gdbstub na porcie `1234`; firmware od razu pracuje.
W drugim terminalu, w tym samym katalogu, uruchom:

```sh
gdb-multiarch ./chall
```

Następnie w konsoli GDB wpisz:

```text
target remote localhost:1234
```

Gdy chcesz wznowić wykonanie zatrzymanego urządzenia, wpisz w GDB
`continue`. Obsługa poleceń stacji wymaga, aby firmware pracował.

Opcja `--gdb` jest dostępna wyłącznie w trybie lokalnym.

## Architektura urządzenia

* CPU: ARM Cortex-M3, Thumb-2, bez FPU; firmware działa bez systemu operacyjnego.
* Platforma emulowana: QEMU `mps2-an385`.
* Kod od `0x00000000`; adresy są stałe, bez ASLR.
* RAM: `0x20000000`, rozmiar 4 MiB; stos rośnie w dół od `0x20400000`.
* `UART0 @ 0x40004000`: kanał operatorski używany przez stację.
* `UART1 @ 0x40005000`: kanał serwisowy supervisora; urządzenie tylko
  nadaje. Kanał ten jest dostępny infrastrukturze organizatora.
* Banner startowy na UART0 ma dwie linie: `AERO-CORE-03 OBC` oraz
  `FW 1.3.7 LTCP/1 READY`. Każda kończy się CRLF; przed pierwszą jest
  dodatkowy pusty wiersz. Tekstowy banner firmware'u zobaczysz lokalnie;
  połączenie zdalne zaczyna się od komentarzy bridge'a.

## Protokół LTCP/1

Ta sekcja przydaje się przy analizie firmware'u lub pisaniu własnego
klienta. Do korzystania z poleceń konsoli wystarcza stacja naziemna,
która buduje i odczytuje ramki automatycznie.

Wszystkie wielobajtowe pola liczbowe są zapisane w kolejności little-endian.

| Offset | Rozmiar | Pole |
|---|---|---|
| `0` | 2 B | Magic: `0x4C 0x54`, czyli `LT`. |
| `2` | 1 B | Wersja: `0x01`. |
| `3` | 1 B | Typ: `0x01` = żądanie, `0x02` = odpowiedź. |
| `4` | 2 B | Numer sekwencji. |
| `6` | 4 B | Command ID. |
| `10` | 2 B | Długość payloadu `N`, maksymalnie 256 B. |
| `12` | `N` B | Payload. |
| `12 + N` | 4 B | CRC32 od pola wersji do końca payloadu, z pominięciem magic. |

CRC-32/ISO-HDLC (PKZIP/PNG): wielomian odwrócony `0xEDB88320`,
initial `0xFFFFFFFF`, xorout `0xFFFFFFFF`. W Pythonie użyj `zlib.crc32`.

Odpowiedź powtarza numer sekwencji i Command ID żądania. Pierwszy bajt
payloadu odpowiedzi to status. Ramki z błędnym CRC lub `N > 256` są cicho
odrzucane. Po odrzuceniu parser wraca do szukania magic w dalszej części
strumienia; ponownie wysłana poprawna ramka pozwala kontynuować komunikację.
Cała ramka ma `16 + N` bajtów, maksymalnie 272 B.

### Statusy odpowiedzi

| Wartość | Nazwa | Znaczenie |
|---|---|---|
| `0x00` | `OK` | Powodzenie. |
| `0x01` | `ERR_UNKNOWN` | Nieznany Command ID. |
| `0x02` | `ERR_BAD_LENGTH` | Niewłaściwa długość payloadu. |
| `0x03` | `ERR_BAD_STATE` | Niewłaściwy stan urządzenia. |
| `0x04` | `ERR_INTERNAL` | Błąd wewnętrzny. |
| `0x05` | `ERR_FORBIDDEN` | Wymagana autoryzacja Ground Segment. |

### Payloady komend urządzenia

W kolumnie odpowiedzi początkowe `00` oznacza jeden bajt statusu `OK`.
Liczby w nawiasach oznaczają rozmiary pól w bajtach.

| ID | Operacja | Payload żądania | Odpowiedź przy powodzeniu |
|---|---|---|---|
| `0x01` | `PING` | Pusty. | `00` + tekst `PONG`. |
| `0x02` | `SYSTEM_STATUS` | Pusty. | `00` + mode(1) + power_pct(2) + temp_c(2, signed) + rx_frames(4) + tx_frames(4) + err_frames(4) + profiles(4). |
| `0x03` | `READ_CONFIGURATION` | Pusty. | `00` + config_len(2) + blob(config_len). |
| `0x04` | `UPLOAD_MISSION_PROFILE` | Do 256 B dowolnych danych profilu. | `00` + accepted_len(4). |
| `0x05` | `SCUTTLE` | nonce(16) + podpis Ed25519(64), razem 80 B. | Uruchomienie autodestrukcji; brak zwykłej ramki odpowiedzi LTCP. |

`SYSTEM_STATUS` zwraca mode `0x02` = NOMINAL. Liczniki opisują bieżącą
sesję: odebrane, wysłane i błędne ramki oraz liczbę wgranych profili.
`UPLOAD_MISSION_PROFILE` przyjmuje dowolne bajty, a `accepted_len` zwraca
długość przyjętego profilu.

### Autoryzacja SCUTTLE

Urządzenie sprawdza podpis Ed25519 zgodnie z RFC 8032 nad 16-bajtowym
nonce. Przechowuje publiczny klucz Ground Segment. Klucz prywatny
pozostaje po stronie Ground Segment.

* Payload o długości innej niż 80 B daje `ERR_BAD_LENGTH` (`0x02`).
* Payload 80 B z niepoprawnym podpisem daje `ERR_FORBIDDEN` (`0x05`)
  oraz tekst `ED25519 GROUND SEGMENT AUTH REQUIRED`.
* Poprawny podpis uruchamia procedurę autodestrukcji.

W konsoli `scuttle` bez argumentu wysyła pusty payload, więc zwraca błąd
długości. Aby wysłać nonce i podpis, użyj `scuttle <hex>` z 160 cyframi
szesnastkowymi reprezentującymi 80 bajtów: najpierw nonce, potem podpis.

Po uruchomieniu autodestrukcji lokalna stacja odczytuje komunikaty tekstowe
z UART0. Na instancji organizatora bridge wysyła linię z flagą i zamyka
połączenie. Teksty UART0 nie są przesyłane klientowi zdalnemu.

Wszystkie pięć komend urządzenia opisano powyżej. Nieznany Command ID
zwraca `ERR_UNKNOWN` (`0x01`) bez dodatkowego tekstu.

## Komunikacja z serwerem organizatora

Stacja obsługuje poniższy transport automatycznie. Przy pisaniu własnego
klienta obowiązują następujące zasady:

* Klient wysyła jedną pełną ramkę LTCP/1 zapisaną jako hex małymi literami
  w każdej linii.
* Serwer odpowiada liniami hex zawierającymi ramki odpowiedzi.
* Linie zaczynające się od `#` są komentarzami serwera.
* Gdy urządzenie wykona procedurę autodestrukcji, serwer jednorazowo
  wysyła linię `FLAG <flaga>`.

Każde połączenie uruchamia świeżą kopię firmware'u w QEMU bez debugera.
Na serwerze działa ten sam plik `chall` co lokalnie, więc adresy i offsety
ustalone podczas analizy lokalnej obowiązują również zdalnie.

## Wskazówki warsztatowe

* Do Ghidry importuj `chall` jako ARM Cortex, little-endian, Thumb.
* Tablica wektorów zaczyna się pod `0x0`. Pierwsze słowo zawiera początkowy
  wskaźnik stosu, a drugie — adres handlera resetu.
* Wykorzystaj lokalne QEMU i GDB do analizy zachowania urządzenia.

## Licencje

Firmware zawiera implementację Ed25519 z biblioteki **Monocypher 4.0.3**
(dualna licencja BSD-2-Clause / CC-0,
https://github.com/LoupVaillant/Monocypher). Pełny tekst licencji znajduje
się w `src/firmware/ed25519/LICENCE.md` w materiale organizatora.
Pozostały kod i materiały AERO-03: własność autorów zadania.
