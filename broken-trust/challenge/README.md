# AERO-02 — Broken Trust

**Zeroday CTF · Embedded Security · Medium**

Dysponujesz standardowym dostępem operatorskim do przechwyconego modułu
**AERO-RELAY-02**. Urządzenie zawiera Blackbox Archive — zapis przebiegu misji.
Eksport archiwum wymaga uprawnień serwisowych, których nie otrzymałeś.
**Przeanalizuj firmware i znajdź sposób na wykonanie chronionego eksportu na
instancji organizatora.** Po sukcesie otrzymasz flagę `zeroday{...}`.

Wszystkie komendy urządzenia są jawne i opisane poniżej. Skup się na logice
ich implementacji i zasadach dostępu do archiwum. Lokalna kopia pozwala badać
zachowanie urządzenia; właściwą flagę wydaje instancja organizatora.

## Zacznij tutaj — cztery otrzymane pliki

Rozpakuj całą paczkę do jednego katalogu:

| Plik | Do czego służy |
|---|---|
| `README.md` | Ten przewodnik: start, komendy i publiczny protokół. |
| `chall` | Firmware ARM Cortex-M3, ELF bez symboli. Otwórz w Ghidrze lub innym narzędziu do analizy ARM; lokalnie wykonuje go QEMU. |
| `run.sh` | Uruchamia `chall` w QEMU i udostępnia jego UART przez lokalne TCP. Pozostaje działającym procesem w swoim terminalu. |
| `groundstation.py` | Stacja naziemna: osobny klient lokalnego QEMU lub serwera organizatora. Nie uruchamia emulatora. |

`chall` jest programem dla ARM, więc na komputerze x86 nie uruchamiasz go przez
`./chall`. Do samej analizy statycznej wystarczy narzędzie obsługujące ELF ARM.
Do połączenia ze zdalną instancją wystarczy Python >= 3.10, bez dodatkowych
pakietów. QEMU potrzebujesz tylko do lokalnych eksperymentów.

## Serwer zawodów — szybki start

Adres i port podaje organizator na platformie CTF. Zastąp przykład poniżej:

```sh
python3 groundstation.py --remote ctf.example.org:7332
```

Nie trzeba przy tym uruchamiać lokalnego `run.sh`. Po połączeniu stacja pokazuje
`aero>` i przyjmuje komendy:

```text
aero> ping
[OK] PONG
aero> info
aero> help
aero> quit
```

Kilka komend w jednym połączeniu można wykonać wsadowo:

```sh
python3 groundstation.py --remote ctf.example.org:7332 --eval 'ping; info; status'
```

**Każde nowe połączenie z serwerem dostaje świeżą instancję urządzenia.**
Operacje, które mają pracować na tej samej sesji, wykonuj w jednym uruchomieniu
Groundstation. `quit`, zerwanie połączenia albo timeout kończą zdalną instancję.
Po ponownym połączeniu rozpoczynasz od stanu początkowego.

Domyślne limity serwera: 180 s bez pełnej kolejnej linii żądania i 900 s na
całe połączenie. `BUSY` oznacza zajęte instancje — spróbuj ponownie później.
`TIMEOUT` oznacza, że trzeba połączyć się ponownie.

## Lokalnie — dwa terminale

Lokalny tryb wymaga Linux/WSL, powłoki `sh`, Pythona >= 3.10 oraz
`qemu-system-arm` z maszyną `mps2-an385` (pakiet `qemu-system-arm`
na Ubuntu/Debianie).

**Terminal 1 — satelita:**

```sh
chmod +x run.sh
./run.sh
```

QEMU wczytuje sąsiadujący plik `chall` i nasłuchuje na `127.0.0.1:7331`.
Komunikat o oczekiwaniu na połączenie jest normalny. Pozostaw ten proces
uruchomiony; firmware rozpoczyna działanie po pierwszym połączeniu.

**Terminal 2 — stacja naziemna:**

```sh
python3 groundstation.py
```

Bez opcji klient łączy się z lokalnym `127.0.0.1:7331`. Możesz sprawdzić `ping`,
`info`, `status`, a potem samodzielnie eksperymentować z pozostałymi komendami.

