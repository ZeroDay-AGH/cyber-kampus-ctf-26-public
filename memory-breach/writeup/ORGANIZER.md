# AERO-03 — Final Orbit

**Zeroday CTF · Embedded Security · poziom Hard**

Dokumentacja dla organizatora: uruchomienie serwera, konfiguracja flagi
i przygotowanie paczki uczestnika. Wszystkie polecenia poniżej wykonuj
z głównego katalogu zadania. Instrukcja uczestnika znajduje się w
`challenge/README.md`.

## O zadaniu

Uczestnik analizuje firmware komputera sterującego satelity AERO-CORE-03
i ma uruchomić procedurę autodestrukcji chronioną podpisem Ed25519 Ground
Segment. Może pracować lokalnie w QEMU, debugować przez GDB i importować
firmware do Ghidry. Flagę w formacie `zeroday{...}` otrzymuje dopiero
na instancji organizatora.

Serwer to **bridge TCP** łączący stację naziemną z firmware'em w QEMU.
Każda sesja uczestnika dostaje osobną instancję urządzenia. Po wykonaniu
procedury autodestrukcji bridge wydaje flagę i zamyka połączenie.

## Układ katalogów

| Ścieżka | Zawartość |
|---|---|
| `src/` | Źródła firmware'u, gotowy `chall`, serwer bridge, Dockerfile i konfiguracja Docker Compose. |
| `challenge/` | Lokalna kopia materiałów uczestnika: firmware, stacja naziemna i instrukcja. |
| `release/memory-breach.zip` | Paczka do publikacji uczestnikom, tworzona przez skrypt pakujący. |
| `writeup/WRITEUP.md`, `writeup/solve.py` | Oficjalne rozwiązanie i referencyjny solver dla organizatora. |

## Uruchomienie części serwerowej

### 1. Przygotuj host

Wymagania do uruchomienia serwera z gotowym firmware'em:

* Docker z działającym demonem i poleceniem `docker compose`;
* `make`, jeśli korzystasz ze skrótów `bridge-up` i `bridge-down`;
* wolny port `7333/TCP`;
* dostęp do pobrania obrazu bazowego i pakietów podczas pierwszego buildu.

Python i QEMU są instalowane w obrazie kontenera. Do samego uruchomienia
serwera z dostarczonym `src/chall` nie potrzebujesz kompilatora ARM ani QEMU
na hoście. Python >= 3.10 na hoście przyda się do testu klientem.

### 2. Ustaw flagę

W pliku `src/flag.txt` wpisz własną flagę jako jedną niepustą linię.
Wymagany format to `zeroday{...}`; w nawiasach dozwolone są litery ASCII,
cyfry, `_` i `-`.

Plik jest montowany do kontenera jako `/run/secrets/flag` i musi być
czytelny dla użytkownika kontenera (UID `1000`). Brak pliku, niepoprawny
format lub zablokowana wartość przykładowa powodują błąd startu bridge'a.

### 3. Zbuduj obraz i uruchom serwer

```sh
make -C src bridge-up
```

To polecenie wykonuje `docker compose up -d --build` z konfiguracją
`src/docker-compose.yaml`. Buduje obraz, kopiuje do niego gotowy `src/chall`
i uruchamia usługę `bridge` w tle. Domyślnie port `7333` kontenera jest
publikowany na porcie `7333` hosta.

Bez `make` możesz wykonać równoważne polecenie:

```sh
docker compose -f src/docker-compose.yaml up -d --build
```

### 4. Sprawdź stan i logi

```sh
docker compose -f src/docker-compose.yaml ps
docker compose -f src/docker-compose.yaml logs --tail=100 bridge
```

W logach powinny pojawić się komunikaty `bridge: flaga OK` i
`bridge: nasluch na ...`. Kontener ma healthcheck sprawdzający banner TCP;
po jego wykonaniu `ps` powinno pokazać stan `healthy`.

