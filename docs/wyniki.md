# Wyniki badań na dziennikach systemowych

## Pytanie i porządek dowodów

W L1 pytaliśmy, ile wpisów można pominąć, zachowując decyzję większości trzech modeli patrzących na pierwsze 4, 8 i 24 zdarzenia. W L2 pytaliśmy, ile można pominąć, zachowując decyzję samego modelu z horyzontem 24 wpisów. Głosowanie i ostatni model mogą mieć inną trafność. Wspólne słowo „certyfikat” oznacza tu gwarancję dotyczącą ściśle wskazanego odniesienia.

Protokół L1 zapisano na GitHub przed oceną, po czym utrwalono skróty wag wybranych na osobnych danych TUNE. Po ocenie L1 dostrzeżono przewagę modelu 24 na HDFS i zadeklarowano wtórne badanie L2 na tych samych jednostkach. L2 jest wynikiem rozwojowym. Oba warianty działały bez etykiety, identyfikatora źródłowego i przyszłych zdarzeń w interfejsie predykcji. Klucz oceny dołączano po zapisaniu decyzji. [Protokół L1](../PROTOKOL.md) · [Zamrożenie wag](https://github.com/DonkeyJJLove/do-t-log-observatory/commit/0506a43dcfa40318d1cee204b8489858a5f34cfe) · [Protokół L2](../docs/protokol-l2.md)

Przetworzono 11 175 629 wierszy HDFS, 4 747 963 BGL i 394 310 Hadoop. W HDFS wybrano deterministycznie 71 552 identyfikatory bloków. Usunięto 16 859 bloków przecinających czasową granicę podziałów. W BGL pobrano 49 514 rozłącznych okien, z rozdziałem treningu, strojenia i testu według dni. W Hadoop odczytano logi kontenerów 55 aplikacji i połączono pierwsze datowane wpisy. Zliczono też 213 414 wierszy bez rozpoznanego nagłówka, w tym kontynuacje komunikatów. Oryginalna adnotacja dotyczy scenariusza całej aplikacji. Źródłowa adnotacja alertu i nagłówki poziomu ważności w BGL nie były wejściem klasyfikatora. [HDFS](https://github.com/logpai/loghub/tree/master/HDFS) · [BGL](https://github.com/logpai/loghub/tree/master/BGL) · [Hadoop](https://github.com/logpai/loghub/tree/master/Hadoop)

## Wyniki na odłożonych jednostkach

| Dane i odniesienie | Prawidłowo spokojne | Fałszywe alarmy | Przeoczenia | Trafne alarmy | Pominięte / dostępne wpisy | Redukcja |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HDFS, L1 większość | 14 066 | 25 | 59 | 162 | 101 446 / 219 037 | 46,31% |
| HDFS, L2 model 24 | 13 988 | 103 | 0 | 221 | 0 / 219 037 | 0,00% |
| BGL, L1 większość | 1 728 | 2 855 | 374 | 45 | 74 480 / 120 048 | 62,04% |
| BGL, L2 model 24 | 4 256 | 327 | 359 | 60 | 608 / 120 048 | 0,51% |
| Hadoop, L1 z HDFS | 0 | 11 | 0 | 44 | 880 / 1 320 | 66,67% |
| Hadoop, L2 z HDFS | 11 | 0 | 44 | 0 | 58 / 1 320 | 4,39% |

W każdej parze ścieżka skrócona zachowała werdykt własnego pełnego odniesienia na wszystkich jednostkach. Na HDFS L1 ogranicza odczyty, lecz przeoczył ponad jedną czwartą oznaczonych anomalii. L2 spełnił limity jakości na tym zbiorze, lecz jego konserwatywny certyfikat nie pozwolił opuścić ani jednego wpisu. Dane nie rozstrzygają, czy inna poprawna reguła potrafiłaby osiągnąć oba cele. BGL pokazuje, jak wynik zmienia się wraz z rozkładem zdarzeń. W Hadoop ta sama para modeli z HDFS dała dwie przeciwne odpowiedzi stałe. Po zastosowaniu zgłoszonych korekt adnotacji do pięciu pasujących identyfikatorów trzy aplikacje zmieniły klasę binarną. Przy alternatywnych etykietach L1 ma 12 fałszywych alarmów, L2 przeoczyłby 43 aplikacje. Wniosek o braku zdolności rozróżnienia pozostaje taki sam. [Dzienniki decyzji](../evidence/) · [Dyskusja o etykietach Hadoop](https://github.com/logpai/loghub/issues/56)

## Logi faktycznych prób logowania

OpenSSH stanowi osobne zadanie. Z 655 147 wierszy wyodrębniono 161 234 jawne werdykty demona. Chronologiczny podział objął 15 dni treningu, pięć dni strojenia i pięć dni testu. W próbie testowej 49 859 z 49 964 werdyktów miało co najmniej jeden wcześniejszy komunikat po zastosowaniu zasad zerowania kontekstu. Etykieta oznacza akceptację lub odrzucenie próby. Przypisanie próby do procesu służy wyłącznie grupowaniu. Model widzi maksymalnie cztery typy poprzednich komunikatów. Werdykt służy wyłącznie do wyznaczenia jednostki i późniejszej oceny. Nie szacowano pominiętych odczytów dla tego zadania.

Model rozpoznał 49 854 z 49 884 odrzuconych oraz 75 z 80 zaakceptowanych prób. Przewidział odrzucenie pięciu później zaakceptowanych prób (6,25%) oraz akceptację 30 później odrzuconych prób (0,060%). Średnia obu odsetków błędów wyniosła 3,16%. Przewidywanie odrzucenia przy każdej próbie daje 80 fałszywych alarmów i zero przeoczonych odrzuceń. Przy takiej przewadze jednej klasy sama ogólna trafność jest słabą miarą. Ten sam prefiks czasem poprzedza oba werdykty. Nawet przy znajomości etykiet TEST pojedyncza stała decyzja dla każdego identycznego prefiksu musi się pomylić w co najmniej 30 przypadkach. Model pomylił się 35 razy. Wcześniejszy komunikat PAM może już opisywać błąd uwierzytelnienia. Wynik nie odpowiada na pytanie o tożsamość osoby, intencję działania ani utraconą sesję bez jawnego rozstrzygnięcia. [Protokół](protokol-ssh.md) · [Wyniki i klucz](../evidence/ssh/) · [Źródło OpenSSH](https://github.com/logpai/loghub/tree/master/OpenSSH)

## Rozliczenie warunków pierwotnego projektu

| Warunek | Wynik |
| --- | --- |
| R01–R04. Fałszywe alarmy do 3%, przeoczenia do 10%, średnia obu błędów do 10%, czułość co najmniej 90% | Wszystkie cztery spełnia jedynie L2 na współczesnej próbie HDFS. W odrębnym zadaniu OpenSSH fałszywe alarmy wynoszą 5/80. |
| R05. Końcowa decyzja dla każdej jednostki | Wszystkie zakwalifikowane jednostki TEST uzyskały decyzję. Nie obejmuje rekordów odrzuconych przy konstrukcji jednostek. |
| R06. Ryzyko zmiany decyzji po redukcji do 1% w każdej klasie | Zero zaobserwowanych rozbieżności względem własnego odniesienia. Tylko wśród jednostek z realną oszczędnością liczebności normalne/anomalne wyniosły dla L1: HDFS 13 664/61, BGL 4 249/406, Hadoop 11/44. Dla L2 kolejno 0/0, 59/27 i 11/44. Dla L2 na HDFS empiryczny iloraz po redukcji jest nieokreślony. Małe liczebności i korelacje uniemożliwiają ogólną kwalifikację populacyjną. |
| R07–R08. Kwalifikacja lokalna i stabilność czasowa | Raporty L1 zawierają wyniki grup czasowych HDFS i BGL oraz obu typów aplikacji Hadoop. W jednej godzinie HDFS L1 przeoczył 31 spośród 40 anomalii. Nie osiągnięto stabilności we wszystkich grupach. |
| R09. Odporność na zdefiniowany dryf | Po usunięciu co piątego wpisu z dostępnego horyzontu L1 na HDFS miał 298 fałszywych alarmów i 71 przeoczeń, wobec 25 i 59 w próbie bez ubytków. To jeden scenariusz utraty wpisów. |
| R10. Opóźniona informacja zwrotna | Wagi są stałe. Nie badano adaptacji przy opóźnieniach 0, 1, 10, 60 i 300 sekund. |
| R11. Obliczenie w 5 ms na 99. percentylu | L1 na pojedynczej przygotowanej jednostce uzyskał 0,61 ms w HDFS, 0,57 ms w BGL i 0,35 ms w Hadoop w przebiegu publikacyjnym. Zegar obejmował iterator, cechy i klasyfikację, z pominięciem dekodowania surowej linii, przygotowania jednostek i oczekiwania na emisję. Dla L2 nie mierzono tej latencji. |
| R12. Pełny czas obserwacji względem uzasadnionego terminu T* | Brak produkcyjnego budżetu i pomiaru od emisji do reakcji. |
| R13. Niezmienność w zadeklarowanym modelu | W L1 dwa zgodne głosy wymuszają większość. L2 dopuszcza dalsze typy zdarzeń i koniec jednostki. Obejmuje możliwe wartości cech przedziałami, przenosi je przez ustalone regresje i sprawdza klasy osiągalnych liści drzewa. Dla czasu stosuje ograniczenie cechy do jednej doby. Implementacja poszerza granice numerycznie. Opublikowano testy pokrycia przedziałów oraz jawne porównania na każdej jednostce. Brak osobnej formalnej weryfikacji arytmetyki maszynowej. |
| R14. Niezależna końcowa walidacja | Hadoop stanowi odrębne zadanie transferowe i przyniósł wynik negatywny. Nie wykonano prospektywnej walidacji na nowej instalacji z niezależnym źródłem prawdy o skutku. |
| R15. Rzeczywista redukcja, cel 5% | L1 przekroczył 5% we wszystkich trzech zbiorach kosztem jakości. Żadna próba L2 nie osiągnęła 5%. Pomiar dotyczy wpisów pobranych z iteratora. Nie dowodzi redukcji produkcji logów, transferu, miejsca na dysku ani kosztu systemu monitorowania. |

Nie uzyskano łącznej kwalifikacji wszystkich wymagań. Każdy warunek można ponownie sprawdzić w obrębie jego mianownika i odniesienia. HDFS LogDeep i HDFS v1 nie stanowią dwóch niezależnych instalacji ani replikacji procesu. Liczebność okien i prób OpenSSH nie jest liczbą niezależnych serwerów.

## Ścieżka reprodukcji

`prepare.py` odpowiada za konstrukcję jednostek, a `train.py` za trening i wybór na TUNE. `evaluate.py` zapisuje decyzje L1 i porównania wzięte z identycznych wpisów. `certificate.py` bada L2, a `ssh.py` kolejne werdykty OpenSSH. Dla każdego zadania opublikowano pełną macierz pomyłek i liczniki. W CSV pole `unit` łączy prognozę z osobnym kluczem. W L1 pole `v24` i w L2 pole `full24` są decyzją tego samego pełnego modelu. `available` jest liczbą dostępnych zdarzeń w horyzoncie, `read` liczbą zwróconych przez dostawcę. Ponowne odtworzenie porównuje także pliki wynikowe bajt po bajcie, z pominięciem zmiennych pomiarów czasu. [Instrukcja uruchomienia](../README.md) · [Rejestr sum kontrolnych](../MANIFEST.json)
