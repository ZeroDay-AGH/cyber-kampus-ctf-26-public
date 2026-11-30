# AERO-02 — Broken Trust
## Write-up organizatora

**Cel dokumentu:** wyjaśnić proces rozwiązania zadania CTF — od pierwszych eksperymentów z urządzeniem, przez analizę firmware'u, aż do identyfikacji podatności i uzyskania flagi.

---

# CZĘŚĆ 1/5 — Zrozumienie zadania

## 1. Co właściwie mamy zrobić?

Otrzymujemy firmware modułu komunikacyjnego AERO-RELAY-02.

Firmware działa na emulowanym mikrokontrolerze ARM Cortex-M3. Możemy analizować jego kod maszynowy oraz komunikować się z urządzeniem za pomocą programu Groundstation.

Urządzenie obsługuje między innymi operacje:

- Otwieranie i zamykanie sesji.
- Rozpoczynanie i potwierdzanie autoryzacji.
- Zawieszanie i wznawianie sesji.
- Odczytywanie stanu sesji.
- Eksportowanie chronionego archiwum.

Naszym celem jest wykonanie operacji `ARCHIVE_EXPORT`.

Problem polega na tym, że **eksport wymaga uprawnień SERVICE**, których standardowo nie posiadamy.

Musimy znaleźć sposób na uzyskanie tych uprawnień.

Nie szukamy flagi ukrytej w firmware. Flaga zostanie przyznana przez serwer organizatora, kiedy urządzenie poprawnie wykona chroniony eksport.

## 2. Jak działa autoryzacja?

Moduł rozróżnia dwa poziomy uprawnień:

| Rola | Wartość | Znaczenie |
|---|---|---|
| OPERATOR | `0x01` | Standardowe uprawnienia |
| SERVICE | `0x02` | Uprawnienia serwisowe, pozwalające eksportować archiwum |

Każda nowa sesja otrzymuje rolę OPERATOR.

Podwyższenie uprawnień powinno wymagać dwóch operacji:

**Pierwszy etap — zgłoszenie żądania:**

```text
AUTH_BEGIN(SERVICE)
```

Urządzenie rejestruje prośbę o przyznanie roli SERVICE.

**Drugi etap — potwierdzenie autoryzacji:**

```text
AUTH_CONFIRM(...)
```

Dopiero poprawne potwierdzenie powinno pozwolić na przyznanie uprawnień.

Jednak w tym module `AUTH_CONFIRM` zawsze odmawia.

Zwracany komunikat brzmi:

```text
GROUND SEGMENT COUNTERSIGN REQUIRED
```

Oznacza to, że urządzenie nie ma możliwości samodzielnego zatwierdzenia autoryzacji SERVICE.

W normalnych warunkach uzyskanie tej roli jest więc niemożliwe.

## 3. Kluczowe rozróżnienie: rola żądana i przyznana

Firmware przechowuje dwa niezależne pola:

```c
role_requested
role_granted
```

Ich znaczenie jest zasadniczo różne.

`role_requested` oznacza rolę, o którą wystąpił użytkownik.

`role_granted` oznacza rolę rzeczywiście przyznaną użytkownikowi.

Przykładowo, po rozpoczęciu autoryzacji SERVICE stan sesji powinien wyglądać następująco:

```text
role_requested = SERVICE
role_granted   = OPERATOR
auth_status    = IN_PROGRESS
```

Użytkownik poprosił o wyższe uprawnienia, ale nadal ma wyłącznie rolę OPERATOR.

**Samo żądanie SERVICE nie może oznaczać przyznania SERVICE.**

To podstawowa zasada bezpieczeństwa tej maszyny stanów.

## 4. Pierwszy eksperyment

Uruchamiamy Groundstation i otwieramy sesję.

```text
aero> open
```

Urządzenie przydziela identyfikator sesji.

Przykładowo:

```text
session_id = 1
```

Sprawdzamy stan:

```text
aero> status
```

Istotne wartości:

```text
state          = ACTIVE
role_requested = NONE
role_granted   = OPERATOR
auth_status    = NONE
```

Próbujemy wykonać eksport:

```text
aero> export
```

Otrzymujemy odmowę:

```text
ERR_FORBIDDEN
```

To zachowanie prawidłowe.