`quit` zamyka klienta; lokalne QEMU zachowuje stan i pozwala połączyć się
ponownie. **Ctrl+C w terminalu 1** zatrzymuje QEMU. Ponowne uruchomienie
`run.sh` daje świeże urządzenie i kasuje lokalne sesje. Jeden emulowany UART
obsługuje jednego klienta naraz.

Jeżeli port jest zajęty, wybierz taki sam inny port w obu terminalach:

```sh
# Terminal 1:
./run.sh --port 7333
# Terminal 2:
python3 groundstation.py --port 7333
```

Odmowa połączenia lokalnego zwykle oznacza, że QEMU nie działa albo porty są
różne. Opcje programów: `./run.sh --help`, `python3 groundstation.py --help`.
Lokalny eksport zwraca archiwum i komunikat treningowy. Flagę zdobywasz na
serwerze zawodów, wykonując tam chronioną operację.

## Komendy Groundstation

W pierwszej kolumnie jest tekst wpisywany przy `aero>`. Nazwy wielkimi
literami w dalszej dokumentacji oznaczają operacje protokołu:

| Komenda stacji | Operacja i ID | Działanie |
|---|---|---|
| `ping` | `PING`, `0x01` | Sprawdzenie łączności. |
| `info` | `GET_INFO`, `0x02` | Nazwa modułu i wersja firmware. |
| `telemetry` | `GET_TELEMETRY`, `0x03` | Statystyki łącza: odebrane/wysłane ramki, błędy, liczba pomyślnych otwarć sesji. |
| `status` | `SESSION_STATUS`, `0x05` | Aktualny stan sesji, ID, rola żądana/przyznana i status autoryzacji. |
| `open` | `SESSION_OPEN`, `0x04` | Utworzenie sesji z uprawnieniami OPERATOR. |
| `close` | `SESSION_CLOSE`, `0x06` | Zamknięcie aktywnej sesji. |
| `auth-begin service` | `AUTH_BEGIN`, `0x07` | Rozpoczęcie żądania uprawnień SERVICE. |
| `auth-confirm [token-hex]` | `AUTH_CONFIRM`, `0x08` | Przekazanie potwierdzenia Ground Segment. |
| `suspend` | `SESSION_SUSPEND`, `0x09` | Zawieszenie sesji. |
| `resume [session-id]` | `SESSION_RESUME`, `0x0A` | Wznowienie sesji o podanym ID; bez argumentu używa ID zapamiętanego po `open` lub udanym `resume`. |
| `export` | `ARCHIVE_EXPORT`, `0x0B` | Żądanie eksportu Blackbox Archive. |
| `raw <command-id> [payload-hex]` | ID wskazane przez użytkownika | Wysłanie dowolnej komendy LTCP. |
| `help`, `quit` | obsługa lokalna w kliencie | Pomoc i zamknięcie klienta. |

`raw` przyjmuje 32-bitowe ID dziesiętne albo hex z prefiksem `0x`, np.
`raw 0x00000001` odpowiada `ping`. Payload w `raw` oraz token w `auth-confirm`
podawaj jako jeden ciąg par cyfr hex, bez spacji i bez prefiksu `0x`.
Maksymalny payload LTCP ma 256 B, a token `auth-confirm` — 32 B.
Groundstation buduje ramkę, sekwencję i CRC oraz interpretuje odpowiedź. Możesz też wykorzystać jego publiczny kodek LTCP
we własnym skrypcie. Błędy `ERR_BAD_STATE` i `ERR_FORBIDDEN` są odpowiedziami
urządzenia, z którymi możesz eksperymentować podczas analizy.

## Warunki wykonania i błędy komend

Pierwszy bajt payloadu każdej odpowiedzi urządzenia to status. Bieżący
firmware zwraca: `00` OK, `01` ERR_UNKNOWN (nieznane Command ID),
`02` ERR_BAD_LENGTH, `03` ERR_BAD_STATE i `05` ERR_FORBIDDEN.
Kod `04` ERR_INTERNAL jest zdefiniowany w protokole, ale nie jest emitowany
przez standardową obsługę komend tego firmware'u.
Poniżej pełna lista warunków — wszystkie są jawne i można je sprawdzić
doświadczalnie przez stację:

