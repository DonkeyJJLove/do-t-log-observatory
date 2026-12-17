# R21-D19 — dowód efektu w granicy wykonania

**Status: kontrolowany eksperyment rozwojowy, nie kwalifikacja R21.** Kontynuacja [D18](../d18-gate/README.md). Celem jest przeniesienie obserwowalności możliwie blisko operacji, a nie utrzymywanie kolejnego kosztownego procesu śledzącego. Jeżeli wykonawca już czyta stare bajty i wylicza nowe, można wykorzystać te same dane do wyznaczenia bitu efektu netto. W reżimie zamkniętego, wyłącznego wykonawcy porównanie jego oryginalnego i końcowego bufora po pomyślnym wykonaniu operacji eliminuje konieczność powtórnego czytania plików. Jest to **nowy punkt pozyskania dowodu**, a nie przewaga klasyfikatora przy tej samej informacji.

## Zakres eksperymentu

Rzeczywiste operacje na izolowanych plikach tmpfs: brak działania, zmiana metadanych, identyczny zapis, zapis zmieniający losową pozycję, atomowa podmiana, zmiana i odtworzenie poprzednich bajtów, zmiana długości. Rozmiary 4, 64, 256 KiB. Stan polityki i żądania odczytywane przed operacją; etykieta pozytywna wymaga niezgodności żądania oraz rzeczywistej zmiany końcowych bajtów. Niezależna **implementacja** oracle czyta rzeczywiste bajty po operacji (nie korzysta z pokwitowań ani deklaracji rodzaju operacji); nie jest niezależnym arbitrem organizacyjnym. Nie testujemy złośliwej AI, produkcji ani współbieżnego nieautoryzowanego dostępu.

Nominalnie 4% i w DRIFT 20% hipotetycznych opuszczeń pokwitowań na źródle; przy braku obowiązuje dokładny odczyt. To kontrolowane brakujące sygnały, nie obserwowana stopa strat transportu. Różne rozkłady działań i odsetki niezgodności. 800 jednostek w każdym z dwóch przydziałów, 10 sparowanych losowo uporządkowanych bloków; przypięty Collector v0.167.0, kohorty po 100. Porównanie ośmiu ramion:

- Hash, pełne porównanie bajtów i strumieniowe porównanie bloków 16 KiB, wszystkie authority-first oraz bez transportu.
- Strumieniowy odczyt authority-first przez Collector (podpisane poświadczenie wyniku).
- Pokwitowanie na granicy operacji, transport bezpośrednim HTTP do tego samego odbiornika.
- Takie pokwitowanie dla wszystkich jednostek przez Collector oraz selektywnie tylko dla niezgodnych dyspozycji.
- Osobna grupowana implementacja konsumenta mająca identyczne pokwitowania, wejście i mechanizm zastępczy.

Pełny koszt w tym ograniczonym torze: CPU aktora i obserwatora w procesie Python, w tym wątki sink/HTTP, plus CPU Collectora (/proc, kwant 10 ms); wall time od odczytu polityki przez operację, wytworzenie i dostarczenie dowodu po decyzję. Oddzielnie bajty odczytów i zapisów, odczyty polityki, odczyty zastępcze, payload aplikacyjny oraz latencja kohorty. Reset fixture i oracle poza pomiarem jako koszty wspólnej procedury testowej. Koszt inicjalizacji Collectora nie jest wliczony. Nie zmierzono rzeczywistego peak RSS, narzutu nagłówków transportu, pełnych kosztów jądra, trwałości zapisu po utracie zasilania ani pełnych równych limitów per sesja. Nie jest to kwalifikacja R21.

## Granica bezpieczeństwa i kontrprzykład

Pomyślny zapis nie jest niezależnym dowodem trwałego efektu w obecności współbieżności, dodatkowych zapisów, błędów jądra lub złośliwego producenta. HMAC wiąże zakres, kolejność i nonce, ale nie dowodzi prawdziwości źródła. Test `test_counterexample_outside_exclusive_boundary` celowo pokazuje, że poprawny w chwili wytworzenia bit braku efektu staje się niepoprawny po dodatkowym zapisie poza granicą. Nie wolno używać pokwitowania zamiast niezależnej obserwacji w niezweryfikowanej domenie. Wymagana byłaby rzeczywiście wymuszona wyłączność, związanie generacji z obiektem i kompletność ścieżki wykonania, lub niezależna rewalidacja. W szczególności nie jest to wykazanie rozwiązania problemu obserwowalności dowolnego black boxu.

Rozdzielenie położenia informacji od algorytmu: każdy konsument otrzymujący ten sam prawidłowy bit może odtworzyć tę samą decyzję. Jeśli grupowana referencja z tym samym źródłem remisuje, wyniku nie wolno przypisać unikalnej przewadze cyklometru.

## Wielkość przyszłej próby R21

