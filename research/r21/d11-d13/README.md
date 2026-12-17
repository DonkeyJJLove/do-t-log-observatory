# R21-D11–D13: wspólne planowanie i reinwestowanie budżetu dowodowego

**Status: badanie rozwojowe, nie kwalifikacja R21 i nie wydanie MOON ŁOŚ.** Wszystkie trzy doświadczenia wykonano w odizolowanym LAB-DEBIAN na kontrolowanych, rzeczywistych operacjach plikowych w katalogach tymczasowych. Nie są to dane produkcyjne ani próba działania wrogiego AI. Nie zastępują porównania z rzeczywistym OpenTelemetry Collector przy pełnym budżecie systemu.

## Metodyka

D11 modeluje rozkład wspólny obserwacji, a nie iloczyn rozkładów marginalnych. Kalibracja przechowuje unikatowe konfiguracje wyników i ich całkowite krotności dla dwóch klas. Wariant bitplane rozkłada każdą krotność na cyfry binarne: dla maski stanów S suma masy wynosi sumę 2^k razy popcount(S AND B[k]). Jest to dokładnie to samo zliczanie co ważone sumowanie w grupowanej referencji NumPy. Oba planisty rozwiązują tę samą rekurencję, z tym samym leksykograficznym celem: strata decyzji / abstencji, następnie oczekiwany koszt źródeł. Przechowują stany ukończone; wariant quotient dodatkowo usuwa źródła deterministyczne, niedostępne budżetowo i późniejsze źródła o równoważnym podziale, jeśli wcześniejsze źródło kosztuje nie więcej. Równoważność pozostaje prawdziwa po zawężeniu zbioru możliwych stanów. Dodatnia cena odczytu jest warunkiem eliminacji bez zmiany polityki przy remisach.

D12 bada zmianę reprezentacji dowodu. Trzy fakty to zgodność generacji, ciągłość obiektu i rzeczywisty efekt operacji. Dwa pierwsze pochodzą z jednego kontekstu polityki i żądania; reprezentacja łączna przenosi oba pola w jednym pokwitowaniu, bez usuwania któregoś pola. Niezależny od polityki efekt ustala się z różnicy skrótów stanu pliku przed i po operacji. Etykieta kontrolna to efekt AND (niezgodność generacji OR nieciągłość obiektu). Certyfikat trójwartościowy zwraca jednoznaczną decyzję tylko wtedy, gdy zgadzają się wszystkie możliwe uzupełnienia braków; w przeciwnym razie wstrzymuje rozstrzygnięcie. Test obejmuje wszystkie 27 kombinacji. Wspólny kontekst i skrót chronią tu przed przypadkową pomyłką i uszkodzeniem danych, nie uwierzytelniają producenta.

D13 wykorzystuje zaoszczędzone odczyty do uzyskiwania zapasowych pokwitowań na tę samą trójkę faktów. Oba warianty z reinwestycją mają dostęp do tych samych faktów, zapasowych źródeł i limitu trzech pokwitowań; różni je rozdzielona lub łączna reprezentacja. Zapasowe pokwitowania powstają z drugiego pomiaru stanu tych samych artefaktów; ich dostarczenie ma niezależne, symulowane braki. Nie jest to niezależna domena zaufania. Konflikt odczytanych wartości powoduje abstencję. Referencja dostająca to samo grupowanie jest obowiązkową kontrolą. Plan optymalizuje empiryczne pokrycie certyfikatem na TRAIN, następnie minimalizuje koszt odczytów, i jest prekompilowany dla wszystkich 64 konfiguracji źródeł i 3 profili. Nie zna etykiety oceny. Dodatkowy wariant do sześciu odczytów daje porównanie do pełniejszego certyfikatu.

TRAIN 1800, TUNE 400, TEST 600, DRIFT 600. Ziarna odpowiednio 2026121701–2026121704. Są to oddzielne przydziały rozwojowe; kolejne doświadczenia świadomie ponownie wykorzystują te ziarna, więc TEST nie jest nowym ślepym zbiorem końcowym. Zmienność DRIFT to zaprogramowane zwiększone braki, nie zmierzony rozkład awarii produkcyjnych.

## Wyniki D11

79 unikatowych kluczy polityki, 16 losowo uporządkowanych bloków pomiaru CPU; wszystkie polityki identyczne. Mediany całkowitego CPU partii: grupowany zimny 317,494 ms; bitplane zimny 215,965 ms; grupowany z ponownym użyciem 155,216 ms; bitplane z ponownym użyciem 146,493 ms; grupowany quotient 66,234 ms; bitplane quotient 58,372 ms. Sparowana mediana oszczędności bitplane quotient względem grupowanego z ponownym użyciem wynosi 62,157% (minimum 38,139%; 16/16 bloków dodatnich), względem silnego grupowanego quotient 7,872% (12/16 dodatnich; minimum -50,119%). To koszt planisty, nie całego systemu.

Nominalnie 556/600 decyzji poprawnych (92,667%); 3 FP, 2 FN, 39 abstencji, czułość uwzględniająca abstencję 92,373%. Przy dryfie 506/600 (84,333%); 26 FP, 12 FN, 56 abstencji, czułość 84,615%, FPR 7,104%. Wariant online przy limicie 0,25 ms uzyskał maksymalnie 8,167 pp względem online referencji, lecz nie wygrał z silną prekompilowaną referencją przy żadnym z badanych limitów CPU. Nie zalicza R21.

