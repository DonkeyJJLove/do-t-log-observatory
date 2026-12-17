# R21-D27 — dokładny semantyczny klasyfikator historii transakcji

**Status: development; publiczne etykiety, brak ślepego holdoutu i kwalifikacji R21.** 17 grudnia 2026. Cel: domknąć przypadki, których lokalny dowód D26 nie mógł rozstrzygnąć, unikając redundantnych liniowych uporządkowań. Zewnętrzny materiał: 102 historie etcd/Jepsen, 8523 operacji, 79 nieliniaryzowalnych i 23 liniaryzowalne; przypięte źródło Porcupine 97cd067defd99df172053ba7f4ca5bbae57fe446 i manifest D26. Nie są to zdarzenia Windows ani potwierdzone działania AI.

## Dowód redukcji

Stan dokładnego przeszukiwania to (zbiór wykonanych operacji, wartość rejestru). Różne prefiksy prowadzące do tego samego stanu mają to samo dopuszczalne rozwinięcie. Porządek czasu: a poprzedza b wtedy i tylko wtedy, gdy end(a)<start(b). Po posortowaniu po zakończeniu gotowość można sprawdzać jednocześnie dla wszystkich operacji: niech e będzie najwcześniejszym zakończeniem wśród pozostałych operacji. b jest gotowa iff start(b)<=e. Prekomputacja masek indeksu startu wymaga sortowania i jednego przejścia, zamiast ponownego badania wszystkich relacji dla każdego stanu.

1. Obserwacja zawsze niemutująca (read, nieudany CAS, CAS x→x) z prawdziwym warunkiem w bieżącym stanie, której poprzednicy już zaszli, może zostać wykonana natychmiast. Gdy istnieje poprawne rozwinięcie, przeniesienie tej obserwacji na początek nie zmienia stanu dla innych operacji; jej poprzednicy są już wykonani, a przeniesienie przed wcześniejsze operacje nie narusza jej następców. Nie dotyczy zapisu tej samej bieżącej wartości ani niepewnego CAS, który akurat nie zmienia stanu, ale może zmienić go później.
2. Dwie gotowe operacje o identycznej funkcji przejścia i warunku można kanonizować do tej z wcześniejszym end. W poprawnym rozwinięciu rozpoczynającym się późniejszą, zamiana ich dwóch pozycji nie zmienia stanu; następniki operacji kończącej się później są podzbiorem następników kończącej się wcześniej. Obie mają poprzedników już wykonanych. Wystarczy zatem jedna reprezentantka klasy przy danym stanie. Zachowujemy dokładne identyfikatory w świadku dodatnim.
3. D26 wystawia konieczny świadek sprzeczności albo abstencję. Gdy nie wystawia dowodu, uruchamiamy dokładną kanonizację. Każda historia jest poprawna, sprzeczna albo nierozstrzygnięta po wyczerpaniu limitu stanów. Limit nie jest dowodem bezpieczeństwa. Wynik dodatni posiada świadek: pełna kolejność identyfikatorów sprawdzana przez osobny replay. Wynik ujemny pochodzi z lokalnego certyfikatu D26 lub wyczerpania dokładnego przestrzeniowego DFS; pełny niezależny dowód maszynowy wyczerpania pozostaje otwarty.

## Wynik

Pierwszy pilot, limit 20 000 stanów/historię, jedno powtórzenie: plain 99/102 (3 abstencje), greedy 101/102 (1), canonical i hybrid 102/102. Kod pilota i jego wynik są zachowane. Po obserwacji wyniku zoptymalizowano wspólny dla ramion indeks gotowości oraz podniesiono limit do 200 000; nie jest to finalny holdout. 10 sparowanych bloków w losowej kolejności, wspólne wejście, pomiar budowy indeksu i skanu/DFS, parser poza pomiarem. Odrębne wykonanie Python 3.12.16 Linux.

| Ramię | Poprawne / 102 | Błędne | Abstencje | Odwiedzone stany DFS | Mediana CPU |
|---|---:|---:|---:|---:|---:|
| D26 | 64 | 0 | 38 | 0 | 10,66 ms |
| plain (indeks gotowości + memoizacja) | 102 | 0 | 0 | 372810 | 1592,44 ms |
| greedy (także legalne obserwacje) | 102 | 0 | 0 | 101168 | 316,37 ms |
| canonical (także symetria przejść) | 102 | 0 | 0 | 46391 | 127,86 ms |
| hybrid (D26 + canonical) | 102 | 0 | 0 | 37207 | 125,60 ms |