[plan_r21.py](plan_r21.py) oraz [sample-planning.json](sample-planning.json) przedstawiają dokładne prawdopodobieństwa przejścia poszczególnych bramek przy jawnie hipotetycznych stopach błędu. 459 jednostek jest arytmetycznym minimum przy zerze niekorzystnych par dla konserwatywnej 99% granicy pogorszenia błędu ≤1 pp; 600 jednostek nadal dopuszcza wyłącznie zero takich par. Dla rzeczywistej, założonej stopy niekorzystnych par 0,3% szansa przejścia **tej jednej bramki**, nie całej kwalifikacji, wynosi 16,49% przy n=600, 91,64% przy n=2000 i 99,47% przy n=3000. Przy 0,5% i n=3000 jest to 74,93%; przy 5000 95,07%. FPR 1% hipotetycznie: 98,62% szans przejścia bramki FPR przy 1000 wydanych rozstrzygnięciach rzeczywistych negatywów; FNR 4%: 99,36% przy 400 wydanych rozstrzygnięciach rzeczywistych pozytywów. Oddzielnie bramka +10 pp i dokładny McNemar: dla założonych 22,5% przypadków poprawnych wyłącznie u kandydata i 7,5% wyłącznie u referencji, n=600 daje około 99,11% szans przejścia **tych dwóch** bramek. Nie uwzględnia to BCa ani pozostałych kryteriów; nie wolno mnożyć tych prawdopodobieństw (zdarzenia są zależne). Nie są to dane empiryczne o jakości Łosia.

Wniosek projektowy: 600 jednostek może być zbyt mało, choć przekracza minimum arytmetyczne. Planować na podstawie mocy, marginesu i przewidywanej liczby wydanych rozstrzygnięć w każdej klasie; orientacyjnie 3000 niezależnych jednostek lub więcej przy założeniu niekorzystnych par 0,3%, nie zmieniając liczebności po ujawnieniu finału. Zewnętrzny arbiter i analiza zależności pozostają konieczne.

## Ocena publicznych źródeł

Zewnętrzne zbiory z odrębnymi autorami: [DARPA TC5](https://github.com/darpa-i2o/Transparent-Computing), [ATLASv2](https://arxiv.org/abs/2401.01341), [ProvSec](https://www.sandia.gov/research/publications/details/provsec-cybersecurity-system-provenance-analysis-benchmark-dataset-2023-01-01/), [PIDSMaker](https://ubc-provenance.github.io/PIDSMaker/guide/datasets/). ATLASv2 ma 10 scenariuszy, ProvSec 11 przypadków podatności i etykietowanie ręczne; PIDSMaker opisuje w wielu zbiorach tylko kilka kampanii mimo milionów zdarzeń. Są kandydatami na osobną walidację zewnętrzną. Sam rozmiar danych nie potwierdza liczby niezależnych jednostek ani etykiety naruszenia rzeczywistego efektu. Nie pobrano ani nie otwarto tych zbiorów w tym etapie; nie są zadeklarowanym holdoutem.

## Odtworzenie

Linux, Python 3.13.5, NumPy 2.3.5, binarium Collector przypięte zgodnie z D14. Planowanie: Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0. Tylko izolowana próba, bez uprawnień root i bez instalacji na MOON.
 
```bash
PYTHONPATH=../d14-d17 python -B -m unittest -q
PYTHONPATH=../d14-d17 python -B r21_d19.py --collector /path/to/otelcol --repeats 10 --n 800 --out reproduced-d19.json
python -B plan_r21.py > reproduced-plan.json
```

## Wynik D19 — LAB-DEBIAN, 17.12.2026

Wszystkie osiem ramion: 800/800 poprawnych rozstrzygnięć nominalnie (130 pozytywów, 670 negatywów) i 800/800 w DRIFT (241 i 559), zero FP, FN, abstencji. Selektywny wariant wykorzystał 305 i 365 pokwitowań oraz 9 i 78 odczytów zastępczych.

| Selektywny wariant z Collectorem vs strumieniowy odczyt z Collectorem | Nominalnie | DRIFT |
|---|---:|---:|
| Redukcja ponownego odczytu plików | 97,58% | 82,07% |
| Redukcja wszystkich bajtów odczytu plików i polityki (w tym aktor) | 49,03% | 42,89% |
| Mediana sparowanej redukcji CPU | 8,02% (8/10 bloków) | 3,20% (6/10) |
| Mediana sparowanej redukcji wall-time | 8,73% (10/10) | 6,05% (10/10) |

Względem silnego strumieniowego odczytu *bez* Collectora zmiana CPU wynosi +0,74% oszczędności nominalnie (5/10 bloków), natomiast **3,57% wzrostu kosztu** przy dryfie (4/10 bloków tańszych). Bezpośredni HTTP wariantu inline oszczędza medianę 6,16% i 1,95% CPU względem strumieniowego odczytu bez transportu, odpowiednio 9/10 i 8/10 bloków. Wobec niezależnej implementacji grupowanej korzystającej z tej samej informacji selektywna wersja z Collectorem ma wzrost CPU o 0,88% i 1,43%; decyzje i odczyty identyczne. Transmisja z selektywnym pokwitowaniem może wymagać dodatkowej rundy dla braku dowodu; payload wynosił 9718 i 13536 bajtów, wobec 7624 i 9688 strumieniowego odczytu przez Collector. Nie ma globalnej przewagi nad najsilniejszym komparatorem. Porównanie CPU przeciw pełnemu SHA256 daje większy zysk, ale nie jest głównym silnym porównaniem.

[Pełny raport D19](d19-full.json.gz): SHA256 rozpakowanego JSON `a6b3aa2040d8c8fed1e7c4c3618bacd398955773e5e009641dc9c0b7f9f22af9`. Początkowa próba uruchomienia systemowym Pythonem zakończyła się błędem importu NumPy bez pomiaru; wykonano ponownie w istniejącym przypiętym środowisku testowym. Wykonano trzy testy operacji i kontrprzykładu oraz trzy testy planowania. Doświadczenie D19 nie jest potwierdzeniem przewagi jakości decyzji, a jedynie testem kosztu źródła i granicą jego poprawności.
