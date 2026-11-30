# AERO-02 — Broken Trust

**Zeroday CTF · Embedded Security · Medium — dokumentacja organizatora**

Uczestnik analizuje firmware modułu AERO-RELAY-02 i ma wykonać chroniony
Blackbox Archive Export. Wszystkie komendy urządzenia są jawne; zadanie
polega na zrozumieniu logiki sesji i autoryzacji. Lokalnie dostępne jest
archiwum treningowe, a flagę `zeroday{...}` wydaje instancja organizatora.

Instrukcja uczestnika: [challenge/README.md](challenge/README.md).
Oficjalne rozwiązanie i solver: [writeup/README.md](writeup/README.md)
i [writeup/solve.py](writeup/solve.py).

Wszystkie polecenia poniżej wykonuj z głównego katalogu `02-broken-trust`.

## Układ plików i sposób działania

| Ścieżka | Rola |
|---|---|
| `challenge/` | Dokładnie cztery pliki uczestnika: `chall`, `groundstation.py`, `run.sh`, `README.md`. |
| `src/chall` | Gotowy firmware kopiowany do obrazu serwera. |
| `src/firmware/`, `src/chall.c` | Źródła firmware'u ARM Cortex-M3. |
| `src/groundstation/` | Źródła klienta i lokalnego skryptu startowego; build kopiuje je do `challenge/`. |
| `src/bridge/app/` | Serwer TCP: osobne QEMU dla każdego połączenia i wydanie flagi po udanym eksporcie. |
| `src/Dockerfile`, `src/docker-compose.yaml`, `src/.dockerignore` | Obraz, konfiguracja uruchomienia i ograniczenie kontekstu budowania. |
| `src/flag.txt` | Prywatna flaga organizatora, montowana do kontenera. |
| `release/broken-trust.zip` | Publiczna paczka tworzona przez skrypt pakujący. |

Domyślny lokalny UART QEMU działa na `127.0.0.1:7331` i przenosi binarne
ramki LTCP. Serwer zawodów nasłuchuje na porcie `7332` i przenosi ramki jako
linie hex. Stacja wybiera transport lokalny domyślnie, a zdalny przez
`--remote HOST:PORT`.

Każde połączenie z bridge'em ma świeżą instancję firmware'u. Serwer wysyła
jedną linię `FLAG ...` w danym połączeniu po pierwszym udanym eksporcie.
Archiwum w odpowiedzi LTCP ma 192 B i nie zawiera flagi.

## Uruchomienie serwera

### 1. Przygotuj narzędzia i flagę

`make -C src bridge-up` najpierw buduje firmware. Ten sposób wymaga `make`,
Pythona >= 3.10, toolchaina `arm-none-eabi-gcc` z binutils oraz Dockera
z poleceniem `docker compose`. Na Ubuntu/Debianie toolchain dostarczają
pakiety `gcc-arm-none-eabi` i `binutils-arm-none-eabi`.

QEMU jest instalowane w obrazie kontenera. Hostowe `qemu-system-arm`
z maszyną `mps2-an385` jest potrzebne do lokalnego uruchomienia i audytu ZIP-a.

W `src/flag.txt` ustaw jedną flagę w formacie `zeroday{...}`. Treść w nawiasach
może zawierać litery ASCII, cyfry, `_` i `-`. Plik może kończyć się jednym
LF lub CRLF; cały plik ma najwyżej 512 B. Brak pliku, zły format lub jedna
z odrzucanych wartości przykładowych blokują start serwera.

Plik musi być czytelny dla użytkownika kontenera `1000:1000`; jest montowany
jako `/run/secrets/flag`, tylko do odczytu.

### 2. Zbuduj i uruchom

Poniższe przykłady używają nazwy projektu Compose `aero02`, aby uruchamianie
kilku zadań z konfiguracją w katalogach `src/` nie łączyło ich w jeden projekt.
Używaj tej samej nazwy przy starcie, sprawdzaniu stanu i zatrzymaniu.

```sh
mkdir -p dev/artifacts
COMPOSE_PROJECT_NAME=aero02 make -C src bridge-up
```

Jeśli masz już gotowy `src/chall`, możesz uruchomić serwer bez kompilowania
firmware'u na hoście:

```sh
docker compose -p aero02 -f src/docker-compose.yaml up -d --build
```

Ta druga komenda buduje obraz Dockera, kopiując istniejący `src/chall`.
Archiwum organizatora nie zawiera `src/chall` ani `src/build/`, więc po jego
rozpakowaniu najpierw wykonaj build lub użyj `make -C src bridge-up`.

### 3. Sprawdź stan i logi

```sh
docker compose -p aero02 -f src/docker-compose.yaml ps
docker compose -p aero02 -f src/docker-compose.yaml logs --tail=100 aero02
```

Oczekiwany komunikat to `AERO-02 bridge listening on 0.0.0.0:7332`.
Healthcheck sprawdza banner TCP bridge'a. Działanie firmware'u sprawdź
klientem z następnego kroku.

### 4. Przetestuj klienta i solver

```sh
python3 challenge/groundstation.py --remote 127.0.0.1:7332 --eval 'ping; info; status'
```

Oczekuj `PONG`, identyfikacji `AERO-RELAY-02 2.0.0` i początkowego stanu
sesji `NONE`. Sprawdzaj treść odpowiedzi; sam kod wyjścia klienta nie
potwierdza powodzenia wszystkich poleceń z `--eval`.

Pełny test wydania flagi:

