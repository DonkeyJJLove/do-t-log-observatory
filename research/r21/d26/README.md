# R21-D26 — dwie kotwice wystarczają do zachowania klasy dowodów przyczynowych

**Status: publiczny zewnętrzny zbiór rozwojowy, nie ślepa próba, nie kwalifikacja R21.** 17.12.2026. W przeciwieństwie do syntetycznej alokacji D25, wykorzystano wszystkie 102 historie etcd/Jepsen, dla których istnieje jawny oczekiwany werdykt w [testach Porcupine](https://github.com/anishathalye/porcupine/blob/97cd067defd99df172053ba7f4ca5bbae57fe446/porcupine_test.go). Źródło przypięte do commitu `97cd067defd99df172053ba7f4ca5bbae57fe446`, zweryfikowane wszystkie Git blob SHA-1 i SHA256. Etykiety autorów: 79 historii nieliniaryzowalnych, 23 liniaryzowalne; 8523 operacji. To dowód na zewnętrznym materiale transakcyjnym, nie nowy niezależnie nadzorowany zbiór kwalifikacyjny. Etykiety są publiczne i znane badaczowi. Nie mierzymy działania ukrytego AI, OpenTelemetry ani dokładnego checkera Porcupine.

## Warunek konieczny i faktoryzacja

Model: pojedynczy rejestr z wartością początkową nil; operacje read, write, compare-and-set z przedziałami invocation/return. Kotwica to zakończony poprawny odczyt, zapis lub CAS wskazujący znaną wartość po swojej operacji. Kotwica a poprzedzająca b musi spełniać end(a) < start(b). Dla badanej wartości v i operacji b, jeżeli v nie jest wartością a, to istnienie v bezpośrednio przed b w każdym poprawnym liniowym uporządkowaniu wymaga producenta p tej wartości, różnego od b, z start(p) < end(b) i end(p) > start(a). Warunek jest konieczny, nie wystarczający. Dopuszczamy producentów potencjalnych, także utracone odpowiedzi; nieznane odczyty nie stają się kotwicami. Wirtualna początkowa kotwica nil ma start=-1. Dla każdej v zapamiętujemy maksymalny end potencjalnego producenta przy ograniczeniu start(p)<end(b) (indeks prefiksowy dwóch maksimów pozwala wykluczyć b). Jeżeli v różni się od wartości a, a maksimum nie przekracza start(a), to taki stan jest niemożliwy. Analogicznie, jeżeli wszystkie wartości różne od oczekiwanej przez nieudany CAS są niemożliwe, występuje sprzeczność. Brak sprzeczności oznacza WYŁĄCZNIE abstencję, nie bezpieczeństwo.

**Twierdzenie o redukcji:** przy ustalonym b i v najsilniejszą z powyższych nierówności daje kotwica o maksymalnym start(a), której wartość jest różna od v. Kotwice z wartością v niczego nie wykluczają. Wystarczą zatem dwie zakończone kotwice o największym start, z różnymi wartościami: jeżeli wartość pierwszej różni się od v, wybierz pierwszą; w przeciwnym razie drugą (jeśli nie istnieje, brak ograniczenia). Starsze nierówności są implikowane przez wybraną. Aktualizacja dwóch pozycji po zakończeniu operacji jest O(1); pamięć samych kotwic spada do O(1) zamiast O(liczby wartości) lub O(liczby operacji). Indeks producentów nadal wymaga pamięci O(n), a zapytania O(log n). To dokładna równoważność tej klasy lokalnych świadków, NIE równoważność z pełnym sprawdzaniem liniaryzowalności.

## Wynik

Wszystkie implementacje otrzymują identyczne sparsowane operacje; brak ograniczeń budżetu CPU lub pamięci. `writes` jest celowo słabszą ablacją (ostatni poprawny write oraz init); `all` bada wszystkie kotwice; `distinct` indeksuje najnowszą per wartość; `two` zachowuje jedynie dwie. W każdej historii skan obejmuje wszystkie operacje, bez wczesnego zatrzymania. Każdy z 205 świadków to ta sama pozycja sprzeczności w all/distinct/two; konkretna wybrana kotwica może być inna.

| Ramię | Rozstrzygnięte błędne / 79 | Sprzeczność w poprawnych / 23 | Pozycje świadków | Sprawdzenia kotwic | Mediana CPU całego skanu (ms) |
|---|---:|---:|---:|---:|---:|
| writes | 45 | 0 | 79 | 14 509 | 13,61 |
| all | 64 | 0 | 205 | 155 061 | 25,33 |
| distinct | 64 | 0 | 205 | 30 198 | 15,30 |
| two | 64 | 0 | 205 | 7 103 | 14,16 |

64/79 = 81,01% wykrycia historii nieliniaryzowalnych; 15 takich historii nadal nierozstrzygniętych. W 23 poprawnych historiach nie wystawiono sprzeczności, ale to abstencja, nie certyfikat poprawności. W sumie 38 abstencji. 95,42% mniej sprawdzeń względem all i 76,48% względem distinct; mediana **sparowanej** redukcji CPU 44,35% (50/50 bloków) i 7,44% (49/50) odpowiednio. Wobec writes więcej wykryć o 24,05 pp wśród 79 błędnych historii, ale 3,55% IN WIĘCEJ CPU w medianie sparowanej i tylko 9/50 wygranych CPU. Najsilniejsza równie poinformowana referencja distinct remisuje jakościowo. Brak +10 pp wobec niej. Wynik CPU zawiera budowę indeksu i skan wszystkich operacji, wyklucza wspólny parser, transport, źródło logów, niezależną etykietę oraz koszt pełnego SOC. 50 bloków w osobnym środowisku wykonawczym Linux/Python 3.12.16; kolejność losowana, nie pomiar MOON. 50 powtórzeń tych samych historii nie zwiększa liczby niezależnych jednostek statystycznych. Brak globalnej bramki budżetu. Nieprzypisane koszty nie są zerowe.

Wariant v1 miał już równoważność 205 świadków, lecz był wolniejszy od distinct (19,31 vs 15,71 ms mediany). Zachowujemy kod i pomiary v1; v2 zastąpił sortowanie przy każdej aktualizacji przez porównania O(1) i wykonuje jedno ograniczenie per szukana wartość. Retest nie jest ślepy; optymalizacja po zaobserwowaniu wyników.

Test niezależnego dokładnego przeglądu wszystkich dopuszczalnych czasowo uporządkowań dla 6000 małych losowych historii: 3149 liniaryzowalnych, 2623 bezpiecznie odrzuconych, zero fałszywych sprzeczności, pełna zgodność lokalnych świadków all/distinct/two; 4/4 testy jednostkowe. Własny checker ma ograniczony rozmiar i model; nie zastępuje niezależnej kwalifikacji.

## Odtworzenie

Python 3.12, tylko biblioteka standardowa. Surowe logi pozostają u wydawcy; manifest zawiera wszystkie źródłowe skróty i jawne etykiety.

```bash
python fetch_sources.py
python -m unittest -v test_r21_d26
python r21_d26.py --repeats 50 --out d26-reproduced.json
python r21_d26_v1.py --repeats 25 --out d26-v1-reproduced.json
gzip -dc d26-full.json.gz | sha256sum
```

Dalszy krok: badać 15 nierozstrzygniętych negatywów na zbiorze rozwojowym i wprowadzić drugi rodzaj koniecznego świadectwa, obejmującego pary nakładających się operacji, bez zasłaniania się kosztami dokładnego checkera. Następnie nowa prerejestracja i dane niewidziane, oddzielne domknięcie budżetu źródła/transportu/decyzji. Nie podnosić wersji MOON na podstawie tego wyniku.