## 5. Drugi eksperyment

Rozpoczynamy autoryzację SERVICE:

```text
aero> auth-begin service
```

Ponownie odczytujemy stan:

```text
aero> status
```

Otrzymujemy:

```text
role_requested = SERVICE
role_granted   = OPERATOR
auth_status    = IN_PROGRESS
```

Teraz ponawiamy eksport:

```text
aero> export
```

Ponownie otrzymujemy:

```text
ERR_FORBIDDEN
```

Wniosek jest prosty: samo rozpoczęcie autoryzacji nie wystarcza.

Co więcej, potwierdzenie autoryzacji jest niedostępne.

Musimy poszukać innej drogi.

---

# CZĘŚĆ 2/5 — Odkrycie nieprawidłowego zachowania

## 6. Zawieszanie i wznawianie sesji

W dokumentacji Groundstation znajdujemy dwie interesujące operacje:

```text
SESSION_SUSPEND
SESSION_RESUME
```

Pierwsza zawiesza aktualną sesję.

Druga pozwala ją wznowić, podając jej identyfikator.

Takie mechanizmy są używane w urządzeniach, które muszą zachowywać stan między operacjami.

Istotne pytanie brzmi:

**Co dzieje się z procesem autoryzacji, kiedy zawiesimy sesję w trakcie jego wykonywania?**

Prawidłowa implementacja powinna zachować informacje o sesji, ale nie może przy okazji zmienić jej uprawnień.

Sprawdzimy to eksperymentalnie.

## 7. Trzeci eksperyment

Otwieramy nową sesję:

```text
aero> open
```

Zapisujemy jej identyfikator.

Rozpoczynamy autoryzację SERVICE:

```text
aero> auth-begin service
```

Stan powinien wyglądać następująco:

```text
state          = ACTIVE
role_requested = SERVICE
role_granted   = OPERATOR
auth_status    = IN_PROGRESS
```

Następnie zawieszamy sesję:

```text
aero> suspend
```

Po zawieszeniu wznawiamy ją, używając zapisanego identyfikatora:

```text
aero> resume 1
```

W tym przykładzie identyfikator wynosi `1`. W rzeczywistym rozwiązaniu należy używać wartości zwróconej przez urządzenie.

Odczytujemy stan sesji:

```text
aero> status
```

I otrzymujemy coś nieoczekiwanego:

```text
state          = ACTIVE
role_requested = SERVICE
role_granted   = SERVICE
auth_status    = IN_PROGRESS
```

**Uprawnienia zostały podwyższone, chociaż autoryzacja nigdy nie została zatwierdzona.**

Właśnie odkryliśmy nieprawidłowe zachowanie.

## 8. Co właściwie się wydarzyło?

Porównajmy stan sesji przed i po jej wznowieniu.

| Pole | Przed zawieszeniem | Po wznowieniu |
|---|---|---|
| state | ACTIVE | ACTIVE |
| role_requested | SERVICE | SERVICE |
| role_granted | OPERATOR | **SERVICE** |
| auth_status | IN_PROGRESS | IN_PROGRESS |

Zmieniło się tylko jedno istotne pole:

```text
role_granted
```

Przed zawieszeniem:

```text
role_granted = OPERATOR
```

Po wznowieniu:

```text
role_granted = SERVICE
```

Nie wykonaliśmy żadnej operacji zatwierdzającej autoryzację.

Nie dostarczyliśmy klucza.

Nie otrzymaliśmy potwierdzenia od Ground Segment.

Mimo tego urządzenie uznało, że posiadamy rolę SERVICE.

Możemy więc sformułować hipotezę:

> Funkcja odpowiedzialna za wznawianie sesji nieprawidłowo odtwarza informacje o uprawnieniach.

## 9. Weryfikacja hipotezy

Spróbujmy teraz wykonać chronioną operację:

```text
aero> export
```

Tym razem eksport zostaje zaakceptowany.

Urządzenie zwraca archiwum o rozmiarze 192 bajtów.

To potwierdza, że nie jest to wyłącznie problem prezentacji stanu przez `SESSION_STATUS`.

Podwyższona rola jest rzeczywiście wykorzystywana przez mechanizm kontroli dostępu.

## 10. Przebieg całej operacji

