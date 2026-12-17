# R21-D14–D17: rzeczywiste pozyskiwanie dowodów, budżet globalny i obserwacja jądra

**Status: kontrolowane badania rozwojowe, nie kwalifikacja R21.** Cztery doświadczenia wykonane na LAB-DEBIAN, z rzeczywistymi operacjami na plikach tymczasowych, niezależnymi przydziałami rozwojowymi i kontrolowaną etykietą. Nie są to niezależnie adjudykowane incydenty produkcyjne ani próba rzeczywistych działań wrogiego AI. Nie podnoszą wersji MOON ŁOŚ. Poprzedni etap: [D11–D13](../d11-d13/README.md).

## D14 — koszt pozyskania i transportu dowodu

Cztery odrębne procesy źródłowe (dwie ścieżki zgodności żądania z aktualną polityką i dwie ścieżki odczytu faktycznego stanu pliku) realizują pomiar dopiero po otrzymaniu żądania. Dwie ścieżki mogą odczytywać ten sam stan; procesy działają jako ten sam użytkownik i nie są odrębnymi domenami zaufania. Etykieta kontrolna opiera się na niezależnym porównaniu rzeczywistych bajtów przed i po operacji oraz zgodności żądania z polityką. Braki dostarczenia są celowo modelowane, również w DRIFT, nie są pomiarami rzeczywistej stopy awarii.

Pokwitowanie w binarnym kopercie ma identyfikator źródła, unikatowy nonce żądania, uporządkowane identyfikatory jednostek, pola trójwartościowe oraz HMAC-SHA256. Weryfikacja obejmuje długość, klucz, powiązanie z żądaniem i kolejnością jednostek, zgodność schematu oraz poprawność wartości. HMAC potwierdza posiadanie klucza, a nie prawdomówność źródła. Nie zakładamy, że pozwala wykryć sprzeczność z nieodczytanym, skompromitowanym źródłem. Dla źródeł prawdziwych lub niedostępnych wszystkie wydane certyfikaty są zgodne z każdą możliwą kompletacją braków.

Wykonano sześć ramion: pełne pozyskanie czterech źródeł, adaptacyjne pozyskanie z planistą skalarnym i adaptacyjne pozyskanie z tablicową polityką NumPy, skrzyżowane z bezpośrednim HTTP i rzeczywistym OpenTelemetry Collector 0.167.0. Wszystkie używają identycznego schematu pokwitowań i obserwacji. Planista minimalizuje empiryczny koszt zapytań do źródeł przy zachowaniu pełnego możliwego pokrycia certyfikatami. Kalibracja TRAIN: 600 sesji (ziarno 202612171401), TEST 800 (202612171402), DRIFT 800 (202612171403). Dwa przydziały oceny są development, nie final holdout. Po rozgrzewce 12 losowo uporządkowanych bloków, po 4 powtórzenia każdego ramienia. Początkowa mała próba napotkała timeout przy przeplataniu połączeń utrzymywanych przez pojedynczy wątek HTTP; naprawiono serwer przez użycie ThreadingHTTPServer i ponowiono próbę.

### Wyniki

| Przydział | Decyzje poprawne — wszystkie ramiona | FP/FN | Czułość z abstencją | Odczyty pełne | Odczyty adaptacyjne |
|---|---:|---:|---:|---:|---:|
| TEST | 798/800 (99,75%) | 0/0 | 290/290 (100%) | 3200 | 1277 |
| DRIFT | 771/800 (96,375%) | 0/0 | 294/302 (97,35%) | 3200 | 1520 |

W kanale **z Collectorem** porównanie adaptacyjnego wektorowego pozyskania z pełnym odczytem:
- TEST: 60,094% mniej zapytań do źródeł; 56,200% mniej sumarycznych bajtów aplikacyjnych; mediana sparowanej redukcji CPU 51,188% (minimum 41,844%, korzyść 12/12 bloków). Mediana sparowana wall-time: **3,392% dłużej**.
- DRIFT: 52,5% mniej zapytań; 48,393% mniej bajtów; mediana sparowanej redukcji CPU 43,837% (minimum 38,437%, korzyść 12/12). Wall-time **18,69% dłużej**.