Ten healthcheck potwierdza działanie bridge'a. QEMU jest uruchamiane dopiero
po odebraniu pierwszej linii danych klienta, więc działanie firmware'u
sprawdź osobno poleceniami z następnego kroku.

### 5. Przetestuj połączenie

Na hoście z Pythonem >= 3.10 uruchom stację w trybie zdalnym:

```sh
python3 challenge/groundstation.py --remote 127.0.0.1:7333 --eval 'ping; status; config'
```

Oczekiwany wynik to `PONG` oraz odpowiedzi `SYSTEM_STATUS` i
`READ_CONFIGURATION` ze statusem `0x00 (OK)`.

Sprawdź treść odpowiedzi. Sam kod wyjścia stacji z `--eval` nie potwierdza
powodzenia wszystkich poleceń; stacja może zakończyć się kodem `0` także
po wypisaniu błędu polecenia lub timeoutu.

Pełną ścieżkę rozwiązania i wydania flagi sprawdzisz referencyjnym solverem:

```sh
python3 writeup/solve.py --remote 127.0.0.1:7333
```

Przy poprawnym działaniu solver wypisze flagę skonfigurowaną w
`src/flag.txt`. Do obu testów zdalnych QEMU na komputerze klienta jest zbędne.

## Udostępnienie serwera uczestnikom

Udostępnij port `7333/TCP` hosta i ustaw publiczny adres w formacie
`HOST:PORT` w dwóch plikach:

* `src/groundstation/server_url.txt` — źródło adresu do paczki ZIP;
* `challenge/server_url.txt` — adres używany przez lokalną kopię stacji.

Przykład dla hosta `ctf.example.org` — zastąp tę nazwę własnym adresem:

```sh
printf '%s\n' 'ctf.example.org:7333' > src/groundstation/server_url.txt
cp src/groundstation/server_url.txt challenge/server_url.txt
```

Po otrzymaniu paczki uczestnik łączy się poleceniem `./run.sh --remote`.
Może też podać adres bezpośrednio: `./run.sh --remote HOST:PORT`.

Jeśli publikujesz inny port hosta, zmień lewą stronę mapowania
`7333:7333` w `src/docker-compose.yaml` i wpisz ten port do `server_url.txt`.
Prawa strona mapowania pozostaje portem bridge'a w kontenerze.

### Load balancer i limity na IP

Domyślnie jeden adres IP może mieć **4 połączenia TCP i 4 instancje QEMU**.
Starty QEMU są dodatkowo ograniczone na IP do 1/s, z dopuszczeniem krótkiej
serii 2 startów.

Jeśli load balancer lub proxy przekazuje połączenia ze swojego adresu IP,
backend widzi wszystkich uczestników za nim jako jeden adres. Wtedy powyższe
limity są wspólne dla tych uczestników i trzeba je podnieść. Przykład dla
domyślnych limitów globalnych:

```sh
MAX_CONNS_PER_IP=32 MAX_QEMUS_PER_IP=16 \
QEMU_START_RATE_PER_IP=2 QEMU_START_BURST_PER_IP=4 \
make -C src bridge-up
```

Przykład zrównuje limity na IP z globalnymi; globalne limity nadal obowiązują.
Jeśli zmieniasz limity globalne, dostosuj również te wartości. Ustawienia
możesz zapisać na stałe w `src/.env`, obok `docker-compose.yaml`, aby zachować
je przy kolejnych uruchomieniach. Limity dla rzeczywistych adresów uczestników
egzekwuj wtedy na load balancerze. Nie wymaga to zmiany kodu ani paczki zadania.

## Zatrzymanie i aktualizacja serwera

Zatrzymanie serwera i usunięcie kontenera:

```sh
make -C src bridge-down
```

Po zmianie flagi odtwórz kontener, aby ponownie zamontował plik i wczytał
nową wartość:

```sh
docker compose -f src/docker-compose.yaml up -d --force-recreate bridge
```