```mermaid
flowchart TD
    A["SESSION_OPEN<br/>granted = OPERATOR"]
    B["AUTH_BEGIN SERVICE<br/>requested = SERVICE<br/>granted = OPERATOR"]
    C["SESSION_SUSPEND<br/>Zapis stanu sesji"]
    D["SESSION_RESUME<br/>Odtworzenie stanu"]
    E["granted = SERVICE<br/>auth = IN_PROGRESS"]
    F["ARCHIVE_EXPORT<br/>SUKCES"]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F

    style E fill:#ffcccc,stroke:#cc0000,color:#000
    style F fill:#ccffcc,stroke:#008800,color:#000
```

Wniosek:

**Podatność występuje podczas wznawiania sesji, której proces autoryzacji nie został zakończony.**

Wiemy już, jak wywołać błąd.

Nie wiemy jeszcze, dlaczego dokładnie powstaje.

Aby to ustalić, musimy przeanalizować firmware.

---

# CZĘŚĆ 3/5 — Reverse engineering firmware'u w Ghidrze

## 11. Przygotowanie analizy

Otwieramy plik:

```text
challenge/chall
```

Jest to plik ELF przeznaczony dla:

```text
Architecture: ARM Cortex-M3
Instruction set: Thumb
Endianness: Little-endian
Load address: 0x00000000
```

Firmware nie zawiera użytecznych symboli debugowych.

Nie zobaczymy więc automatycznie wszystkich nazw funkcji takich jak:

```c
session_open()
session_resume()
session_export_allowed()
```

Musimy odtworzyć ich znaczenie na podstawie kodu maszynowego.

Adresy przedstawione poniżej pochodzą z pierwotnego write-upu i dotyczą konkretnej wersji binarki.

## 12. Odnalezienie obsługi komend

Wiemy z dokumentacji, że moduł obsługuje 11 komend.

Każda komenda musi zostać przetworzona przez odpowiedni fragment firmware'u.

Możemy więc szukać mechanizmu, który:

1. Odbiera ramkę protokołu.
2. Odczytuje identyfikator komendy.
3. Znajduje funkcję obsługującą tę komendę.
4. Wywołuje odpowiednią funkcję.

W analizowanej binarce mechanizm ten znajduje się w okolicy:

```text
0x0000090c
```

Jest to dispatcher komend.

Korzysta z tablicy znajdującej się pod adresem:

```text
0x00000984
```

Tablica zawiera 11 wpisów.

Każdy wpis składa się z dwóch 32-bitowych wartości:

```c
struct CommandEntry {
    uint32_t command_id;
    uint32_t handler_address;
};
```

Dzięki temu możemy zidentyfikować funkcje obsługujące konkretne komendy, nawet jeśli firmware nie posiada symboli.

W szczególności interesują nas:

```text
ARCHIVE_EXPORT
SESSION_RESUME
SESSION_SUSPEND
AUTH_BEGIN
```

## 13. Odnalezienie obsługi eksportu

Komenda `ARCHIVE_EXPORT` posiada identyfikator:

```text
0x0B
```

Jej handler znajduje się pod adresem:

```text
0x00000654
```

Analizując przepływ sterowania, odnajdujemy funkcję sprawdzającą uprawnienia.

W pierwotnym write-upie została zidentyfikowana jako:

```c
session_export_allowed()
```

Adres:

```text
0x0000052c
```

Funkcja sprawdza dwa warunki:

- Czy sesja jest aktywna.
- Czy przyznana rola ma wartość SERVICE.

Odpowiedni fragment kodu:

```asm
0x52e: ldrb r3, [r3, #0]
0x530: cmp  r3, #1

...

0x536: ldrb r3, [r3, #9]
0x538: cmp  r3, #2

0x53c: movne r0, #5
0x53e: moveq r0, #0
```

Pierwsze porównanie dotyczy stanu sesji:

```asm
cmp r3, #1
```

Wartość `1` odpowiada stanowi ACTIVE.

Drugie porównanie dotyczy roli:

```asm
cmp r3, #2
```

Wartość `2` odpowiada SERVICE.

W uproszczeniu logika funkcji wygląda następująco:

```c
int session_export_allowed(void)
{
    if (session.state != ACTIVE)
        return ERROR;

    if (session.role_granted != SERVICE)
        return ERR_FORBIDDEN;

    return OK;
}
```

