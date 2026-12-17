# R21-D6C — faktoryzacja obliczeń na rzeczywistych logach HDFS

**Status: odtwarzalny pomiar rozwojowy na historycznym zbiorze HDFS; nie kwalifikacja R21 ani benchmark całego systemu MOON/OpenTelemetry.**

## Metoda

Oryginalny pełny obserwator oblicza wszystkie trzy soczewki A, B, C i błędy odwzorowań dla każdego bloku, po czym zamrożone drzewo wybiera liść. D6C wykorzystuje dokładną równoważność dwóch wejść: identyczna uporządkowana sekwencja zakodowanych komunikatów (z identycznym paddingiem) implikuje identyczne soczewki A (histogram) i C (przejścia). Dla każdej takiej klasy liczymy raz zależne wyłącznie od niej odwzorowania i cykl domknięcia. Soczewka B nadal korzysta z indywidualnych odstępów czasowych i czasu trwania; materializujemy ją w momencie, gdy drzewo wymaga cechy od niej zależnej. Tożsamość klasy jest porównywana bajtowo, bez probabilistycznego skrótu. Kandydat zachowuje kolejność i progi drzewa oraz wszystkie jego wagi.

W modelu arytmetyki rzeczywistej faktoryzacja zachowuje każdą wartość obliczanej cechy, a pozostałe cechy nie są używane przez odwiedzaną ścieżkę drzewa. Ponieważ numeryczna implementacja wykorzystuje BLAS i float32/64, równoważność wartości wyjściowych sprawdzamy bez tolerancji na każdym rzeczywistym bloku; nie wyprowadzamy uniwersalnej gwarancji bitowej dla każdej platformy.

Wszystkie pięć ramion dostaje te same kompletne przygotowane tablice i zamrożony model HDFS. Silna referencja `eager_factorized` ma dokładnie tę samą faktoryzację, ale oblicza wszystkie cechy używane przez drzewo dla wszystkich jednostek. `lazy_factorized` oblicza wyłącznie cechy odwiedzanych ścieżek. W pomiarze CPU uwzględniono budowę grup, konstrukcję cech i klasyfikację; ładowanie archiwum, parsing, przygotowanie wejścia i trening są wspólne i poza tym pomiarem. Odczyty zdarzeń nie są redukowane.

## Wynik

Na LAB-DEBIAN, z NumPy 2.3.5 oraz pojedynczym wątkiem BLAS, pobrano HDFS_v1.zip o przypiętym SHA-256 `04f919f2185821f23f045dca611a7586429bdabc601bd7b43f30005f8e289b01` i odtworzono 71 552 jednostki z 11 175 629 źródłowych wierszy. Model SHA-256: `f42cbd890520c3750d34dadf3d3a8c626defc5360dd7a6912c2acf92fe1a06a0`. Chronologiczny TUNE 6 402 jednostki, TEST 14 312 — oba wcześniej dostępne.

| Próba | Zdarzenia | Mediana sparowanej oszczędności CPU vs oryginał | vs eager_factorized | Min vs eager_factorized | powtórzenia | rozbieżności wartości wyjściowych |
|---|---:|---:|---:|---:|---:|---:|---:|
| TUNE | 111 715 | 77,79% | 29,77% | 2,14% | 16 | 0 |
| TEST | 219 037 | 80,83% | 40,99% | 26,76% | 32 | 0 |

W TEST 14 312 bloków tworzyło 502 klasy identycznych sekwencji tokenów. Liczba wywołań residuali liczonych dla jednostek (w tym dla reprezentantów grup) spadła z 58 754 w silnej referencji do 1 506, o 97,44%; B była obliczana dla 14 265 jednostek. Mediana CPU: 31,423 ms oryginał, 9,933 ms eager_factorized, 5,896 ms lazy_factorized. To agregaty powtórzeń tego samego zestawu, nie niezależne sesje statystyczne ani p99 per event. Kolejność pięciu ramion tasowano w każdej rundzie; wszystkie zmierzone wartości są w JSON. FPR i FNR pozostały takie jak dla zamrożonego pełnego dekodera: 103/14 091 (0,731%) i 0/221, bez zmieniania klasyfikatora.

## Granica interpretacji

Wcześniejszy D4 na TUNE zachował decyzje i pominął jedynie 9 z 111 715 odczytów, zużywając więcej CPU. D4I z metadaną zamkniętego bloku także oszczędził 9 odczytów przed kosztem 6 402 odczytów metadanej. D5 dobrany na TUNE z redukcją 38,45% na TEST oszczędził 31,00% logicznych odczytów, lecz przeoczył 39/221 anomalii (FNR 17,65%). Nie spełnia bramki jakości. D6C wykazał osobną właściwość: istotnie mniej kosztu obliczeń przy identycznym wyniku pełnej analizy. Nie wykazał bezstratnego ograniczania liczby czytanych logów, przyrostu poprawnych rozstrzygnięć w pełnym budżecie ani skuteczności tropienia AI.

## Odtworzenie

```bash
python prepare.py --cache data-cache --out data hdfs
python r21_d6c_factorized.py --data data --models models --role tune --repeats 16 --output tune.json
python r21_d6c_factorized.py --data data --models models --role test --repeats 32 --output test.json
```

[Runner](../r21_d6c_factorized.py) · [komplet pomiarów](../reports/r21-d6c-development.json). Wyniki CPU zależą od środowiska; należy odtworzyć przede wszystkim tożsamość wyjścia i porównanie sparowane. R21 finalny holdout pozostaje zamknięty. Przeniesienie mechanizmu do Łosia wymaga osobnego zastosowania na jego rzeczywistej ścieżce obliczeniowej, zachowania logów i pomiaru na MOON.
