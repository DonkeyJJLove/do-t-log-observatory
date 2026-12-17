# R21-D25 — planowanie wieloźródłowych certyfikatów relacyjnych

**Status: development; bramka R21 NIEZALICZONA.** Próba LAB-DEBIAN z 17.12.2026. Cel: sprawdzić, czy uwzględnienie zależnego od historii pozyskiwania dowodu oraz dryfu daje przewagę nad równie poinformowanym planistą.

W kontrolowanym SQLite wykonano rzeczywiste zapytania do pięciu relacyjnych źródeł (osobne procesy, wspólna baza i UID), a niezależne zapytanie SQL do stanu relacji wystawiło etykiety naruszenia: efekt bez zgodnej authority, generacji lub obiektu, albo publikacja niezgodna ze stanem konsumenta. Wartości ujawniane przez źródła są rzeczywistymi wynikami SELECT; brak informacji jest wstrzyknięty, skorelowany z reżimem. Pokwitowania HMAC przechodzą przez rzeczywisty Collector 0.167.0, SHA256 `dff957fc7b30ba9dbd778cb2703338c8fdf002b31b07d5b4b5fdc5b79f99d449`. Nie jest to niezależna domena zaufania ani niezależny arbiter naukowy. Brak agresora AI.

Sześć faktów binarnych daje 64 możliwe światy w jednym uint64. Każde pokwitowanie zawęża zbiór, a klasyfikacja jest możliwa tylko wtedy, gdy wszystkie pozostałe światy implikują tę samą decyzję. Brak danych nie jest negacją; pusty zbiór oznacza konflikt, nie certyfikat. Pięć źródeł ma po 9 możliwych odpowiedzi (dwie wartości trójstanowe); z kodem braku odczytu daje to 100 000 historii. Rozkłady empiryczne są uczone na dwóch odrębnych alokacjach po 2400 jednostek. Porównano najlepszy statyczny podzbiór źródeł, greedy, warunkowy Bellman pooled oraz robust (max-min na przejściach dwóch reżimów z wygładzeniem 8; prostokątna aproksymacja). Nie jest to pełne rozwiązanie problemu globalnej adaptacji. Identyczny limit maksymalnie 2, 3 albo 4 zapytań na sesję, trzy alokacje rozwojowe po 1200 jednostek, 8 sparowanych bloków w losowej kolejności ramion.

| Reżim | Limit | Robust, poprawne % | Najsilniejsza referencja, poprawne % | Różnica pp |
|---|---:|---:|---|---:|
| nominal | 2 | 58,67 | pooled 62,83 | -4,17 |
| nominal | 3 | 85,25 | pooled 87,25 | -2,00 |
| nominal | 4 | 89,42 | pooled 89,75 | -0,33 |
| drift | 2 | 48,08 | greedy 48,25 | -0,17 |
| drift | 3 | 70,42 | pooled 69,17 | +1,25 |
| drift | 4 | 74,17 | pooled 75,08 | -0,92 |
| mixed | 2 | 52,75 | greedy 52,33 | +0,42 |
| mixed | 3 | 76,42 | pooled 77,42 | -1,00 |
| mixed | 4 | 80,92 | greedy 82,33 | -1,42 |

Zero błędnych wydanych certyfikatów we wszystkich ramionach nie oznacza zero pominięć: abstencje obniżają czułość. W najlepszym dla robust dryfie przy limicie 3 wzrost względem statycznej referencji to +16,92 pp, ale względem pooled tylko +1,25 pp. Wniosek: nie wystarcza pokonać statyczny wybór źródeł. Należy poprawić jakość informacji, a nie dodawać coraz kosztowniejszą heurystykę maksymalizacji. Wspólny limit zapytań nie stanowi wyrównanego pełnego budżetu; pomiary CPU procesów, wall-time, payload i liczba zapytań w archiwum. Krótki czas niektórych ramion poniżej rozdzielczości licznika CPU Collectora daje odczyt 0 ns (nie zerowy koszt). Koszt kompilacji polityki: 84,28 ms CPU, 5 400 090 B tablic; wymaga amortyzacji. Brak pomiaru wszystkich kosztów infrastruktury, brak zamrożonego holdoutu.

## Odtworzenie

Z katalogu d25, z Pythonem, NumPy i zależnościami D14 (patrz `../d14-d17/README.md`), uruchom na Linuksie:
```bash
PYTHONPATH=../d14-d17 python -m unittest -v test_r21_d25
PYTHONPATH=../d14-d17 python r21_d25.py --collector /path/to/otelcol --n 1200 --train 2400 --repeats 8 --out d25-reproduced.json
gzip -dc d25-full.json.gz | sha256sum
```
4/4 testy przeszły na LAB-DEBIAN. SHA256 rozpakowanych danych: `48b0f6ad98e166a5de4a9899e744571d3a74a997529db392690822123c0bd427`. Decyzje deterministyczne na użytym środowisku; czasy nie muszą się powtórzyć bitowo.