79/79 naruszeń rozstrzygniętych, 23/23 historii liniaryzowalnych z prawidłowo odtworzonym świadkiem. Sparowana mediana oszczędności hybrid: 92,10% wobec plain, 58,66% wobec greedy, 2,04% wobec canonical (7/10 wygranych). To nie jest poprawa jakości nad najsilniejszą referencją, która też rozstrzyga wszystko. Limit stanów nie gwarantuje identycznego pełnego wektora kosztów. Niezależny mały checker topologiczny: 12 000 historii (6213 poprawnych, 5787 niepoprawnych), zero rozbieżności dla wszystkich czterech dokładnych wariantów. 5/5 testów.

## Odtworzenie

Z katalogu d26 pobierz publiczne historie przez fetch_sources.py. 
```bash
PYTHONPATH=../d26 python -m unittest -v test_r21_d27
PYTHONPATH=../d26 python r21_d27.py --cap 200000 --repeats 10 --out d27-reproduced.json
PYTHONPATH=../d26 python r21_d27_pilot.py --cap 20000 --repeats 1 --out d27-pilot-reproduced.json
```
Zewnętrzne porównanie Go: pobierz przypięty upstream wraz z jego zasobami visualization i pełnym zbiorem testów, skopiuj porcupine_d27_test.go pod nazwą `d27_bench_test.go`, zostaw zestaw 102 historii z manifestu w test_data/jepsen; uruchom `GOMAXPROCS=1 go test -c -o d27.test` i testy `./d27.test -test.run=^TestEtcdJepsen`. Następnie `PYTHONPATH=../d26 python compare_porcu.py --upstream /path/to/porcupine --repeats 20`. Skrypt losuje kolejność i mierzy CPU pełnego sprawdzenia wspólnych, wcześniej sparsowanych historii; różne języki oznaczają porównanie implementacji, nie bezpośrednio samych algorytmów. Nie umieszczamy w repo obcego kodu ani logów, jedynie własny adapter.

## Rzeczywista referencja zewnętrzna — LAB-UBUNTU

Skompilowano publiczny, przypięty Porcupine z niezmienionym checkerem, oryginalnym modelem etcd i parserem upstream; własny adapter wyłącznie mierzy wywołania CheckEvents. Wszystkie pliki źródłowe weryfikowane Git blob i SHA256, patrz upstream-manifest.json. Pierwsze dwie kompilacje nie powiodły się (brak zasobów embed visualization, następnie funkcji pomocniczej w visualization_test.go); oba braki uzupełniono z tego samego commitu. Trzecia kompilacja i oryginalne testy EtcdJepsen: PASS. Go 1.22.2, Python 3.12.3, Linux WSL2 LAB-UBUNTU, GOMAXPROCS=1. 20 bloków z randomizacją kolejności, to samo 102 historie, parser poza pomiarem, wszystkie koszty budowy indeksu i skanu włącza się w CPU. Mierniki CPU procesu Go obejmują wątki, czas ścienny osobno. Nie wliczają kosztu pozyskania danych, procesu startowego, transportu ani pamięci.

| Implementacja | Poprawne / 102 | Błędy, abstencje | Mediana CPU | Mediana wall-time | Sparowana redukcja CPU vs Porcupine |
|---|---:|---|---:|---:|---:|
| Porcupine Go, rzeczywisty CheckEvents | 102 | 0, 0 | 337,02 ms | 348,91 ms | — |
| canonical Python | 102 | 0, 0 | 105,36 ms | 109,73 ms | 68,59% (20/20) |
| hybrid Python | 102 | 0, 0 | 118,43 ms | 122,47 ms | 64,83% (20/20) |

Na LAB-UBUNTU canonical jest najlepszym ramieniem według mediany CPU; dodanie D26 kosztuje, choć zmniejsza stan DFS. W poprzednim środowisku hybrid miał nieznaczną przewagę; nie twierdzimy, że zawsze opłaca się łączyć oba sprawdzania. Wybór canonical jako domyślnego, sprawdzanego solvera wynika z porównania z rzeczywistym checkerem w LAB-UBUNTU. Różne języki i strategie to porównanie całych implementacji na wąskim zadaniu, nie abstrakcyjny ranking algorytmów. Wspólny znany zbiór, brak pełnych kosztów, danych niewidzianych i +10 pp jakości względem najlepszego checkera. Porcupine nie jest OpenTelemetry. Nie jest to dowód przewagi operacyjnej Łosia ani atrybucji AI. SHA256 rozpakowanego wyniku: be62498d0fd50f9b4ad474e11593bc9366d7551d22c49855859316daea139336.