Zwróćmy uwagę na bardzo ważny szczegół.

**Funkcja nie sprawdza, czy autoryzacja SERVICE została pomyślnie zakończona.**

Weryfikuje wyłącznie bieżącą wartość pola `role_granted`.

Jeśli pole to zostanie ustawione na SERVICE, eksport będzie dozwolony.

Musimy więc znaleźć kod, który modyfikuje tę wartość.

## 14. Rekonstrukcja struktury sesji

W analizie firmware'u odnajdujemy dwie struktury danych:

```text
g_session
g_snap
```

Pierwsza przechowuje aktywną sesję.

Druga przechowuje jej snapshot, wykorzystywany podczas zawieszania i wznawiania.

Adresy:

```text
g_session = 0x20000448
g_snap    = 0x2000043c
```

Obie struktury mają po 12 bajtów.

Z odczytów, zapisów oraz zachowania komendy `SESSION_STATUS` możemy zrekonstruować ich najważniejsze pola.

| Offset | Pole | Znaczenie |
|---|---|---|
| `+0` | state | Stan sesji |
| `+4` | id | Identyfikator sesji |
| `+8` | role_requested | Żądana rola |
| `+9` | role_granted | Przyznana rola |
| `+10` | auth_status | Stan autoryzacji |

Identyfikator sesji zajmuje cztery bajty (`+4..+7`). Pozostałe niewymienione bajty nie zostały jednoznacznie opisane w materiale źródłowym.

Możemy przedstawić znane elementy struktury jako:

```c
struct Session {
    uint8_t  state;
    uint8_t  reserved[3];
    uint32_t id;
    uint8_t  role_requested;
    uint8_t  role_granted;
    uint8_t  auth_status;
    uint8_t  reserved2;
};
```

Nazwy pól `reserved` i `reserved2` są tutaj wyłącznie oznaczeniem nieustalonej zawartości, a nie potwierdzeniem jej przeznaczenia.

Teraz znamy najważniejszy szczegół:

```text
role_requested znajduje się pod offsetem +8
role_granted znajduje się pod offsetem +9
```

Możemy wykorzystać to do odnalezienia instrukcji, które zapisują nową wartość do `role_granted`.

---

# CZĘŚĆ 4/5 — Identyfikacja podatności w kodzie ARM

## 15. Analiza SESSION_RESUME

Wracamy do komendy `SESSION_RESUME`.

Jej obsługa prowadzi do funkcji znajdującej się pod adresem:

```text
0x000004e4
```

Funkcja ta odpowiada za przywrócenie wcześniej zawieszonej sesji.

Na początku sprawdza, czy snapshot znajduje się w stanie SUSPENDED.

Fragment kodu:

```asm
0x4e4: ldr  r3, [pc, #60]
0x4e6: ldrb r3, [r3, #0]
0x4e8: cmp  r3, #2
```

Wartość `2` odpowiada stanowi SUSPENDED.

Funkcja sprawdza również identyfikator sesji.

Po spełnieniu warunków rozpoczyna przywracanie snapshotu.

## 16. Kopiowanie stanu sesji

Istotne instrukcje:

```asm
0x4fe: ldmia.w r3, {r0,r1,r2}
0x502: stmia.w r4, {r0,r1,r2}
```

Pierwsza instrukcja pobiera trzy 32-bitowe słowa z pamięci.

Druga zapisuje je pod nowym adresem.

W rezultacie kopiowane jest:

```text
3 × 4 bajty = 12 bajtów
```

Czyli cała struktura sesji.

Logicznie odpowiada to operacji:

```c
g_session = g_snap;
```

Następnie firmware zmienia stan sesji na ACTIVE.

```asm
0x506: movs r2, #1
0x508: strb r2, [r4, #0]
```

To zachowanie jest prawidłowe.

Wznawiana sesja powinna ponownie stać się aktywna.

Na tym etapie firmware posiada już komplet danych ze snapshotu, w tym poprzednio przyznaną rolę.

Jednak funkcja wykonuje jeszcze dwie instrukcje.

## 17. Instrukcje odpowiedzialne za podatność

Najważniejszy fragment całego firmware'u:

```asm
0x50a: ldrb r2, [r3, #8]
0x50c: strb r2, [r4, #9]
```

