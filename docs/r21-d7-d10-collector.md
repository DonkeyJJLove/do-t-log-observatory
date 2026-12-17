# R21-D7–D10 — od kosztu cechy do kosztu toru z prawdziwym Collectorem

**17 grudnia 2026. Wyniki rozwojowe na już znanym HDFS TEST — nie kwalifikacja R21.**

## Pytanie i zakres

D6C wykazał oszczędność czasu CPU analityka na kompletnych, przygotowanych
wektorach HDFS. D7 sprawdza, czy pozostaje ona po doliczeniu kosztu rzeczywistego
OpenTelemetry Collector i odbiorcy. D8 krzyżuje typ odbiorcy z typem analityka,
żeby rozdzielić wkład transportu, dekodowania i semantyki. D9 bada materializację
tylko potrzebnych pojedynczych cech czasowych; D10 bada tę zmianę w tym samym
torze z wektorowym odbiorcą po obu stronach porównania.

Wszystkie ramiona porównania otrzymują dokładnie te same przygotowane 24-elementowe
wektory kodów i czasów, tę samą kolejność i ten sam zamrożony klasyfikator.
TUNE i późniejszy historyczny TEST są znanymi alokacjami rozwojowymi. Nie jest
to analiza surowego wejścia w czasie rzeczywistym, test odporności na
utratę sieci ani klasyfikacja działań AI.

## Realny tor

W odizolowanym środowisku Linux/WSL2 uruchomiono oficjalny binarny
OpenTelemetry Collector 0.167.0, zweryfikowany względem SHA-256:
`e8a6ff7207221f7db70772c3eb9fdacee8d90153c8809fb34cfc2bf3037b02b2`
(archiwum linux amd64) i
`dff957fc7b30ba9dbd778cb2703338c8fdf002b31b07d5b4b5fdc5b79f99d449`
(plik wykonywalny). [Oficjalne wydania](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.167.0).
Konfiguracja OTLP/HTTP JSON: każdy rekord zawiera identyfikator kolejności
i binarny wektor jednostki jako bytesValue. Eksporter otlp_http (JSON, bez
kompresji, bez kolejki i ponowień) dostarcza rekordy odbiorcy lokalnemu.
Każdy blok sprawdza kompletność, duplikaty, zakres identyfikatorów,
identyczność obu macierzy wejściowych i wszystkich wartości wyjściowych.
Proces Collectora kończy się po eksperymencie; nie zmieniono usług,
dzienników ani instalacji MOON. Nie korzystano z Dockera, do którego agent
LAB nie miał uprawnień. Binarny tor jest realny, ale nie jest obrazem
kontenerowym przypiętym w wymaganym manifeście kwalifikacji R21.

Przygotowanie surowych danych i kodowanie wejściowych ramek OTLP wykonano
przed pomiarem. Wspólne ramki są niezmienne między ramionami. Mierzone
są CPU procesu Python (wysyłka, odbiór, dekodowanie, walidacja, analityk)
plus CPU procesu Collector (utime+stime z /proc/PID/stat), oraz czas ścienny od
wysyłki do zakończenia decyzji i jej kontroli. Jeden wątek BLAS i GOMAXPROCS=1
we wszystkich ramionach. Collector działa w stanie rozgrzanym, a pomiar
wyłącza start i zakończenie procesu. Nie obejmuje trwałego magazynu,
produkcyjnego TLS, kolejki, retransmisji, kosztu operatora ani pełnego
wektora budżetu R21. Zegar CPU Collectora ma kwant 10 ms; grupy po sześć
przejść zwiększają rozdzielczość pomiaru. Kolejność ramion losowana w każdym
bloku z ziarnem 20261217. Osobne mediany czasu i mediana sparowanych względnych
oszczędności nie muszą dawać dokładnie tego samego ilorazu.

## D7 i D8 — kontrola silnego komparatora

D7: 14 312 jednostek, 219 037 zdarzeń w pełnych przygotowanych wektorach,
24 bloki po 6 przejść na ramię. Zero rozbieżności wejść i prawdopodobieństw.
Mediana sparowanej oszczędności CPU analityka wynosi 76,61% wobec
pierwotnej implementacji i 38,32% względem eager z faktoryzacją. Po doliczeniu
kosztu toru jest to odpowiednio **18,99%** (24/24 bloków) oraz **3,68%**
(20/24 bloków; minimum −4,14%). Czas ścienny zmniejszył się o 21,65%
względem pierwotnego analityka i o 2,94% względem silnego eager
(19/24 bloków). Nie wolno utożsamiać oszczędności analityka z oszczędnością
Collectora ani całej aplikacji.