Po zmianie `src/chall`, kodu bridge'a lub Dockerfile'a ponownie wykonaj
`make -C src bridge-up`, aby przebudować obraz.

Parametry sesji i limity połączeń można ustawić przez zmienne środowiskowe
obsługiwane w `src/docker-compose.yaml`. Zmiany konfiguracji zastosuj przez
ponowne wykonanie `make -C src bridge-up`.

## Przygotowanie paczki uczestnika

Paczka zawiera `chall`, `groundstation.py`, `run.sh`, `server_url.txt`,
`README.md` oraz `MANIFEST.sha256`. Publikuj uczestnikom plik
`release/memory-breach.zip`.

Skrypt pakujący pobiera instrukcję uczestnika z `challenge/README.md`,
stację, skrypt startowy i adres z `src/groundstation/`, a firmware ze
`src/build/chall`. Obraz serwera używa natomiast `src/chall`.

Po ustawieniu adresu serwera przygotuj wydanie z gotowego `src/chall`.
Poniższe polecenia wybierają binarkę serwera jako firmware wydania
i synchronizują jej kopie przed pakowaniem:

```sh
mkdir -p src/build
cp src/chall src/build/chall
cp src/chall challenge/chall
python3 src/tools/build_release.py
python3 src/tools/verify_release.py
```

Weryfikator sprawdza zawartość ZIP-a, sumy kontrolne, zgodność spakowanego
firmware'u z `src/build/chall` i pliki uczestnika. Zgodność z firmware'em
serwera zapewnia powyższa synchronizacja z `src/chall`.

Skrypt tworzy plik `release/memory-breach.zip`. Istniejący plik
`release/aero-03.zip` nie jest przez niego aktualizowany. Po zmianie
instrukcji, adresu lub klienta ponownie wygeneruj paczkę przed publikacją.

Dodatkowy test lokalny z QEMU uruchomisz przez
`python3 src/tools/verify_release.py --e2e`. Test sprawdza podstawowe komendy
i rozwiązanie na lokalnym firmware'ze; wydanie flagi przez serwer sprawdza
osobny test zdalny solverem opisany wyżej.

## Przebudowanie firmware'u

Jeśli zmieniasz źródła firmware'u, potrzebujesz `make`, Pythona >= 3.10
i toolchaina `arm-none-eabi-` na hoście (GCC oraz `objdump`, `strip`, `size`).
Pełne przebudowanie i utworzenie paczki:

```sh
make -C src clean
make -C src dist
```

`clean` usuwa lokalne artefakty z `src/build/`. Pełny rebuild zapewnia
uwzględnienie zmian nagłówków i ponowne utworzenie katalogów artefaktów;
Makefile nie śledzi automatycznie zależności od nagłówków.

Cel `dist` kompiluje firmware, aktualizuje `src/chall` i `challenge/chall`
oraz tworzy `release/memory-breach.zip`. Po zmianie firmware'u przebuduj
też obraz serwera poleceniem `make -C src bridge-up`, aby uczestnicy i serwer
korzystali z tej samej binarki. Zmiana układu kodu może wymagać aktualizacji
adresów i offsetów zarówno w `writeup/solve.py`, jak i w teście
`src/tools/verify_release.py --e2e`. Szczegóły rozwiązania opisano
w `writeup/WRITEUP.md`.

## Klucz autoryzacji SCUTTLE

Firmware zawiera publiczny klucz Ed25519 Ground Segment w
`src/firmware/ed25519/gs_release_key.h`. Klucz prywatny wydania nie jest
dostarczany i nie jest potrzebny do prowadzenia zadania. Przy zwykłym
buildzie zachowaj istniejący klucz publiczny.

Publikacja poprawnej pary nonce i podpisu dla klucza wydania pozwoliłaby
uruchomić autodestrukcję bez wykorzystania podatności. Oficjalne rozwiązanie
i solver znajdują się w `writeup/` i są materiałami dla organizatora.
