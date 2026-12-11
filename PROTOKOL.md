# DO-T dla logów. Protokół L1 przed oceną

Przedmiotem jest rozpoznawanie oznaczonej anomalii w jednostce pracy oraz decyzja, czy kolejne zdarzenie może jeszcze zmienić werdykt obserwatora. Główny koszt to liczba zdarzeń faktycznie pobranych z iteratora jednostki. Pełna ścieżka czyta do 24 zdarzeń lub do końca jednostki. Obowiązuje ślepa predykcja z samych czasów i treści komunikatów. Etykiety, data absolutna, identyfikatory źródłowe, nazwy plików i nazwy scenariuszy są poza interfejsem.

## Dane i podział

HDFS v1. Deterministyczna próba bloków o CRC32 identyfikatora podzielnym przez 8, niezależna od klasy. W źródłowym HDFS.log przypisujemy wiersze z jednym unikalnym blokiem. Wieloblokowe pomijamy i liczymy. Źródłem prawdy jest tabela etykiet bloku. Ustalamy role chronologicznie według pierwszej obserwacji w przybliżeniu 60% TRAIN, 20% TUNE, 20% TEST. Wykluczamy jednostki, których ostatnie źródłowe zdarzenie zachodzi na następny podział. Czas graniczny jest wspólny dla zdarzeń o tym samym czasie.

Blue Gene/L. Jednostka to 24 kolejne wpisy w tym samym dniu UTC według kolejności pliku. Zachowujemy co czwarte pełne okno w każdym dniu, począwszy od pierwszego. Prawda oznacza co najmniej jeden alert źródłowy w oknie. Usuwamy kolumnę adnotacji, dane węzłów i nagłówek z poziomem ważności. Porównujemy całe dni, chronologicznie 60/20/20. HDFS i BGL służyły we wcześniejszych pracach, toteż test czasowy stanowi ocenę bieżącej wersji w znanej domenie.

Hadoop MapReduce. Jednostka to cała aplikacja, po połączeniu datowanych wpisów jej kontenerów w porządku czasu. Używamy pierwszych 24 wpisów. Sprawdzamy przeniesienie wybranego modelu HDFS bez zmiany parametrów na wszystkie aplikacje z dopasowaną etykietą. Ocenę główną podajemy względem oryginalnej adnotacji. Oddzielnie liczymy czułość na korekty zgłoszone w Loghub #56, po sprawdzeniu identyfikatorów. Kategoria awarii stanowi etykietę scenariusza całej aplikacji, która może zakończyć się pomyślnie. Raportujemy kompletność mapowania. Rezerwy TraceBench pozostają zamknięte.

## Warianty i reguły

W każdym z prefiksów po 4, 8 i 24 zdarzeniach mierzymy rozkład operacji, dynamikę czasu oraz przejścia między zdarzeniami. Porównujemy proste drzewo tych cech z drzewem rozszerzonym o błędy liniowych odwzorowań A→B→C→A oddzielnie dla klasy normalnej i anomalnej. Mapy Ridge (kara 10) uczymy na pierwszej połowie TRAIN, a drzewa o głębokości do 8 i co najmniej 12 jednostkach na liść na drugiej. W TUNE porównujemy obie rodziny i wspólny próg 0,10, 0,25, 0,50, 0,75 lub 0,90. Wybieramy najmniejszy BER, dalej mniejszy FPR, prostszą rodzinę i w kolejności rosnący próg. Po zapisaniu wag i progów nie dostrajamy ich do TEST ani do Hadoop. Pokazujemy też głowę po 8 i głowę po 24 zdarzeniach bez głosowania.

Pełny obserwator decyduje większością trzech głosów. Skrócony kończy po dwóch zgodnych głosach, a przy rozbieżności pobiera trzecie okno. Dla krótkiej zakończonej jednostki kolejne głowy mogą korzystać wyłącznie z dostępnego prefiksu. Sprawdzamy oddzielnie zgodność z pełnym głosowaniem, zgodność z etykietą i liczbę odczytów. Wrażliwość na utratę danych sprawdzamy usuwając co piąty rekord z obserwowanego horyzontu bez uzupełniania go z przyszłości. Stały model nie korzysta ze zwrotnej etykiety podczas działania.

## Rozstrzygnięcie

Pierwotne limity to FPR ≤3%, FNR ≤10%, BER ≤10%, czułość ≥90%, pokrycie 100%, rozbieżność względem pełnego głosowania ≤1% w każdej klasie i cel redukcji ≥5%. Publikujemy liczniki, wyniki lokalne i zerowe mianowniki jako brak oceny. Rzeczywisty pobór z archiwum, pobór przez model i emisja w produkcji stanowią odrębne koszty. Nie przypisujemy wczytaniu archiwum redukcji zapisu przez system produkcyjny. Porównujemy p99 na pojedynczej jednostce, podając, co obejmuje zegar. Wyniki utrwalamy również w przypadku niepowodzenia. Pełną kwalifikację rozliczymy wobec R01–R15.