Przeanalizujmy go.

Pierwsza instrukcja:

```asm
ldrb r2, [r3, #8]
```

Odczytuje jeden bajt z adresu wskazywanego przez `r3`, powiększonego o 8.

Rejestr `r3` wskazuje na snapshot sesji.

Wiemy już, że offset `+8` oznacza:

```c
role_requested
```

Instrukcja pobiera zatem żądaną rolę.

Druga instrukcja:

```asm
strb r2, [r4, #9]
```

Zapisuje pobraną wartość pod adresem wskazywanym przez `r4`, powiększonym o 9.

Rejestr `r4` wskazuje na aktywną sesję.

Offset `+9` oznacza:

```c
role_granted
```

Instrukcja zapisuje więc żądaną rolę jako rolę przyznaną.

Te dwie instrukcje odpowiadają operacji:

```c
g_session.role_granted = g_snap.role_requested;
```

**To jest podatność.**

## 18. Dlaczego ten kod jest błędny?

Załóżmy, że przed zawieszeniem sesji jej stan wygląda następująco:

```text
role_requested = SERVICE
role_granted   = OPERATOR
auth_status    = IN_PROGRESS
```

Funkcja `SESSION_SUSPEND` zapisuje te informacje w snapshocie.

Podczas wznawiania `SESSION_RESUME` najpierw odtwarza prawidłowe wartości:

```text
role_requested = SERVICE
role_granted   = OPERATOR
auth_status    = IN_PROGRESS
```

Jednak następnie wykonuje:

```c
g_session.role_granted = g_snap.role_requested;
```

Po tej operacji otrzymujemy:

```text
role_requested = SERVICE
role_granted   = SERVICE
auth_status    = IN_PROGRESS
```

Rola SERVICE zostaje przyznana bez potwierdzenia autoryzacji.

To klasyczny błąd logiczny związany z niewłaściwym odtworzeniem stanu uprawnień.

Nie wymaga przepełnienia bufora.

Nie wymaga modyfikacji pamięci przez atakującego.

Nie wymaga znajomości kluczy kryptograficznych.

Program sam wykonuje nieprawidłowe przypisanie.

## 19. Jak powinno wyglądać poprawne zachowanie?

Przywrócenie sesji nie powinno podwyższać jej uprawnień.

Jeżeli snapshot przechowuje:

```text
role_granted = OPERATOR
```

To po wznowieniu sesji przyznana rola nadal powinna wynosić OPERATOR.

W analizowanej implementacji skopiowanie całej struktury sesji już przywraca prawidłową wartość `role_granted`.

Dodatkowe instrukcje pod adresami:

```text
0x50a
0x50c
```

nie powinny nadpisywać przyznanej roli wartością roli żądanej.

W uproszczonej poprawionej implementacji wystarczyłoby zachować rolę pochodzącą ze snapshotu.

Oczywiście poprawny projekt powinien dodatkowo określać, czy proces autoryzacji może pozostać aktywny po wznowieniu sesji.

## 20. Potwierdzenie przyczyny

Mamy już dwa niezależne elementy:

**Pierwszy: funkcja `SESSION_RESUME` nieprawidłowo zmienia rolę.**

```c
role_granted = role_requested;
```

**Drugi: funkcja odpowiedzialna za eksport sprawdza przyznaną rolę.**

```c
if (role_granted == SERVICE)
    allow_export();
```

Połączenie tych dwóch zachowań wyjaśnia obserwowany rezultat.

Wystarczy rozpocząć autoryzację SERVICE, a następnie zawiesić i wznowić sesję.

Firmware sam ustawi:

```text
role_granted = SERVICE
```

Kontrola dostępu do archiwum zaakceptuje tę wartość.

W ten sposób dochodzi do eskalacji uprawnień.

---

# CZĘŚĆ 5/5 — Rozwiązanie, flaga i wnioski

## 21. Pełna sekwencja rozwiązania

Znamy już mechanizm podatności.

Możemy więc przedstawić minimalną sekwencję wykorzystania błędu.

Wszystkie operacje wykonujemy w ramach jednej instancji urządzenia.

### Krok 1. Otwieramy sesję

```text
aero> open
```

Zapisujemy otrzymany identyfikator.

