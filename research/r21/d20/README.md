# R21-D20 — reinwestowanie budżetu odczytu przy źródłowym poświadczeniu efektu

**Status: kontrolowane doświadczenie na nowym materiale rozwojowym, nie finał R21.** Kontynuuje D19. Celem jest odróżnienie faktycznej oszczędności odczytów od prostego przyspieszenia klasyfikatora: czy przy dokładnie ograniczonym budżecie ponownego czytania danych wyżej położone źródło zwiększa udział poprawnych rozstrzygnięć? Dalej obowiązuje zamknięta granica wykonania D19; źródłowy sygnał nie jest autonomicznym dowodem z niezależnej domeny.

Nowe ziarna 202612172001 i 202612172002, 800 nominalnych i 800 DRIFT rzeczywistych kontrolowanych operacji plikowych, 8 sparowanych losowo uporządkowanych bloków na limit, rzeczywisty Collector v0.167.0. Dwa wybrane z góry limity dodatkowego odczytu: 32768 i 131072 bajtów **per sesja**. Limitu nie można przekroczyć: przy braku budżetu na następny fragment dokładny odczyt zwraca stan nierozstrzygnięty, nie zgaduje. Komparator najpierw sprawdza poprawność dyspozycji, potem długość obu otwartych plików (różnica długości jest dowodem zmiany), porównuje odpowiednie fragmenty bajtów do ustalenia różnicy albo pełnej równości. Warianty źródłowe używają poświadczeń D19 i tego samego dokładnego odczytu zastępczego w tym samym limicie. Obliczenie prawdy końcowej na rzeczywistym pliku nie korzysta z pokwitowań.

Sześć ramion: strumieniowy bez transportu, strumieniowy z Collectorem, źródłowy w dwóch rundach z Collectorem, źródłowy z jedną wspólną transmisją dwóch różnych pokwitowań (pochodzenie 1 i odczyt zastępczy 3, oddzielne klucze i nonce), niezależnie zaimplementowane grupowane zużycie tej samej informacji w tym samym transporcie, oraz bezpośrednia transmisja HTTP wspólnej paczki. Dwa pokwitowania można połączyć, ponieważ brak sygnału jest znany **przed nadaniem** w tym kontrolowanym modelu; nie odzwierciedla to awarii dostarczenia po nadaniu. To źródła w jednym procesie i w tej samej domenie zaufania. Nie jest to dowód niezależności źródeł. Przekroczenie limitu albo błędna wydana decyzja przerywa pomiar. Wyniki punktowane: abstencja = 0, zero punktów za błędną decyzję.

Limit dotyczy tylko dodatkowego odczytu bajtów efektu; nie limituje wyjściowego działania aktora, odczytów polityki, operacji metadanych, CPU, RSS, sieci ani pozostałych wymiarów R21. W raporcie są osobno koszt aktora, odczyty polityki, bajty odczytów efektu, liczba fstat, payload, CPU i wall-time. Wspólny reset i oracle wyłączono z mierzonej ścieżki. Nie zmierzono pełnego peak RSS, nagłówków transportu i kosztów kernelowych. Pełna kwalifikacja wymaga wszystkich wymiarów i niezależnej oceny, niezależnie od wielkości zysku.

## Odtworzenie

Linux, Python 3.13.5, NumPy 2.3.5, wcześniej przypięty Collector. Używać wyłącznie izolowanego środowiska testowego.
```bash
PYTHONPATH=../d14-d17:../d19 python -B -m unittest -q
PYTHONPATH=../d14-d17:../d19 python -B r21_d20.py --collector /path/to/otelcol --n 800 --repeats 8 --out reproduced-d20.json
```

## Twierdzenie warunkowe — granica informacji dla równości

W modelu dokładnego odczytu dwóch równych rozmiarem ciągów bajtów, bez wiarygodnego dodatkowego źródła wiedzy o ich zawartości, negatywnego certyfikatu zmiany nie można poprawnie wyprowadzić z częściowego odczytu, jeżeli istnieje choć jedna nieporównana pozycja mogąca się różnić. Dowód: dwa stany różniące się wyłącznie w tej pozycji mają identyczne dotychczasowe obserwacje, ale przeciwne odpowiedzi na pytanie o równość. Każdy algorytm dający ten sam definitywny werdykt w obu stanach jest błędny w jednym z nich. Dla dowodu równości musi zatem wykluczyć wszystkie takie alternatywy, a w przeciwnym razie abstynować. Jeśli referencyjna zawartość jest już znana, wystarcza odczyt każdego potencjalnie zmiennego bajtu drugiego ciągu; gdy nie jest znana i brak wspólnego wiarygodnego inwariantu, trzeba porównać obie zawartości. To nie jest twierdzenie o średniej wydajności, próbkowaniu dopuszczającym błędy, kryptograficznym skrócie uzyskanym niezależnie ani o dowolnych systemach plików.