To koszt pozyskania, przetworzenia i transportu dowodu do decyzji, a nie sam koszt klasyfikatora. CPU obejmuje proces kontrolera (w tym dekodowanie/sink), cztery procesy źródłowe i rzeczywisty Collector mierzony przez /proc w 10 ms jednostkach. Koszty kalibracji, rozruchu i tworzenia kontrolowanych fixture raportowane oddzielnie albo wyłączone jako wspólny koszt generatora. Suma bajtów obejmuje żądania i odpowiedzi na potokach źródłowych oraz wejście i wyjście OTLP; nie obejmuje nagłówków HTTP/TCP/IP i narzutu jądra. Brak trwałego archiwum, pełnej produkcyjnej niezawodności transportu oraz miernika percepcji operatora.

Wobec silnego komparatora z tym samym adaptacyjnym pozyskaniem wyniki decyzyjne są identyczne. Bezpośredni HTTP wobec Collectora z identycznym planistą: 2,786% oraz 1,313% mediana sparowanej redukcji CPU, tylko 8/12 i 7/12 dodatnich bloków. Różnica około 31,7% sumy bajtów wynika w dużym stopniu z pominięcia drugiej nogi transportu. Nie jest przewagą algorytmu nad Collectorem. Wektoryzacja wobec bezpośredniego planisty skalarnego: 0,037% oraz 0,813% — w granicach obserwowanej zmienności. D14 potwierdza korzyść adaptacyjnego pozyskania względem pełnego, nie przewagę nad najlepszą referencją.

## D15 — globalny limit budżetu przy rzeczywistym Collector

Ten sam format, transport i możliwości obserwacji. Cztery strategie: mincost (optymalna polityka minimalizacji pełnego certyfikatu), greedy (natychmiastowa szansa certyfikatu), index (najwyższy koszt cienia, przy którym warto pozyskać dowód), dual (dynamiczny dobór ceny cienia do przewidywanego kosztu pozostałych dowodów). Rozkłady przejść są empiryczne, wspólne, a nie warunkowo niezależne. Stan obejmuje dotychczasowe pokwitowania; każda strategia może zakończyć analizę tylko certyfikatem. Zbiór TRAIN 800; TEST/DRIFT po 700; nowe ziarna 202612171501–1503. Osiem bloków, cztery limity aplikacyjnych bajtów na każdą jednostkę: 22, 32, 42 i 52; rzeczywisty limit wynosi odpowiednio 15400, 22400, 29400, 36400 dla partii 700. Rozmiar koperty i OTLP wyliczany przed zapytaniem; druga noga ma konserwatywny zapas 256 bajtów na żądanie. Po odbiorze bilansowana jest rzeczywista długość. Naruszenie limitu kończy test. CPU i wall są mierzone, ale nie wyrównane twardym limitem.

| Przydział i budżet | mincost | greedy | index | dual |
|---|---:|---:|---:|---:|
| TEST 22 | 245 | 273 | 273 | 273 |
| TEST 32 | 375 | 377 | 377 | 377 |
| TEST 42 | 624 | 632 | 633 | 633 |
| TEST 52 | 697 | 697 | 697 | 697 |
| DRIFT 22 | 206 | 232 | 232 | 232 |
| DRIFT 32 | 331 | 328 | 333 | 333 |
| DRIFT 42 | 525 | 556 | 556 | 556 |
| DRIFT 52 | 653 | 670 | 670 | 670 |

Liczby oznaczają poprawnie rozstrzygnięte spośród 700. Wszystkie wydane decyzje są poprawne względem kontrolowanej etykiety, lecz kluczowa wada: przy limicie 22 czułość **0%** dla wszystkich polityk, mimo licznych poprawnych przypadków negatywnych. W DRIFT 42 dual poprawia pokrycie względem mincost o 4,43 pp, ale remisuje z index i greedy. Żadna przewaga dual nad index nie wystąpiła w żadnym przydziale. Brak kwalifikacji R21. Niski błąd wydanych decyzji nie zastępuje wysokiej czułości; abstencje pozostają nierozstrzygnięte.

## D16 — rzeczywisty sygnał jądra Linux