Nowa sesja ma rolę OPERATOR.

### Krok 2. Rozpoczynamy autoryzację SERVICE

```text
aero> auth-begin service
```

Powoduje to ustawienie:

```text
role_requested = SERVICE
auth_status    = IN_PROGRESS
```

Rola przyznana pozostaje OPERATOR.

### Krok 3. Zawieszamy sesję

```text
aero> suspend
```

Firmware zapisuje snapshot zawierający niedokończoną autoryzację.

### Krok 4. Wznawiamy sesję

```text
aero> resume 1
```

Zamiast `1` należy użyć identyfikatora otrzymanego podczas otwierania sesji.

Podczas przywracania snapshotu wykonywane jest błędne przypisanie:

```c
role_granted = role_requested;
```

### Krok 5. Sprawdzamy uprawnienia

```text
aero> status
```

Oczekiwany stan:

```text
state          = ACTIVE
role_requested = SERVICE
role_granted   = SERVICE
auth_status    = IN_PROGRESS
```

Mamy uprawnienia SERVICE pomimo niezakończonej autoryzacji.

### Krok 6. Eksportujemy archiwum

```text
aero> export
```

Urządzenie akceptuje komendę i zwraca archiwum o rozmiarze 192 bajtów.

To kończy wykorzystanie podatności.

## 22. Jak otrzymujemy flagę?

Zadanie posiada dwa środowiska wykonawcze.

**Środowisko lokalne**

Uruchamiamy firmware w QEMU.

Możemy analizować jego zachowanie, testować komendy i odtworzyć podatność.

Poprawny eksport powoduje zwrócenie archiwum.

Lokalny firmware nie zawiera właściwej flagi.

**Środowisko organizatora**

Serwer udostępnia interfejs TCP na porcie:

```text
7332
```

Połączenie obsługiwane jest przez bridge komunikujący się z instancją QEMU.

Bridge wymienia ramki LTCP/1 reprezentowane w postaci linii tekstowych z zapisem szesnastkowym.

Jeżeli firmware zaakceptuje `ARCHIVE_EXPORT` i zwróci poprawną odpowiedź, bridge przesyła dodatkową linię:

```text
FLAG zeroday{...}
```

Zgodnie z opisem zadania każde nowe połączenie otrzymuje świeżą instancję urządzenia.

Dlatego wszystkie operacje muszą zostać wykonane w jednym połączeniu.

## 23. Referencyjny solver

Projekt zawiera skrypt:

```text
writeup/solve.py
```

Według dokumentacji solver:

- Implementuje komunikację LTCP/1.
- Oblicza CRC ramek.
- Otwiera sesję.
- Rozpoczyna autoryzację SERVICE.
- Zawiesza i wznawia sesję.
- Sprawdza uzyskane uprawnienia.
- Wykonuje eksport archiwum.
- Odbiera flagę z instancji organizatora.

Lokalne uruchomienie:

```bash
python3 writeup/solve.py
```

Zdalne uruchomienie:

```bash
python3 writeup/solve.py --remote ctf.example.org:7332
```

Adres `ctf.example.org` jest przykładowy.

Solver nie powinien posiadać zaszytej flagi ani odczytywać jej z plików organizatora.

Flaga musi pochodzić z odpowiedzi serwera.

## 24. Testy kontrolne

Aby potwierdzić, że rozumiemy mechanizm, warto porównać kilka sekwencji.

| Sekwencja | Oczekiwany rezultat |
|---|---|
| OPEN → EXPORT | Odmowa |
| OPEN → AUTH_BEGIN → EXPORT | Odmowa |
| OPEN → SUSPEND → RESUME | Brak eskalacji do SERVICE |
| OPEN → AUTH_BEGIN → SUSPEND → RESUME | Eskalacja do SERVICE |
| OPEN → AUTH_BEGIN → SUSPEND → RESUME → EXPORT | Sukces |

Szczególnie interesujący jest trzeci przypadek.

Według pierwotnej analizy wznowienie sesji bez wcześniejszego `AUTH_BEGIN` powoduje nawet utratę przyznanej roli.

Dzieje się tak, ponieważ:

```text
role_requested = NONE
```

A błędna instrukcja w `SESSION_RESUME` wykonuje:

```c
role_granted = role_requested;
```