Zaufane pokwitowanie źródłowe może zmienić klasę informacyjną: dostarcza bit równości przy wykorzystaniu danych już przetwarzanych przez wykonawcę. To nie oznacza zerowego kosztu wytworzenia i transmisji ani prawdziwości dowolnego pokwitowania; wymaga wcześniej zdefiniowanego i wymuszonego modelu zaufania. Gdy granica źródła jest dostępna obu rozwiązaniom, ta sama informacja pozwala także silnej referencji usunąć nierozstrzygalność. D20 mierzy zatem warunkową przewagę **architektury pozyskiwania informacji nad samym odczytem**, nie ogólną przewagę inteligencji ani algorytmu nad równoważnie poinformowanym komparatorem.

## Wyniki D20 — LAB-DEBIAN, 17.12.2026

| Przydział / limit | Odczyt przez Collector | Poświadczenie źródłowe przez Collector | Różnica | Czułość źródłowa z abstencją |
|---|---:|---:|---:|---:|
| Nominalnie, 32 KiB | 606/800 (75,75%) | 785/800 (98,125%) | +22,375 pp | 96,90% |
| DRIFT, 32 KiB | 561/800 (70,125%) | 752/800 (94,0%) | +23,875 pp | 88,89% |
| Nominalnie, 128 KiB | 714/800 (89,25%) | 790/800 (98,75%) | +9,50 pp | 97,67% |
| DRIFT, 128 KiB | 701/800 (87,625%) | 778/800 (97,25%) | +9,625 pp | 94,44% |

Wszystkie wydane decyzje we wszystkich ramionach były prawidłowe; każda sesja trzymała limit dodatkowego odczytu. Przy 32 KiB 179 i 191 par rozstrzygnięte wyłącznie przez źródłowego kandydata, 0 par wyłącznie przez komparator odczytowy. Diagnostyczny (post-hoc, kontrolowany zbiór rozwojowy) dokładny jednostronny McNemar: p=1,3051e-54 i p=3,1862e-58; diagnostyczne dolne jednostronne granice BCa 99% dla różnicy 19,125 i 20,5 pp, obliczone bramką D18, ziarno 202612172004, 50 000 replikacji jednostek (nie bloków powtórzeń). Nie są to wyniki niezależnej próby potwierdzającej. Dla DRIFT przy 32 KiB czułość poniżej 90%: brak pełnej kwalifikacji jakości nawet w tej konfiguracji.

Mediana sparowanej redukcji CPU w tym samym torze Collectora przy 32 KiB wyniosła 13,84% nominalnie i 4,64% przy dryfie (5/8 i 6/8 korzystnych bloków); wall-time 7,79% i 3,53%. Wobec strumieniowego odczytu bez transportu koszt CPU wzrósł 2,44% i 3,38%. Payload do Collectora wzrósł 24,64% i 32,93% wobec samego odczytu. Połączenie dwóch kopert w jednej transmisji zmniejszyło liczbę POST z 16 do 8 i oszczędziło CPU względem dwóch rund 3,85% i 7,57%. Wydajność grupowanej implementacji źródłowej zmienia się zależnie od alokacji, ale **wynik jakościowy i liczba odczytów są identyczne we wszystkich czterech wariantach źródłowych**. Przy +22–24 pp wobec odczytu przewaga wobec równie poinformowanej referencji wciąż wynosi 0 pp.

Pełny raport [d20-full.json.gz](d20-full.json.gz), SHA256 rozpakowanego JSON `08700c9e3da48219ef2b327c6540371af87d94164deca4ef688bd1e755c8b385`. Dwa testy jednostkowe zaliczone, w tym wczesna i późna zmiana, granica budżetu i dowód różnicy długości. Wykazano przewagę komponentową wynikającą z innego położenia informacji w systemie, a nie pełny dowód R21.