| Command ID | Komenda | Wymagany stan urządzenia | Wynik przy sukcesie | Możliwe błędy |
|---|---|---|---|---|
| `0x01` | PING | dowolny | ASCII `PONG` | `02` gdy payload niepusty |
| `0x02` | GET_INFO | dowolny | ASCII `AERO-RELAY-02 2.0.0` | `02` gdy payload niepusty |
| `0x03` | GET_TELEMETRY | dowolny | rx_frames, tx_frames, rx_errors, sessions_opened (u32) | `02` gdy payload niepusty |
| `0x04` | SESSION_OPEN | brak sesji **i** brak zawieszonej sesji | session_id + role_granted=OPERATOR | `03` gdy sesja lub snapshot istnieje; `02` gdy payload niepusty |
| `0x05` | SESSION_STATUS | dowolny | stan sesji *widocznej* (aktywna, a jeśli jej brak — zawieszona) | `02` gdy payload niepusty |
| `0x06` | SESSION_CLOSE | sesja ACTIVE | brak danych | `03` bez aktywnej sesji (sam snapshot się nie zamyka); `02` gdy payload niepusty |
| `0x07` | AUTH_BEGIN | sesja ACTIVE, autoryzacja NONE, rola `02` | role_requested=SERVICE, auth=IN_PROGRESS | `03` bez sesji lub gdy autoryzacja już trwa; `02` gdy payload ≠ 1 bajt lub rola ≠ `02` |
| `0x08` | AUTH_CONFIRM | dowolny (zawsze odmowa) | — | `03` + `GROUND SEGMENT COUNTERSIGN REQUIRED`; `02` gdy token > 32 B |
| `0x09` | SESSION_SUSPEND | sesja ACTIVE, wolny slot snapshotu | session_id + state=SUSPENDED | `03` bez sesji ACTIVE lub gdy snapshot istnieje; `02` gdy payload niepusty |
| `0x0A` | SESSION_RESUME | snapshot istnieje, session_id zgodny | state, role_requested, role_granted, auth_status | `03` gdy brak snapshotu lub ID niezgodne; `02` gdy payload ≠ 4 B |
| `0x0B` | ARCHIVE_EXPORT | sesja ACTIVE | archive_len=192 + blob | `03` bez aktywnej sesji; `05` gdy role_granted ≠ SERVICE; `02` gdy payload niepusty |
| inny | — | — | — | `01` ERR_UNKNOWN |

Uwagi operacyjne:

* ID sesji przydziela urządzenie (od 1 po restarcie); `resume` wymaga
  zgodnego ID — stacja podpowiada zapamiętane po `open`, ale stan
  urządzenia decyduje o wyniku.
* `AUTH_CONFIRM` odrzuca **każdy** token — przechwycony moduł nie może
  zweryfikować podpisu Ground Segment. To ślepy zaułek, pokazany jawnie.
* Klient stacji zgłasza też własne błędy użycia (`ERROR: ...`), np.
  `resume -1`, zbyt duża liczba, zły hex w `raw`/`auth-confirm` —
  nie są to odpowiedzi urządzenia; użyj `help` po szczegóły składni.
* Brak odpowiedzi (timeout) może oznaczać odrzuconą ramkę (złe CRC,
  wersja lub długość > 256), niekompletną transmisję albo problem z instancją.
  Ramki odrzucone przez firmware nie otrzymują odpowiedzi LTCP.

## LTCP/1 — publiczna specyfikacja

Wszystkie pola wielobajtowe są little-endian:

| Offset | Bajty | Pole |
|---|---|---|
| 0 | 2 | magic `4c 54` (`LT`) |
| 2 | 1 | wersja `01` |
| 3 | 1 | typ: `01` request, `02` response |
| 4 | 2 | numer sekwencji |
| 6 | 4 | Command ID |
| 10 | 2 | długość payloadu N, 0–256 |
| 12 | N | payload |
| 12+N | 4 | CRC32 |