Otrzymujemy wtedy:

```text
role_granted = NONE
```

To dodatkowo potwierdza, że funkcja bezwarunkowo kopiuje rolę żądaną do pola roli przyznanej.

## 25. Podsumowanie podatności

**Typ podatności:** błąd logiczny kontroli dostępu wynikający z nieprawidłowego odtwarzania stanu sesji.

**Źródło:** funkcja `SESSION_RESUME`.

**Lokalizacja w firmware:**

```text
0x000004e4 — session_resume
0x0000050a — odczyt role_requested
0x0000050c — zapis do role_granted
```

**Przyczyna:**

```c
g_session.role_granted = g_snap.role_requested;
```

**Warunek wystąpienia:**

Sesja zostaje zawieszona podczas niezakończonej autoryzacji SERVICE.

**Skutek:**

Użytkownik otrzymuje uprawnienia SERVICE bez pomyślnego zakończenia procesu autoryzacji.

**Wpływ na bezpieczeństwo:**

Możliwe jest wykonanie chronionej operacji `ARCHIVE_EXPORT`.

## 26. Czy to jedyna metoda rozwiązania?

Pierwotny write-up deklaruje, że jest to jedyna zamierzona podatność.

Wskazuje między innymi na:

- Przegląd odwołań do pola `role_granted`.
- Analizę tablicy wszystkich 11 komend.
- Weryfikację parsera protokołu.
- Testy z użyciem ASan i UBSan.
- Kontrolę warunków przyznawania flagi przez bridge.

Nie oznacza to jednak, że na podstawie samego write-upu możemy niezależnie udowodnić brak innych podatności.

Do takiego wniosku potrzebna byłaby analiza rzeczywistych plików projektu oraz wyniki testów.

## 27. Ocena zadania jako CTF medium

Sam mechanizm podatności jest spójny i nadaje się na ćwiczenie z bezpieczeństwa maszyn stanów.

Istnieje jednak istotny problem z konstrukcją zadania.

**Aktualna implementacja nie wymusza reverse engineeringu.**

Wszystkie komendy potrzebne do wykorzystania podatności są jawne:

```text
open
auth-begin
suspend
resume
status
export
```

Uczestnik może eksperymentalnie odkryć podatność bez otwierania Ghidry.

Wystarczy sprawdzać, jak zmieniają się uprawnienia po wykonywaniu kolejnych operacji.

To nie jest automatycznie wada, jeśli zadanie ma sprawdzać umiejętność testowania logiki autoryzacji.

Jeżeli jednak AERO-02 ma być zadaniem **embedded/reversing na poziomie medium**, warto rozważyć modyfikację konstrukcji challenge'u.

Reverse engineering powinien dostarczać uczestnikowi informacji, których nie uzyska równie łatwo przez samo eksperymentowanie z jawnymi komendami.

Może to być na przykład szczegół wewnętrznej logiki urządzenia, od którego zależy wykorzystanie podatności.

Takiej zmiany nie wprowadzono w obecnym rozwiązaniu.

---

## ANEKS A — Najważniejsze adresy firmware'u

| Adres | Funkcja / obszar |
|---|---|
| `0x00000040` | main |
| `0x00000126` | uart_read_byte_blocking |
| `0x0000016c` | crc32_buf |
| `0x000001ae` | ltcp_parser_feed |
| `0x00000326` | ltcp_build_frame |
| `0x00000414` | session_open |
| `0x00000470` | session_auth_begin |
| `0x0000049c` | session_auth_confirm |
| `0x000004a0` | session_suspend |
| `0x000004e4` | session_resume |
| `0x0000052c` | session_export_allowed |
| `0x00000654` | handle_archive_export |
| `0x0000090c` | commands_dispatch |
| `0x00000984` | command_table |
| `0x000009dc` | archive_blob |
| `0x2000043c` | g_snap |
| `0x20000448` | g_session |

Adresy dotyczą binarki opisanej w oryginalnym materiale.

## ANEKS B — Informacje organizatora

Flaga referencyjna wskazana w pierwotnym write-upie:

```text
zeroday{turn_it_off_then_on_it_will_work_trust_me}
```

**Uwaga:** dokument jest materiałem prywatnym organizatora i nie powinien znaleźć się w paczce udostępnianej uczestnikom.
