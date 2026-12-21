# DO-T dla logów systemowych i uwierzytelniania

Czy można przestać czytać log i zachować poprawną decyzję? Repozytorium odtwarza początek projektu DO-T na uporządkowanych sekwencjach HDFS i OpenStack, a następnie sprawdza jego założenia na oryginalnych dziennikach HDFS, Blue Gene/L, Hadoop MapReduce i OpenSSH. Zbudowaliśmy obserwator, który widzi kolejne wpisy i może przestać o nie prosić. Liczymy osobno zgodność z pełnym modelem, poprawność wobec etykiety źródłowej oraz faktycznie pominięte odczyty.

**Wynik głównej próby.** Na 14 312 późniejszych blokach HDFS pełny model z horyzontem 24 wpisów znalazł 221 z 221 oznaczonych anomalii. Wśród 14 091 prawidłowych bloków zgłosił 103 fałszywe alarmy (0,73%). Reguła zachowująca decyzję tego modelu potrzebowała wszystkich 219 037 dostępnych odczytów. Wcześniejszy wariant głosujący oszczędził 46,31% odczytów i przeoczył 59 anomalii. Na niezależnym Hadoop przeniesiony model HDFS z horyzontem 24 przeoczył wszystkie 44 aplikacje uruchomione w scenariuszu awarii.



**Granica wczesnej bramki na HDFS.** [Diagnostyka podziału v4/v8](docs/risk-frontier-hdfs.md) odtwarza ograniczenie wewnątrz grupy zgodnych wczesnych decyzji. To analiza post-hoc na już otwartym TEST; wskazuje wymagany dodatkowy sygnał, ale nie jest nową walidacją ani wynikiem R21.