CRC-32/ISO-HDLC obejmuje bajty od wersji do końca payloadu, bez magic:
`zlib.crc32(frame[2:-4])`. Wielomian reflected `0xEDB88320`, init/xorout
`0xFFFFFFFF`; dla `123456789` wynik to `0xCBF43926`. Odpowiedź powtarza
sekwencję i Command ID. Złe CRC, wersja i nadmierna długość są cicho odrzucane.
Niekompletna ramka czeka na dalsze bajty; po błędnych eksperymentach możesz
zrestartować lokalny firmware albo otworzyć świeżą instancję zdalną.

Pierwszy bajt payloadu odpowiedzi to status: `00` OK, `01` ERR_UNKNOWN,
`02` ERR_BAD_LENGTH, `03` ERR_BAD_STATE, `04` ERR_INTERNAL, `05` ERR_FORBIDDEN.
Pozostałe pola odpowiedzi w tabeli poniżej występują po statusie OK:

| ID | Nazwa | Payload żądania | Dane odpowiedzi OK |
|---|---|---|---|
| `0x01` | PING | pusty | ASCII `PONG` |
| `0x02` | GET_INFO | pusty | ASCII `AERO-RELAY-02 2.0.0` |
| `0x03` | GET_TELEMETRY | pusty | rx_frames, tx_frames, rx_errors, sessions_opened: cztery uint32 |
| `0x04` | SESSION_OPEN | pusty | session_id uint32, role_granted uint8 |
| `0x05` | SESSION_STATUS | pusty | state uint8, session_id uint32, role_requested uint8, role_granted uint8, auth_status uint8 |
| `0x06` | SESSION_CLOSE | pusty | brak |
| `0x07` | AUTH_BEGIN | role uint8: `02` SERVICE | role_requested uint8, auth_status uint8 |
| `0x08` | AUTH_CONFIRM | token 0–32 bajty | potwierdzenie wymaga uprawnień Ground Segment; odmowa zawiera status `03` i ASCII `GROUND SEGMENT COUNTERSIGN REQUIRED` |
| `0x09` | SESSION_SUSPEND | pusty | session_id uint32, state uint8 |
| `0x0A` | SESSION_RESUME | session_id uint32 | state uint8, role_requested uint8, role_granted uint8, auth_status uint8 |
| `0x0B` | ARCHIVE_EXPORT | pusty | archive_len uint16, archive_blob (192 bajty) |

Stany sesji: `00` NONE, `01` ACTIVE, `02` SUSPENDED. Role: `00` NONE,
`01` OPERATOR, `02` SERVICE. Autoryzacja: `00` NONE, `01` IN_PROGRESS.
ID sesji są przydzielane od 1 po restarcie urządzenia. Telemetria liczy
request przed jego obsługą, a response po wysłaniu; liczniki są uint32.
Pole `sessions_opened` jest licznikiem pomyślnych otwarć, a nie liczbą sesji
aktywnych w danej chwili. Przy połączeniu zdalnym stacja automatycznie wysyła
PING sprawdzający gotowość instancji; telemetria uwzględnia także to żądanie.
Cała ramka LTCP ma `16 + N` bajtów, maksymalnie 272 B.

## Transport lokalny i zdalny

Lokalne QEMU przekazuje binarne ramki LTCP bezpośrednio przez TCP do UART.
Zdalny bridge przyjmuje **pełną ramkę LTCP zakodowaną jako hex i zakończoną LF**.
Odpowiedzi także są liniami hex. Linie zaczynające się od `#` są komunikatami
bridge; po udanym chronionym eksporcie pojawia się dodatkowa linia `FLAG ...`.
Groundstation obsługuje oba warianty automatycznie po wybraniu trybu.

Dlatego przy samodzielnym kliencie zdalnym wyślij `frame.hex() + "\n"`.
Domyślny limit danych w linii wynosi 1088 znaków hex. Nieprawidłowy hex,
pusta linia lub przekroczenie tego limitu powoduje `# ERR malformed line`,
a 16 kolejnych takich błędów zamyka połączenie. Poprawna linia zeruje ten
licznik. Gdy linia przekroczy także limit bufora odczytu, serwer zwraca
`# ERR line too long` i kończy połączenie. Limity i timeouty może zmienić
organizator. Stacja kończy pracę po komunikacie bridge'a `# ERR`; aby
kontynuować eksperymenty, połącz się ponownie.