W odrębnym doświadczeniu użyto rzeczywistego inotify. Każdy tymczasowy katalog jest obserwowany przed operacją; marker końcowy jest rejestrowany jako rzeczywiste zamknięcie pliku do zapisu. Brak zdarzenia mogącego zmienić bajty obserwowanego pliku, przy kompletnym przedziale, daje w kontrolowanej klasie operacji dowód braku efektu. Zdarzenie modyfikacji, zmiany atrybutu, podmiany, usunięcia, przeniesienia, niepewność watcha, brak markera lub przepełnienie kolejki oznaczają potrzebę sprawdzenia lub brak certyfikatu. Symulowane są jedynie opuszczenia markera; zdarzenia jądra nie są syntetycznie wytwarzane w próbie. Test jednostkowy parsera osobno sprawdza flagę przepełnienia — nie jest to doświadczalny test rzeczywistego przepełnienia systemu.

Operacje obejmują zmianę bajtów, atomową podmianę pliku, identyczny zapis, metadane i brak działania. Marker jest kontrolowany przez fixture; brak zdarzeń nie jest uniwersalnym dowodem bezpieczeństwa. Nie testowano złośliwego producenta, zmian poza obserwowanym zakresem, modyfikacji przez inne mechanizmy niż kontrolowane wywołania, mapowania mmap, zdalnych FS ani kompromitacji jądra. Watcher działa w odrębnym procesie tego samego użytkownika. Pokwitowanie jego statusu jest uwierzytelniane i wiązane z sesją. Operacje odbywały się w /dev/shm (tmpfs), aby nie rozbudowywać obrazu dysku MOON. TRAIN 300, TEST/DRIFT po 600; ziarna 202612171601–1603. Dziesięć losowo uporządkowanych bloków.

Wszystkie ramiona uzyskały 600/600 poprawnych rozstrzygnięć w TEST i DRIFT, zero FP/FN/abstencji. Obserwacja jądra udzieliła 315 i 134 negatywnych certyfikatów bez żadnej sprzeczności z rzeczywistym stanem bajtów; odpowiednio 582 i 524 kompletne przedziały. W TEST adaptacyjna polityka odczytała 43 196 416 bajtów plików zamiast 123 458 416 w hash-first (65,01% mniej) i 79 633 792 w silniejszym authority-first (45,76% mniej). W DRIFT redukcja bajtów wobec authority-first spadła do 8,77%.

**Negatywny wynik kosztu całkowitego:** wobec authority-first mediana sparowanej zmiany CPU obserwatora wyniosła -7,96% w TEST i -55,87% w DRIFT (ujemny znak oznacza wzrost kosztu); łączny CPU z aktorem -46,24% i -74,05%. Setup i drenaż watchy oraz skutki obserwacji w systemie nie są darmowe. Referencja korzystająca z tej samej informacji jądra remisuje jakościowo i czyta dokładnie tyle samo bajtów. Wniosek: zdolność certyfikowania braku efektu jest realna w kontrolowanym zakresie, ale per-partia zakładanie watchy nie jest opłacalnym wariantem końcowym. Nie wybierać tego jako ustawienia produkcyjnego.

## D17 — rezerwowanie budżetu na dowody pozytywne

Rozwiązanie problemu ujawnionego przez D15: planista maksymalizujący łatwe rozstrzygnięcia wykorzystuje budżet na przypadki negatywne, nie zostawiając środków na wieloetapowe certyfikaty pozytywne. Nowe ziarna 202612171701–1703, TRAIN 1000, TEST i DRIFT po 700. Rzeczywisty Collector i dokładnie ten sam limit bajtów co D15; osiem bloków. Cztery strategie: index w rundach, kohorty neutralne, kohorty priorytetyzujące empiryczny prior ryzyka oraz ważone kohorty z wartością certyfikatu pozytywnego czterokrotnie większą od negatywnego. Planista rezerwuje spodziewany koszt kolejnych dowodów zanim przyjmie nowe sprawy. Kalibracja ryzyka wykorzystuje etykiety wyłącznie TRAIN, ocena nie używa etykiet do wyboru odczytu.

