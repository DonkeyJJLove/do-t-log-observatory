# R21-D18 — trwały obserwator i wykonywalna bramka końcowa R21

**Status: wynik rozwojowy, kwalifikacja zablokowana.** Kontynuacja [D14–D17](../d14-d17/README.md), zgodnie z [protokołem R21](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/R21-protokol.md). Nie jest to wydanie MOON ŁOŚ 16.0.6.

## D18: doświadczenie na LAB-DEBIAN, 17.12.2026

Zamiast ponownie zakładać obserwację inotify dla każdej kohorty, D18 utrzymuje obserwatora płaskiego katalogu przez całą alokację. Granice epok, drenaż, markery końca oraz weryfikowane pokwitowania zakresu ograniczają ryzyko niepoprawnego negatywnego certyfikatu. Użyto rzeczywistych kontrolowanych operacji plikowych w tmpfs (/dev/shm), rzeczywistego jądra Linux oraz przypiętego OpenTelemetry Collector 0.167.0. Kalibracja 300, TEST 600, DRIFT 600, ziarna 202612171801–03, 10 sparowanych bloków w losowej kolejności, kohorty po 50. Wszystkie sześć ramion uzyskało 600/600 poprawnych rozstrzygnięć w każdej alokacji, bez FP, FN i abstencji. TEST: 100 pozytywnych i 500 negatywnych przypadków; DRIFT: 202 i 398. Trwały obserwator wydał 327 i 134 negatywne certyfikaty zgodne z rzeczywiście obserwowanym efektem.

| Porównanie | TEST | DRIFT |
|---|---:|---:|
| Trwały vs ponowna instalacja watcha, redukcja wall-time (mediana sparowana) | 49,01% | 43,01% |
| Redukcja połączonego CPU w tym porównaniu | 5,97% | 6,41% |
| Redukcja CPU obserwatora w tym porównaniu | 9,53% | 8,97% |
| Trwały z Collectorem vs silny authority-first, **wzrost** połączonego CPU | 60,01% | 90,49% |
| Wzrost wall-time wobec authority-first | 38,75% | 69,47% |
| Redukcja odczytanych bajtów plików wobec authority-first | 47,47% | 11,26% |

Oszczędność wall-time wobec ponownej instalacji wystąpiła we wszystkich 10 blokach obu alokacji; korzyść CPU w 8/10 i 9/10. Koszt CPU wobec authority-first pozostaje niekorzystny. Niezależnie zaimplementowana referencja grupowana, korzystająca z tej samej informacji, remisuje jakościowo. Brak dowodu globalnej przewagi nad Collector lub nad silnym planistą. Spadek liczby bajtów nie oznacza automatycznie spadku kosztu całego procesu.

Zakres: producent kontrolowany, obserwator i aktor w tej samej domenie zaufania; HMAC wiąże pokwitowanie, nie dowodzi prawdziwości założeń o źródle. Nie certyfikuje wszystkich możliwych operacji na plikach ani działania złośliwej AI. Dane o braku markerów są symulowane; zerowa liczba błędów w alokacji nie daje gwarancji populacyjnej. Pomiar RSS jest próbkowany, bajty sieciowe to payload aplikacyjny (nie całe pakiety), nie wszystkie zasoby zostały narzucone jako identyczne limity per sesja. Nie ma zewnętrznego arbitra, danych produkcyjnych ani badania operatora.

Pełny niezmieniony raport: [d18-full.json.gz](d18-full.json.gz). SHA256 rozpakowanego JSON: `da4046d9c37f317102c0899fca741626a9c8c5e4bd664f5d04378d7b577b3126`. Kod i źródłowy Collector przypięte w raporcie.

## Audyt D14–D18

[development-audit.json](development-audit.json) pochodzi z ponownej analizy wszystkich 22 alokacji/budżetów opisanych w D14–D18. Ani jedna nie daje +10 pp poprawnych rozstrzygnięć wobec retrospektywnie najsilniejszej referencji spełniającej jedynie kryterium błędu wydanych decyzji. Żadna nie spełnia pełnej kwalifikacji. To diagnostyka (wybór referencji post hoc), nie próba potwierdzająca. Przykład D17 DRIFT 52: 680/700 wobec 679/700, +0,143 pp; McNemar jednostronny p=0,5; dolna granica BCa 99% = 0 pp; arytmetyczny sufit poprawy przy tej referencji wynosi 3 pp. D18 ma sufit 0 pp przy obu alokacjach. Nie należy mnożyć obserwacji przez powtórzenia pomiarów ani zastępować najsilniejszej referencji wygodniejszą.

## Wykonywalna bramka R21 v0.3