```sh
python3 writeup/solve.py --remote 127.0.0.1:7332
```

Solver powinien potwierdzić eksport archiwum i odebranie flagi z bridge'a.
Każde uruchomienie klienta lub solvera tworzy nowe połączenie i świeży stan.

### 5. Zatrzymaj lub zaktualizuj serwer

```sh
COMPOSE_PROJECT_NAME=aero02 make -C src bridge-down
```

Po zmianie flagi odtwórz kontener, aby ponownie zamontował i wczytał plik:

```sh
docker compose -p aero02 -f src/docker-compose.yaml up -d --force-recreate
```

Po zmianie kodu bridge'a, Dockerfile'a lub `src/chall` ponownie uruchom
`docker compose -p aero02 -f src/docker-compose.yaml up -d --build`.
Po zmianie źródeł firmware'u użyj `COMPOSE_PROJECT_NAME=aero02 make -C src bridge-up`,
aby wcześniej odtworzyć binarkę.

## Adres serwera, port i konfiguracja

Przekaż uczestnikom publiczny adres w formacie `HOST:PORT`, np.
`ctf.example.org:7332`. W paczce nie ma `server_url.txt`; uczestnik podaje
adres bezpośrednio:

```sh
python3 challenge/groundstation.py --remote ctf.example.org:7332
```

Udostępnij na hoście wybrany port TCP. Przykład z innym portem hosta i plikiem
flagi — zastąp ścieżkę własną, istniejącą ścieżką absolutną:

```sh
FLAG_FILE=/bezpieczna/sciezka/flag.txt BRIDGE_PORT=17332 docker compose -p aero02 -f src/docker-compose.yaml up -d --build
```

W Compose `BRIDGE_PORT` zmienia port publikowany na hoście; port w kontenerze
pozostaje `7332`. `BIND_HOST` wybiera adres publikacji, domyślnie `0.0.0.0`.
Ścieżki względne `FLAG_FILE` są liczone względem `src/`; domyślna to `./flag.txt`.
Własne wartości podawaj przy kolejnych wywołaniach albo zapisz je w `src/.env`.
Nie wpisuj samej flagi do `.env` — `FLAG_FILE` wskazuje ścieżkę pliku.

Domyślne parametry sesji to `MAX_SESSIONS=16`, `IDLE_TIMEOUT=180`
i `HARD_TIMEOUT=900`. Timeouty są podane w sekundach. Ustawienia dostępne
w Compose są wymienione w `src/docker-compose.yaml`.

## Bridge bez Dockera

Wymagane są Python >= 3.10, lokalne QEMU i gotowy `src/chall`.
Z głównego katalogu wykonaj:

```sh
(
  cd src
  FLAG_FILE="$PWD/flag.txt" FIRMWARE="$PWD/chall" BRIDGE_HOST=127.0.0.1 BRIDGE_PORT=7332 python3 -m bridge.app.main
)
```

Proces pozostaje w terminalu; zatrzymasz go przez Ctrl+C. Przy bezpośrednim
uruchomieniu `BRIDGE_PORT` jest portem samego procesu. Bez nadpisania ścieżek
bridge szuka flagi i firmware'u w ścieżkach kontenera, dlatego powyższe
`FLAG_FILE` i `FIRMWARE` są potrzebne przy uruchomieniu na hoście.

## Budowanie i dystrybucja

Przebudowanie firmware'u i publicznych kopii klienta:

```sh
mkdir -p dev/artifacts
make -C src build
```

Build aktualizuje `src/build/chall`, `src/chall`, `challenge/chall` oraz
klienta i `run.sh` w `challenge/`. Edytuj klienta w `src/groundstation/`,
ponieważ kolejny build nadpisze jego kopię uczestnika.

Przygotowanie ZIP-a i jego pełny audyt:

```sh
make -C src dist
make -C src dist-check
```

`dist` buduje firmware i pakuje dokładnie cztery pliki z `challenge/`.
Skrypt odrzuca każdy dodatkowy plik lub katalog w `challenge/`, także
`README_FIX.md` i `__pycache__/`. Instrukcję do publikacji zapisz jako
`challenge/README.md`, a wersje robocze trzymaj poza tym katalogiem.
Audyt wymaga poprawnej `src/flag.txt`, ale nie dodaje jej do publicznej paczki.

`dist-check` uruchamia rozpakowaną paczkę w lokalnym QEMU, następnie jej
klienta przeciw lokalnemu bridge'owi i sprawdza eksport, flagę oraz sprzątanie.
Wymaga QEMU, możliwości tworzenia socketów lokalnych i narzędzia `pgrep`
(z pakietu `procps` na Ubuntu/Debianie).

Prywatne archiwum organizatora utworzysz po wygenerowaniu publicznego ZIP-a:

```sh
python3 src/tools/make_organizer_package.py
```

Wynik to `release/broken-trust-organizer.tar.gz`. Zawiera źródła, flagę,
rozwiązanie i publiczny ZIP. Skrypt uwzględnia główny `README.md` oraz
`challenge/README.md`; przed pakowaniem zapisz poprawione wersje pod tymi
nazwami. Uczestnikom publikuj `release/broken-trust.zip`.

Pełne cele `test`, `e2e`, `test-docker`, `standalone-check` i
`organizer-package` wymagają drzewa deweloperskiego `dev/tests/`, którego
nie ma w dostarczonym katalogu. Bezpośredni skrypt pakowania organizatora
z poprzedniego przykładu działa bez tego drzewa.
