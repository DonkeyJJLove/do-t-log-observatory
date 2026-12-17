# R21 HDFS: bramka marginesu wczesnego odczytu

## Pytanie badawcze

Czy surowy wynik pewności zamrożonego obserwatora po 4 i 8 wpisach zawiera sygnał, który pozwala wybierać dodatkowe odczyty lepiej niż samo przedłużanie tylko wtedy, gdy głosy v4 i v8 są sprzeczne? Bramka zachowuje istniejące przedłużenie przy sprzeczności. Gdy głosy są zgodne, może również odczytać resztę okna do 24 wpisów, jeśli którykolwiek wczesny wynik znajduje się w wybranym marginesie progu.

## Metoda

Obserwator i próg pochodzą z `models/hdfs-freeze.json` i są kontrolowane skrótami zamrożenia. Kandydatów na margines wybiera się wyłącznie na części TUNE: siatka wyznaczona z kwantyli minimalnej odległości wyniku v4/v8 od zamrożonego progu. Wybierany jest wariant o najmniejszej średniej liczbie odczytów, który spełnia jednocześnie FPR ≤3%, FNR ≤10%, BER ≤10% i czułość ≥90% na TUNE. Po zamrożeniu tej jednej wartości skrypt ocenia ją na TEST. Wynik v24 jest używany do decyzji tylko wtedy, gdy bramka zleciła przedłużenie. Koszt liczy faktycznie dostępne wpisy, także gdy jednostka kończy się przed limitem 24.

Wartości drzewa to częstości klas w liściach, nie skalibrowane prawdopodobieństwa. Margines jest tylko surową miarą odległości od progu. Nie należy interpretować go jako prawdopodobieństwa błędu ani kalibrowanej niepewności.

Po wybraniu bramki na TUNE, diagnostyka TEST porównuje ją również z 1000 losowymi przydziałami tej samej liczby dodatkowych odczytów wśród przypadków, w których wczesne głosy są zgodne. Przypadki z niezgodnymi głosami są zawsze przedłużane w obu wariantach. Losowanie ma stałe ziarno i służy wyłącznie ocenie wartości informacyjnej selektora; nie zmienia bramki ani wyniku głównego.

Drugi wariant estymuje przyrost wartości odczytu. Małe drzewo regresyjne uczy się na pierwszych 60% TUNE, przewidując różnicę poprawności etykiety po zastąpieniu wczesnego głosu v8 wynikiem v24 (−1, 0 lub +1). Dostaje wyłącznie cechy dostępne po 4 i 8 wpisach. Na chronologicznie późniejszych 40% TUNE wybiera się próg zapytania według tych samych bramek jakości i minimalnego kosztu odczytu. Jest to test uczenia selektora w czasie, nie kalibracja prawdopodobieństwa ani niezależna kwalifikacja.

Kolejny wariant rozszerza wejście do 103 cech dostępnych po ośmiu wpisach: wczesne wyniki v4/v8, histogramy typów zdarzeń i przejść, histogram odstępów czasowych oraz czas rozpoczęcia i upływ od początku treningu. Dwa ważone lasy losowe osobno szeregują rozszerzenia korzystne i szkodliwe; ich różnica jest wynikiem wartości netto. Model uczy się na pierwszych 60% TUNE, a próg operacyjny jest wybierany na późniejszych 40%. Dodatkowo raport mierzy trafność rankingu dla 1%, 5% i 10% zapytań w zgodnych głosach. To test hipotezy o selekcji świadomej kontekstu i reżimu czasowego; cechy zegarowe nie stanowią same w sobie dowodu generalizacji.

Wersja z kontrolą budżetu dobiera na tej samej późniejszej części TUNE stały udział zapytań z siatki 1–100%, po czym w każdej próbie wybiera najwyżej ocenione przypadki do tego limitu. Niezgodne wczesne głosy nadal wymuszają przedłużenie. To odróżnia skalowanie kwantylowe od stałego progu wyniku, który może wybierać inną liczbę przypadków po zmianie rozkładu ocen. W tej implementacji ranking jest liczony dla całej ocenianej partii; zastosowanie strumieniowe wymaga osobnego sprawdzenia opóźnienia i sposobu tworzenia partii.

Kolejny pomiar ogranicza ranking do kolejnych partii 1, 16, 64, 256, 512 lub 1024 jednostek, więc selektor nie może wybierać zdarzeń z przyszłych partii. Dla każdej jednostki liczymy czas od jej ósmego zdarzenia do najpóźniejszego ósmego zdarzenia w danej partii. To tylko przybliżenie oczekiwania wynikające z osi czasu archiwum HDFS; nie obejmuje opóźnienia ingestii, inferencji, kolejek ani działania wdrożeniowego.

Osobny regulator szuka najmniejszego wspólnego budżetu, który spełnia punktowe bramki jakości na częściach TUNE przy rozmiarach 16, 64 i 256. Następnie tę samą wartość sprawdza się na TEST w tych i większych partiach. Warunek ma ograniczyć wybór quota zależny od jednego ustawienia partii; nadal nie zastępuje niezależnej próby ani pomiaru opóźnienia produkcyjnego.

Dla partii 64 i 256 wynik rankera jest porównywany z 500 losowymi przydziałami o tym samym budżecie w każdej partii. Losowanie zachowuje wymuszone przedłużenia przy niezgodnych głosach. Porównanie sprawdza, czy selektor wnosi informację przy ograniczeniu do lokalnego okna, a nie tylko przy rankingu całego zbioru.

Raport oblicza też górną granicę oracle: wykorzystuje etykietę oraz wynik v24, by wskazać ex post te zgodne wczesne głosy, których przedłużenie poprawiłoby decyzję. Oracle nie jest wykonalnym selektorem ani wynikiem metody. Odpowiada jedynie na pytanie, jaki pułap jakości i kosztu daje sama akcja „przedłuż do v24”, gdyby idealnie znać zysk każdego zapytania.

## Ograniczenia i status

Zbiór TEST HDFS został otwarty i wykorzystany w poprzedniej analizie granicy bramki. Dlatego niniejsze uruchomienie jest **post-hoc rozwojową diagnostyką**, a nie niezależnym R21 potwierdzeniem, prerejestrowanym testem ani dowodem przewagi. Wyniki służą wyłącznie ocenie, czy wczesny margines jest obiecującym sygnałem do przyszłej próby na nowym, zamrożonym zbiorze. Brak spełnienia bramek na TUNE albo brak oszczędności odczytów należy raportować jawnie.

Skrypt nie zmienia opublikowanych progów, modeli ani historycznych wyników. Odtwarza surowe archiwum HDFS z kontrolą SHA-256, stosuje zapisany model i zapisuje pełny JSON wyniku. Nie używa MOON ani danych operacyjnych.

## Odtworzenie

```bash
python -m pip install -r requirements.txt
python -m unittest test_r21_probability_gate -v
python r21_hdfs_probability_gate.py --cache data --workdir runs/r21-gate --output runs/r21-gate/result.json
```

Publiczny workflow GitHub Actions wykonuje to samo badanie na runnerze i zachowuje JSON jako artefakt `r21-hdfs-margin-gate`. Pobranie HDFS może zależeć od dostępności Zenodo. W raporcie należy zachować identyfikator uruchomienia workflow oraz skróty archiwum i obserwatora umieszczone w JSON.