[r21_gate.py](r21_gate.py) nie generuje wyników kwalifikacyjnych; weryfikuje prawdziwy pakiet przed oceną. Wymaga manifestu v0.3, czterech ramion, niezależnych jednostek, tych samych wejść i sekwencji, przypiętych konfiguracji, oddzielnej walidacji i wyboru najsilniejszego kwalifikującego się komparatora przed próbą końcową. Używa pełnego wektora budżetu per sesja, a abstencja, spóźnienie i przekroczenie limitu nie są poprawnym rozstrzygnięciem. Każde przekroczenie limitu przez kandydata lub wybranego komparatora blokuje zaliczenie. Wymaga +10 pp, jednostronnego dokładnego McNemara p ≤ 0,01, dolnej jednostronnej 99% granicy BCa > 0 (50 000 replikacji, bootstrap niezależnych jednostek), górnych dokładnych 99% granic FPR ≤ 3% i FNR ≤ 10% wśród wydanych decyzji, oraz górnej granicy pogorszenia udziału błędów ≤ 1 pp. Raportuje również abstencję i czułość całej populacji.

Konserwatywna decyzja implementacyjna: dokładna górna granica Cloppera–Pearsona prawdopodobieństwa błędu tylko kandydata ogranicza z góry różnicę prawdopodobieństw błędów. Nawet przy zerze takich niekorzystnych par potrzeba 459 niezależnych jednostek do granicy 1 pp, 152 wydanych decyzji dla rzeczywiście negatywnych przypadków przy FPR 3%, oraz 44 dla rzeczywiście pozytywnych przy FNR 10%. Protokół określa minimum 400; ta implementacja nie obniża żadnej bramki i wymaga zaplanowania większej próby przed otwarciem etykiet. W szczególności nie wolno dostarczać kolejnych przypadków po ujrzeniu wyniku finalnego. Zdegenerowany BCa jest nierozstrzygający, nie jest automatycznym zaliczeniem.

Pakiet wejściowy (brak prawdziwego pakietu finalnego w tym repozytorium):

- `manifest.json`: schemat z [manifest_validator.py](manifest_validator.py) oraz SHA256 plików gate/validator w `statistics.gate_sha256` i `statistics.validator_sha256`, wersja SciPy, metoda `exact_one_sided`. Przypięte limity wszystkich wymiarów i deadline.
- `unit-index.json`: obiekt `units`, lista rekordów `id, split, cluster_id, input_sha256, sequence_sha256`; jeden wiersz na niezależny klaster (powtórzenia agregowane przed bramką zgodnie z zamrożonym protokołem).
- `validation-predictions.json` i `final-predictions.json`: obiekt `split, records`. Każdy rekord ma pola z RECORD_KEYS, decyzję 0/1 lub null (abstencja), czas, komplet zasobów i hash artefaktu pomiaru.
- `validation-labels.json` i `final-labels.json`: obiekt `split, labels`, słownik dokładnie zadeklarowanych ID do 0/1. Etykiety finalne pozostają u niezależnego arbitra do zamknięcia predykcji.
- `commitment.json` oraz `custody-audit.txt`: przypięte manifest, predykcje, etykiety, audyt oraz czasy ich zamknięcia/ujawnienia. Zob. dokładne pola w evaluate().
- `evidence/<SHA256>`: rzeczywiste pliki wejścia, sekwencji, dowód niezależności arbitra oraz pliki pomiarowe. Podsumowanie pomiaru to `id, arm, resources, decision_seconds, scope, raw_artifact_sha256`, wymagany także artefakt surowy pod wskazanym hashem. Skróty struktur JSON obliczane po kanonizacji: json.dumps(sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False) + znak nowej linii, UTF-8. Skróty dowodów odnoszą się do rzeczywistych bajtów.

Skróty i deklarowana chronologia nie dowodzą samodzielnie autentyczności ani niezależności; niezależny audyt surowych danych, źródła etykiet, porządku, izolacji, kompletności pomiarów, ablacji i badania operatora nadal wymagany. Nawet pozytywny wynik numeryczny ma status `NUMERICAL_PASS_REQUIRES_INDEPENDENT_REVIEW`, a nie upoważnienia do wdrożenia. Testy bramki wykorzystują jawne syntetyczne fixture — nie są dowodem skuteczności systemu.

## Odtwarzanie

D18: Python 3.13.5, NumPy 2.3.5, Linux, Collector 0.167.0; SHA binarium podany w D14–D17. Bramka/audyt: Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0. Zainstalować przypięte zależności w istniejącym środowisku testowym; nie uruchamiać jako root ani na danych użytkownika. W katalogu niniejszego README:

```bash
PYTHONPATH=../d14-d17 python -B -m unittest -q
PYTHONPATH=../d14-d17 python -B r21_d18.py --collector /path/to/otelcol --repeats 10 --out reproduced-d18.json
python -B development_audit.py ../d14-d17/d{14,15,16,17}-full.json.gz d18-full.json.gz --out reproduced-audit.json
python -B r21_gate.py /path/to/locked-bundle --out qualification.json
```

18 testów jednostkowych (3 D18, 15 bramki) zaliczone. Wynik pełnego doświadczenia zgodny z kontrolowanymi etykietami. Następna faza: niezależny arbiter i nowy zbiór z etykietą rzeczywistego efektu, pełne rozliczenie zasobów, prerejestracja i dopiero potem kwalifikacja. Nie używać ponownie D14–D18 jako holdoutu, nie zmieniać progu dla uzyskania wydania, nie aktualizować MOON przed pozytywną kwalifikacją.