D8: w każdej paczce odbiorca konwertuje binarne rekordy poprzez jeden
strukturujący widok NumPy i wektorowe przypisanie do macierzy. Dekodowanie
base64, pełna walidacja długości, duplikatów i indeksów zostają zachowane.
Sześć testów sprawdza kolejność, złą długość i base64, indeks poza zakresem,
duplikaty wewnątrz i pomiędzy paczkami oraz brak mutacji przy odrzuconej
paczce w wektorowym wariancie. W 24 blokach historycznego TEST:

| Kontrast | Mediana sparowanej oszczędności łącznego CPU | Bloki dodatnie |
|---|---:|---:|
| row-eager → row-lazy | 5,74% | 23/24 |
| row-eager → vector-eager | 17,91% | 24/24 |
| row-lazy → vector-lazy | 17,62% | 24/24 |
| row-eager → vector-lazy | **21,14%** | 24/24 |
| vector-eager → vector-lazy | **5,03%** | 20/24 |

W porównaniu całej zmiany z row-eager najniższa oszczędność CPU to 11,59%,
mediana zmniejszenia czasu ściennego 24,59%. W najmocniejszym kontrastowym
ramieniu vector-eager minimum oszczędności CPU jest ujemne (−7,55%).
Rozróżnienie jest zasadnicze: usprawnione przyjmowanie danych można
zastosować także w komparatorze.

## D9 — dokładna faktoryzacja pojedynczej cechy czasowej

B jest wektorem 11 statystyk: dziewięć liczebności odstępów, liczba
obserwacji i długość jednostki. Jeśli drzewo pyta wyłącznie o jeden
przedział odstępów, podział wszystkich odstępów na wszystkie przedziały
jest nadmiarowy. Dla przedziału o indeksie j warunek
`searchsorted(bounds, dt, side="left")==j` jest dokładnie równoważny
`dt > bounds[j-1] && dt <= bounds[j]` (bez dolnego albo górnego
ograniczenia na skrajach). Liczy się tylko te pary, które nie są paddingiem.
Dzielenie przez szerokość okna i konwersja float32 pozostają identyczne.
Dla pozostałych dwóch cech zachowano oryginalną formułę. Jeżeli drzewo
wymaga pełnej B w funkcji residual, wywołuje dotychczasowe obliczenie B.
Kandydat nie zmienia drzewa, danych, kolejności przejść ani parametru progu.
Test granic wszystkich przedziałów oraz mieszanych pełnych i częściowych
odczytów porównał każdą wartość z oryginalnym `lenses`.

| CPU analityka (historyczny TEST: 48 bloków po 8 przejść) | Mediana |
|---|---:|
| eager-factorized | 10,762 ms |
| lazy-factorized (D6C) | 6,572 ms |
| lazy-time (D9) | 4,302 ms |

Mediana sparowanej oszczędności CPU wobec dotychczasowego D6C
**34,11%** (minimum 24,94%, 48/48 bloków dodatnich), wobec
eager-factorized **59,83%** (minimum 51,05%, 48/48 dodatnich).
Przy 14 312 jednostkach D6C obliczał kompletny wektor B dla 14 265;
D9 nie obliczył żadnego kompletnego B dla pojedynczej jednostki w fazie
zapytań drzewa, zamiast tego wykonał 14 265 zapytań skalarnych.
Konstruktor D6C/D9 nadal buduje A, B i C dla 502 reprezentantów dokładnych
grup tokenowych; licznik `full_time_view_rows` dotyczy tylko późniejszych
odczytów B. Nie pominięto fizycznych obserwacji.
Identyczne wszystkie prawdopodobieństwa: digest
`ea6c9bb9ab36df459a7126daabb6d3d77b8a09d1c96d215e7f832dde9eb10499`.

## D10 — końcowa kontrola tego etapu

W D10 każde ramię używa już tego samego wektorowego odbiorcy D8, więc
wynik nie wynika z porównania z celowo wolniejszym dekodowaniem.
Historyczny TEST, 24 bloki po 6 przejść, 14 312 jednostek i zero różnic
wejściowych lub wynikowych:

| Ramię | Mediana łącznego CPU | Mediana czasu ściennego |
|---|---:|---:|
| vector-original | 108,20 ms | 98,68 ms |
| vector-eager | 91,74 ms | 80,94 ms |
| vector-lazy (D6C) | 87,31 ms | 76,23 ms |
| vector-lazytime (D9) | 84,13 ms | 73,61 ms |

Mediana sparowanej oszczędności łącznego CPU D10 względem pierwotnego
analityka wynosi **23,23%** (24/24 bloków), względem eager z faktoryzacją
**8,01%** (23/24; minimum −3,81%), względem D6C **4,02%** (20/24;
minimum −2,78%). Względem tych samych trzech referencji czas ścienny
zmniejszył się o 26,28%, 7,55%, 4,56%. Wkład nowej optymalizacji pozostaje
mierzalny również przy wspólnym sprawnym odbiorcy; wielkość zysku jest
dużo mniejsza niż w samej klasyfikacji. Nie wykazano, że system
wykonujący więcej obserwacji w uzyskanym budżecie podejmuje lepsze decyzje.