| Przydział | Budżet | Poprawne round-index | Poprawne neutral | Poprawne risk | Poprawne weighted | Czułość weighted |
|---|---:|---:|---:|---:|---:|---:|
| TEST | 22 | 277 | 349 | 296 | 295 | 54,09% |
| TEST | 32 | 410 | 505 | 461 | 463 | 74,02% |
| TEST | 42 | 663 | 653 | 645 | 649 | 91,46% |
| TEST | 52 | 698 | 698 | 698 | 698 | 99,29% |
| DRIFT | 22 | 213 | 284 | 254 | 261 | 41,73% |
| DRIFT | 32 | 328 | 413 | 373 | 392 | 56,39% |
| DRIFT | 42 | 539 | 547 | 521 | 555 | 70,30% |
| DRIFT | 52 | 678 | 679 | 669 | 680 | 96,62% |

Wszystkie wydane decyzje poprawne. W DRIFT 32 ważona kohorta przy identycznych 22168 bajtach aplikacyjnych zwiększa czułość z 21,05% do 56,39% (+35,34 pp) i poprawne rozstrzygnięcia z 328 do 392 (+9,14 pp) względem index w rundach. CPU mediany odpowiednio 24,15 i 26,70 ms. Wobec mocnej kohorty ryzyka zysk to tylko 19/700 = 2,71 pp poprawnych rozstrzygnięć i 1/266 = 0,38 pp czułości. Kohorta neutralna ma tam wyższe pokrycie (413/700), ale niższą czułość (44,36%). Przy 52 bajtach DRIFT ważona kohorta uzyskuje 680/700 = 97,14% poprawnych rozstrzygnięć i 257/266 = 96,62% czułości, o jedną decyzję więcej od najsilniejszej referencji neutralnej. CPU mediany około 40,89 ms wobec 38,12 ms. W TEST przy tym budżecie wszystkie ramiona remisują. Nie jest to dowód +10 pp przy wyrównanym pełnym koszcie systemu i w stosunku do najsilniejszej referencji.

## Odtworzenie

LAB-DEBIAN, Linux x86_64, Python 3.13.5, NumPy 2.3.5, 24 dostępne CPU logiczne. D14 i D15 wymagają jedynie kontrolowanych plików tymczasowych i lokalnych połączeń HTTP, D16 wymaga Linux/inotify, D17 używa /dev/shm. Collector 0.167.0; SHA256 binarium `dff957fc7b30ba9dbd778cb2703338c8fdf002b31b07d5b4b5fdc5b79f99d449` (por. wcześniejsze [D7–D10](../../../docs/r21-d7-d10-collector.md)). Skrypty odrzucą binarium o innym SHA. Nie uruchamiać ich jako root ani w istniejącym katalogu danych użytkownika. W plikach wynikowych znajdują się wszystkie ramiona, bloki, ziarna i skróty. Zastosowano deterministyczne gzip -n; rozpakowanie zachowuje oryginalny JSON z LAB. Wszystkie 12 testów jednostkowych tych etapów przeszło, oddzielnie pełne próby zweryfikowały zgodność certyfikatu z kontrolowaną etykietą.

```bash
python -B -m unittest -v
python -B r21_d14.py --collector /path/to/otelcol --repeats 12 --loops 4 --out reproduced-d14.json
python -B r21_d15.py --collector /path/to/otelcol --repeats 8 --out reproduced-d15.json
python -B r21_d16.py --repeats 10 --out reproduced-d16.json
python -B r21_d17.py --collector /path/to/otelcol --repeats 8 --out reproduced-d17.json
gzip -dc d14-full.json.gz > d14-full.json
```

[Pomiar D14](d14-full.json.gz), [D15](d15-full.json.gz), [D16](d16-full.json.gz), [D17](d17-full.json.gz). Próby małe oraz pełne korzystają w ramach danego etapu z tego samego ziarna i różnych liczebności; nie traktować ich jako niezależnej potwierdzającej walidacji. Kolejne etapy używają różnych ziaren, lecz podobnego generatora kontrolowanego, nie niezależnych rzeczywistych incydentów.

**Następny kierunek:** utrzymywanie obserwatora jądra między przedziałami z jednoznacznymi barierami, wycena pomiaru według dostępnych niezależnych źródeł, adaptacyjny wybór obserwacji oraz rezerwowanie budżetu dla czułości. Wciąż wymagana jest zamrożona czteroramienna kwalifikacja R21, z pełnym kosztem, rzeczywistym Collectorem, równym wejściem, niezależnymi domenami dowodu i nieotwieranym holdoutem. Nie aktualizować wydania MOON na podstawie wyników D14–D17.