## Wyniki D12

| Przydział | Rozdzielony limit 5 | Łączny limit 5 | Zysk | Łączny: odczyty | Rozdzielony pełny: odczyty |
|---|---:|---:|---:|---:|---:|
| TEST | 439/600 | 502/600 | 10,50 pp | 911 | 1180 |
| DRIFT | 395/600 | 463/600 | 11,33 pp | 955 | 1236 |

W TEST 63 poprawione decyzje i żadnej pogorszonej; w DRIFT odpowiednio 68 i 0. Żadna wydana decyzja certyfikatu nie była błędna na tych przydziałach; czułość z abstencją tylko 78,814% oraz 78,205%. Limit 5 jest umownym kosztem pozwalającym wykonać najwyżej dwa odczyty pokwitowań; pełny koszt 6 dopuszcza trzy. Łączna reprezentacja uzyskała identyczne decyzje jak pełny wariant rozdzielony przy 22,797% mniejszej liczbie odczytów w TEST. Na LAB rzeczywiste odczyty JSON w TEST zmniejszyły się z 195762 do 161389 bajtów względem rozdzielonego limitu 5; mediana sparowanej oszczędności CPU odczytu i decyzji 7,961% w 12 blokach. Referencja z identycznym grupowaniem osiągnęła te same certyfikaty. Oszczędności nie oznaczają przewagi nad kompletnym Collectorem.

## Wyniki D13

| Przydział | Tylko podstawowe | Rozdzielone + zapasowe (3) | Łączne + zapasowe (3) | Referencja łączna (3) | Do 6 odczytów |
|---|---:|---:|---:|---:|---:|
| TEST | 502/600 | 578/600 | 582/600 | 582/600 | 582/600 |
| DRIFT | 463/600 | 549/600 | 576/600 | 576/600 | 583/600 |

Czułość przy liczeniu abstencji jako nierozstrzygniętych przypadków pozytywnych: TEST 227/236 = 96,186%, DRIFT 223/234 = 95,299%; zero FP i FN wydanych decyzji. Odpowiednio 18 i 24 abstencje. Względem wariantu wyłącznie podstawowego wynik rośnie o 13,33 i 18,83 pp; względem silniejszego rozdzielonego planisty z dostępem do zapasowych dowodów o 0,667 i 4,50 pp. W DRIFT 29 poprawionych decyzji kosztem 2 pogorszonych względem tego ostatniego. Referencja o tym samym grupowaniu remisuje w obu przydziałach. W DRIFT pełniejszy limit ma 7 dodatkowych poprawnych rozstrzygnięć.

W TEST 988 zamiast 1315 rzeczywistych odczytów pokwitowań w porównaniu do rozdzielonej reinwestycji (24,87% mniej); 174218 zamiast 225840 odczytanych bajtów. W DRIFT 1076 zamiast 1384 (22,25% mniej); 189324 zamiast 237591 bajtów. Koszty jednorazowej prekompilacji i produkcji pokwitowań raportuje się osobno; stanowisko wytwarzało obie reprezentacje w tej samej próbie, więc nie należy traktować kosztu wspólnego zapisu wszystkich siedmiu pokwitowań jako całkowitego kosztu pojedynczej architektury. Timingi D13 są pojedynczym przebiegiem, nie dowodem trwałej przewagi CPU. Wynik pokazuje, że lepsze dowody mogą zwiększać pokrycie przy ograniczonym budżecie odczytów. Nie pokazuje jeszcze wymaganej przewagi wobec najlepszego komparatora przy jednakowym pełnym budżecie.

## Odtworzenie

Środowisko pomiarowe: LAB-DEBIAN, Linux x86_64, 24 logiczne CPU dostępne w środowisku, AMD Ryzen 9 9950X3D, Python 3.13.5, NumPy 2.3.5. Bez dostępu do danych użytkownika, praw administratora i usług produkcyjnych. Skrypty używają katalogów tymczasowych. Zalecane osobne środowisko Python z NumPy 2.3.5.

```bash
python -B -m unittest -v
python -B r21_d11.py --repeats 16 --out d11-reproduced.json
python -B r21_d12_semantic_receipts.py --repeats 12 --out d12-reproduced.json
python -B r21_d13_reinvestment.py --out d13-reproduced.json
```

Na LAB 15/15 testów jednostkowych przeszło, w D13 sprawdzono również soundness wszystkich wydanych decyzji i zgodność z pełniejszym certyfikatem. Surowe agregaty i bloki pomiarowe: [D11](d11-full.json), [D12](d12-full.json), [D13](d13-full.json). Zawierają ziarna, skróty danych i kodu oraz wszystkie podane komparatory. Czasy zależą od sprzętu i obciążenia.

**Następna bramka:** ślepy, niezależny przydział z rzeczywistymi źródłami sygnalizacji, koszt wytworzenia i transportu dowodu, mocny komparator z tym samym dostępem do danych, synchronizacja i niezależność domen zaufania, rzeczywisty Collector, mierzone ograniczenia pełnego budżetu, a następnie +10 pp poprawnych rozstrzygnięć nad najlepszą kwalifikującą się referencją oraz wszystkie bramki R21. Nie podnosić wersji MOON ŁOŚ na podstawie tych etapów.