## Granica naukowa

W każdym wariancie TEST klasyfikator wydaje 14 312 decyzji, z 103
fałszywymi pozytywami (0,731% wśród 14 091 negatywnych) i 0 fałszywymi
negatywami (wśród 221 pozytywnych). To nie jest poprawa detekcji. Warunek
R21 +10 punktów procentowych poprawnych rozstrzygnięć nie jest w ogóle
osiągalny dla tego zamrożonego pełnego klasyfikatora przy tych samych
jednostkach i budżecie pozwalającym mu zakończyć analizę: maksymalna
możliwa poprawa do idealnej klasyfikacji to 103/14 312 = 0,720 pp.
Dalsza optymalizacja tej samej funkcji nie może usunąć tego ograniczenia.
Nie należy celowo osłabiać komparatora, żeby stworzyć przestrzeń dla
efektu. Kolejne badanie skuteczności wymaga niezależnie adjudykowanych
scenariuszy, w których istnieje rzeczywista nierozstrzygniętość przy
zamrożonym budżecie, a dodatkowy odczyt wnosi rozstrzygającą informację.
Ostateczne 400+ niezależnych jednostek i cztery ramiona R21 pozostają
nieotwarte. Wyniki wszystkich prób, również ujemne różnice czasowe,
pozostają w raportach.

## Odtworzenie

Przygotuj HDFS według istniejącego [przepisu D6C](r21-d6c-factorized-computation.md).
Pobierz i zweryfikuj oficjalne archiwum Collector z podanego wydania.
Uruchom w katalogu repozytorium (Python, NumPy, threadpoolctl):

```bash
python -B -m unittest -v test_r21_d8_vector_ingest test_r21_d9_lazy_time
python -B r21_d7_collector.py --data data --models models --collector /path/to/otelcol --role test --repeats 24 --loops 6 --output d7-test.json
python -B r21_d8_vector_ingest.py --data data --models models --collector /path/to/otelcol --role test --repeats 24 --loops 6 --output d8-test.json
python -B r21_d9_lazy_time.py --data data --models models --role test --repeats 48 --loops 8 --output d9-test.json
python -B r21_d10_collector_lazy_time.py --data data --models models --collector /path/to/otelcol --role test --repeats 24 --loops 6 --output d10-test.json
```

D7–D10 nie mają dostępu do nowych etykiet w czasie klasyfikacji. Raporty
zawierają konfigurację, skróty, wyniki i wszystkie blokowe pomiary.

### Materiał maszynowy

- D7: [TUNE](../reports/r21-d7-tune.json), [TEST](../reports/r21-d7-test.json).
- D8: [TUNE](../reports/r21-d8-tune.json), [TEST](../reports/r21-d8-test.json).
- D9: [TUNE](../reports/r21-d9-tune.json), [TEST](../reports/r21-d9-test.json).
- D10: [TUNE](../reports/r21-d10-tune.json), [TEST](../reports/r21-d10-test.json).

Środowisko: Linux x86_64, Python 3.13.5, NumPy 2.3.5, threadpoolctl 3.6.0.
SHA-256 przygotowanych plików: hdfs.npz
`e920babec2de680b3a27b54168f66a7266b3caf113ab4b8dad3457e15e2c5ae8`;
hdfs-key.npz
`2ebc4d4212e8c7bcc84ec02b38abf6f87cd4c41f7cc4324a03cf9f659d0b18ac`.
W TUNE D7 wykonano najpierw 2 próbne bloki; wykryto opóźnienie obsługi TCP
na lokalnym odbiorcy i zastosowano TCP_NODELAY wspólnie we wszystkich
ramionach, a pomiary grupowano w bloki. Próba techniczna nie jest częścią
właściwej serii i nie uzasadnia twierdzenia o przewadze. Nie zmieniano
już kodu D7, D8 ani D9 po odpowiednich TUNE przed uruchomieniem historycznego
TEST. D10 uruchomiono tym samym skryptem na TUNE i TEST bez zmiany kodu.

Regresja: wszystkie 25 testów repozytorium zaliczone w izolowanej venv.
Pierwsze wykonanie miało jeden błąd importu scikit-learn (brak zależności
w dotychczasowym środowisku pomiarowym); po instalacji przypiętych
requirements.txt w tymczasowej venv pełny zestaw przeszedł bez zmian kodu.
Nie jest to regresja pakietu Windows MOON.