**Kierunek R21-D3.** [Certyfikowane pomijanie odczytów](https://github.com/DonkeyJJLove/do-t-predictive-defense-arena/blob/8af2b202d381a97412feac0d7145956fbb91d4fe/docs/R21-D3-CERTIFIED-ROUTING.md) dowodzi w odrębnym, syntetycznym modelu, że decyzję można zamknąć przed pełnym odczytem, jeżeli każda możliwa kompletacja pozostałych obserwacji ją zachowuje. W tym modelu osiągnięto 96,92% redukcji logicznych odczytów przy 64 czujnikach i wysokiej trafności metasygnału. Nie jest to wynik HDFS ani pomiar CPU. Następny etap wymaga zmierzenia w rzeczywistych danych wcześniejszego kontekstu i zwężenia przedziału decyzji drzewa 24 zdarzeń; dotychczasowe wyniki HDFS pozostają niezmienione.

**R21-D6C — dokładna faktoryzacja obliczeń.** Na historycznym TEST HDFS (14 312 bloków, 219 037 zdarzeń) wszystkie wartości wyjściowe zamrożonego modelu były identyczne. W 32 powtórzeniach mediana sparowanej redukcji CPU wyniosła 80,83% względem pierwotnego dekodera i 40,99% względem silnej referencji o tym samym grupowaniu; minimum względem tej ostatniej 26,76%. To pomiar cech i klasyfikacji, nie redukcja odczytów ani kwalifikacja R21. [Metoda i komplet pomiarów](docs/r21-d6c-factorized-computation.md).

**Logowanie użytkowników.** Osobne doświadczenie przewiduje następny jawny werdykt demona OpenSSH z najwyżej czterech wcześniejszych typów wiadomości. W ostatnich pięciu dniach z wpisami rozpoznało 49 854 z 49 884 odrzuceń i 75 z 80 akceptacji. Wcześniejsze komunikaty PAM mogą już sygnalizować błąd. Badanie mierzy wynik pojedynczej próby uwierzytelnienia na tym serwerze.

[Raport i kwalifikacja R01–R15](docs/wyniki.md) · [Kontrola z czystego klonu](docs/odtworzenie.md) · [Odtworzenie pierwszego cyklu](docs/historia.md) · [Pierwotny protokół L1](PROTOKOL.md) · [Protokół OpenSSH](docs/protokol-ssh.md) · [Protokół L2](docs/protokol-l2.md) · [Decyzje i oddzielne klucze ocen](evidence/)

## Wspólna metodyka projektowania obserwowalności

[Inżynieria predykcyjnej obserwowalności](https://github.com/DonkeyJJLove/writeups/tree/master/badania/predictive-observability) jest wspólną metodyką dla AI Observability Cyclometer, DO-T Log Observatory i DO-T Semantic Cyclometer. Prowadzi od pytań operacyjnych i brakujących rozróżnień, przez dobór pomiarów i budowę metastruktury, do porównania jakości oraz całkowitego kosztu obserwacji.

Rolą tego repozytorium jest sprawdzanie granic redukcji na zastanej telemetrii systemowej. Badania oddzielają zachowanie decyzji pełnego obserwatora, poprawność wobec etykiet źródłowych i liczbę rzeczywiście pominiętych odczytów. Doświadczenie OpenSSH dotyczy osobno prognozowania następnego jawnego werdyktu uwierzytelnienia. Wyniki tych zadań są materiałem do kwalifikowania określonych sposobów obserwacji; każdy zachowuje własne źródło prawdy, horyzont i mianownik oceny.

Wspólna metodyka wyznacza dalszy proces projektowania. Aktualny zakres implementacji, wyniki negatywne i granice kwalifikacji opisują [raport R01–R15](docs/wyniki.md), [protokół L2](docs/protokol-l2.md) i [protokół OpenSSH](docs/protokol-ssh.md).

**Co oznacza brak wpisu?** [Studium MOON ŁOŚ 16.0.3 DEV](https://github.com/DonkeyJJLove/writeups/blob/6aa64144911dbd9f4137e67bf0a5edaaf8ccc875/badania/predictive-observability/MOON-LOS-16.0.3-DEV.md) pozwala porównać pełny odczyt z zerem zdarzeń i utratę dostępu do kanału. W eksperymencie redukcji logów trzeba wydzielić jeszcze trzeci stan, czyli odczyt świadomie pominięty przez badaną metodę. Jako oszczędność można policzyć tylko pominięcie, dla którego potwierdzono dostępność danych w przebiegu referencyjnym. Takie rozróżnienie nie zmienia opublikowanych wyników R01–R15.

W [MOON ŁOŚ 16.0.10 DEV](https://github.com/DonkeyJJLove/moon-los/blob/0dcddd6aef9314f5cd8d6b7719ba2f0c307c00c5/R27-RELEASE-16.0.10-DEV.md) K2 skraca obliczenia bez pomijania odczytów. Przy porównywaniu kosztów mierz oddzielnie pozyskanie logu i rekonstrukcję. Uzyskane w MOON 28,90% redukcji czasu obejmuje rekonstrukcję z walidacją i potwierdzeniem.

## Sprawdzenie i odtworzenie badania

Do skontrolowania opublikowanych wyników wystarczy Python 3.12. Audyt sprawdza sumy SHA-256, przelicza tablice pomyłek z dwóch oddzielnych dzienników i porównuje decyzje pełne ze skróconymi.

```bash
git clone https://github.com/DonkeyJJLove/do-t-log-observatory.git
cd do-t-log-observatory
python3.12 verify.py
```

Aby ponowić badanie od źródeł, potrzebne są Python 3.12, curl i dostęp do publicznych archiwów. Skrypt zweryfikuje bajty pobrane do pamięci podręcznej, odtworzy podziały, a z opcją `--refit` także wytrenuje drzewa i porówna sześć zapisanych plików modelu z rejestracją sprzed oceny. Odtworzenie cyklu 1 używa historycznych wag. Podaj nowy katalog wyników dla każdego przebiegu.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python reproduce.py --cache data --out runs/reprodukcja --refit
```

Pomijając `--refit`, oceniasz te same dane zamrożonymi wagami. Historyczne sygnatury i przypisania mają osobny audyt. Wyniki pojedynczych decyzji i metryk są deterministyczne na użytym środowisku. Czas obliczeń zależy od maszyny. Bitowe porównanie ponownie uczonych wag jest wrażliwe również na wersję biblioteki algebry liniowej.

## Użycie na własnych logach

Dla HDFS albo Blue Gene/L podaj jedną już wydzieloną jednostkę jako JSONL w kolejności zdarzeń. Każdy wiersz ma całkowity `time_ms` oraz tekst `message`. Plik przykładowy jest syntetyczny i służy wyłącznie do sprawdzenia interfejsu. Wynik zawiera decyzję (1 oznacza anomalię), liczbę odczytanych wpisów oraz informację, czy uzyskano wcześniejszy certyfikat. Model pracuje do 24 wpisów lub do końca jednostki.

```bash
python infer.py --site hdfs --input example.jsonl
```

Dla OpenSSH przekaż treści maksymalnie czterech wcześniejszych wiadomości tego samego hosta i procesu w niezamkniętej próbie. W badaniu kontekst resetujemy po werdykcie, zakończeniu połączenia, zmianie dnia i przerwie ponad 60 sekund. Poniższe wejście reprezentuje próbę bez kontekstu. Wynik zawiera prognozę i liczbę takich prefiksów w treningu.

```bash
echo '[]' | python infer_ssh.py
```

## Pochodzenie danych

Surowe dzienniki pobieramy od wydawców. Publikujemy skróty, kod przetwarzania, modele i pozbawione treści źródłowych rejestry ocen. HDFS LogDeep i HDFS v1 to powiązane dane. OpenStack, BGL, Hadoop i OpenSSH opisują inne systemy, a ich etykiety mają odmienne znaczenie. Poprzednie repozytorium dotyczy czujników i przecieków. [Loghub](https://github.com/logpai/loghub) · [Archiwa Loghub na Zenodo](https://zenodo.org/records/8196385) · [AIT, dane i analiza sekwencji](https://github.com/ait-aecid/anomaly-detection-log-datasets/tree/5296693689e855576689ee0b98ea497bf7d8f513) · [DO-T dla czujników](https://github.com/DonkeyJJLove/do-t-semantic-cyclometer)

## R20: koszt planowania a koszt całego toru

W R20F cyklometr zachował decyzje i ślady silnego grupowanego planisty przy 46,87% mniejszym CPU w syntetycznym holdoucie. Osobny test rzeczywistego OpenTelemetry Collector Contrib v0.167.0 wykazał 30,65% oszczędności CPU analizy planowania, ale 3,15% CPU oraz 2,97% czasu ściennego całego przebiegu. Osiem sparowanych przypadków na dwóch izolowanych laboratoriach to wstępna kwalifikacja integracyjna, nie przewaga całego systemu. Pierwsza próba R20G zakończyła się błędem sesji i pozostaje wynikiem bez pomiaru. [Szczegóły i protokół dalszej falsyfikacji](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/R20-wyniki-i-koncepcja-kontroli-czlowieka.md).


**R21 development study.** [HDFS early-read margin gate](docs/r21-hdfs-margin-gate.md) tests whether the frozen observer’s raw early scores can guide additional reads. Its historical TEST is already open, so any result is post-hoc development evidence only.

**R21 D7–D10 (17.12.2026).** [Rzeczywisty Collector, wektorowe dekodowanie i leniwa cecha czasowa](docs/r21-d7-d10-collector.md). Bez różnic w wartościach wyjściowych; oddzielne pomiary CPU samego analityka i pełnego toru na przygotowanych danych HDFS. Wynik rozwojowy, nie kwalifikacja R21.

**R21-D11–D13 — planowanie dowodowe i reinwestowanie budżetu.** [Kod, metodyka i komplet pomiarów LAB-DEBIAN](research/r21/d11-d13/README.md). Kontrolowane operacje plikowe: D12 łączy dwa powiązane fakty w jednym pokwitowaniu i zachowuje pełny certyfikat przy 22,80% mniejszej liczbie odczytów nominalnego TEST. D13 wykorzystuje zapasowe źródła i osiąga 97,0% poprawnych rozstrzygnięć nominalnie oraz 96,0% przy symulowanym dryfie, bez błędnych wydanych decyzji. Referencja o tym samym grupowaniu remisuje. To dowody komponentowe; nie kwalifikacja R21 ani obietnica przewagi nad Collector.

**R21-D14–D17 — koszt wytworzenia i transportu dowodu, budżet globalny, jądro Linux.** [Metodyka, kod i pełne agregaty pomiarowe LAB-DEBIAN](research/r21/d14-d17/README.md). D14 na rzeczywistym Collector 0.167.0 uzyskał identyczne rozstrzygnięcia (99,75% nominalnie, 96,375% przy symulowanym dryfie) i redukcję CPU pozyskania/transportu/decyzji o medianę 51,188% i 43,837% wobec pełnego odczytu. Silna adaptacyjna referencja remisuje; koszt wall-time wzrósł. D15 wykazał problem czułości przy ścisłym budżecie, D16 zweryfikował kontrolowane negatywne dowody inotify i negatywny bilans CPU względem authority-first, D17 potwierdził znaczenie rezerwowania budżetu na wieloetapowe certyfikaty. Żadna próba nie zalicza pełnej bramki R21.

**R21-D18 — trwały obserwator i wykonywalna bramka końcowa.** [Raport, kod, powtarzalny audyt i komplet pomiarów](research/r21/d18-gate/README.md). Trwały inotify redukuje medianę sparowanego wall-time wobec reinstalacji watcha o 49,01% nominalnie i 43,01% przy dryfie, ale ma wyższy CPU wobec authority-first (+60,01% i +90,49%). Wszystkie ramiona remisują jakościowo (600/600 w obu alokacjach). Audyt 22 alokacji D14–D18: zero przewag +10 pp wobec retrospektywnie najsilniejszej referencji spełniającej kryterium błędu wydanych decyzji. Bramka v0.3 kontroluje kompletny pakiet, pełny budżet, kwalifikację statystyczną i wymaga niezależnego audytu. Brak kwalifikacji R21 i brak podstaw do wdrożenia 16.0.6.

**R21-D19–D21 — przewaga architektury źródła i granica publikacji.** [D19: źródłowy efekt netto](research/r21/d19/README.md), [D20: budżet odczytu i dowód warunkowy](research/r21/d20/README.md), [D21: kernelowo zapieczętowane generacje](research/r21/d21/README.md). D19: 97,58% i 82,07% mniej ponownego odczytu niż strumieniowe pozyskanie z Collectorem; CPU mniej o medianę 8,02% i 3,20%, bez zmiany decyzji. D20, identyczny twardy limit 32 KiB dodatkowego odczytu per sesja: +22,375 pp i +23,875 pp poprawnych rozstrzygnięć wobec odczytu z Collectorem, zero błędnych wydanych decyzji; równie poinformowana referencja grupowana remisuje. D21: 1600/1600 poprawnych bitów efektu w jednym łańcuchu, 6400/6400 zablokowanych mutacji po zapieczętowaniu przez Linux. Nie jest to dowód prawdziwości dowolnego podpisanego bitu, niezależnej domeny zaufania ani przewagi przy pełnym wyrównanym koszcie. Badanie warunkowe, brak kwalifikacji R21 i brak podniesienia wersji MOON.

**R21-D22–D24 — binarne pokwitowania, separacja procesu, koszt mediatora.** [D22](research/r21/d22/README.md): 12,64% mniej CPU dla dużych obiektów wobec silnego odczytu fragmentami, w 8/8 sparowanych bloków; wobec binarnej referencji z tą samą informacją remis jakościowy i mała zmiana CPU. [D23](research/r21/d23/README.md): 1600 poprawnych propozycji i 4800 odrzuconych przed podpisem, 6/6 odmów otwarcia chronionych ścieżek pomocniczych; nie pełna niezależna domena zaufania. [D24](research/r21/d24/README.md): trzy procesy, obowiązkowy SHA256 audytowy, przy dużych obiektach 4,24% oszczędności CPU względem odczytu fragmentami, 44,07% mniej odczytanych bajtów, identyczne rozstrzygnięcia. Referencja korzystająca z gotowego skrótu remisuje jakościowo, a dokładne porównanie źródłowe nie daje przewagi CPU. Audyt D19–D24 pozostaje zablokowany przed kwalifikacją. Brak podniesienia wersji MOON.

**R21-D25–D26 — wieloźródłowe certyfikaty i temporalna redukcja kotwic.** [D25](research/r21/d25/README.md): 3600 relacyjnych sesji SQLite w trzech alokacjach i rzeczywisty Collector; planowanie odporne na dryf daje +1,25 pp względem najlepszego planisty przy limicie 3 w dryfie, przegrywa w większości alokacji. [D26](research/r21/d26/README.md): na 102 publicznie oznaczonych historiach etcd (8523 operacji) zachowano 205 pozycji świadków sprzeczności z 95,42% mniej sprawdzeń niż all i 76,48% mniej niż distinct; mediana sparowanej oszczędności CPU 44,35% oraz 7,44%. 64/79 historii nieliniaryzowalnych wykryte, 0/23 błędnych świadków na poprawnych historiach, 38 abstencji; silna referencja distinct remisuje jakościowo. To zewnętrzna weryfikacja komponentowa znanej klasy lokalnych świadków, nie ślepy dowód przewagi całego systemu, brak kwalifikacji R21 i brak podniesienia wersji MOON.

**R21-D27 — dokładny klasyfikator semantyczny współbieżnych historii.** [Metoda, źródła i reprodukcja](research/r21/d27/README.md). 102/102 poprawnych rozstrzygnięć na zewnętrznych historiach etcd, 15 naruszeń więcej niż D26; 12000 małych historii bez rozbieżności względem niezależnego dokładnego checkera. Na LAB-UBUNTU rzeczywisty przypięty Porcupine Go i D27 Python canonical osiągają 102/102, canonical redukuje medianę sparowanego CPU o 68,59% w 20/20 bloków, hybrid o 64,83%. Otwarty zbiór, różne języki, bez pełnego kosztu operacyjnego; brak kwalifikacji R21. Wydanie DEV MOON jest odrębną decyzją rozwojową.
