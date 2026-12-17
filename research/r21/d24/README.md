# R21-D24 — koszt trzech procesów i kontrola referencji posiadającej skrót źródłowy

**Status: kontrolowany eksperyment rozwojowy, nie kwalifikacja R21.** D22 obejmował producenta, który już miał stary i nowy bufor. D23 dodał osobny proces mediatora. D24 mierzy koszt pełniejszej ścieżki aktor → osobny mediator → odbiorca w czterech wariantach. Każdy mediator czyta rzeczywisty zapieczętowany obiekt propozycji, kontroluje jej kontekst i obowiązkowo oblicza SHA-256 treści, aktualizując zbiorczy skrót audytowy. To specyficzny workload wymagający digestu, nie arbitralne założenie o wszystkich systemach. Wariant dokładny wylicza bit porównaniem bajtów z poprzednim buforem. **Silny komparator** wyprowadza bit z już obowiązkowo obliczonych skrótów (praktyczne kryptograficzne kryterium równości, nie bezkolizyjny dowód matematyczny). Dwa pozostałe warianty wyliczają efekt niezależnym dokładnym odczytem przez odbiorcę: wczesne zakończenie strumienia albo pamięć poprzednich bajtów. W każdym przypadku ta sama publikacja, kontekst, MAC, aktualny i poprzedni uchwyt, wyzwanie odbiorcy oraz identyczna obowiązkowa operacja hashowania mediatora. Odbiorcy odczytowi dostają uwierzytelnione metadane bez bitu efektu; oba warianty źródłowe otrzymują bit.

Nowe ziarna 202612172401–02, 800 kolejnych generacji na przydział małych/dużych obiektów, 8 sparowanych losowo uporządkowanych bloków czterech ramion. Kod audytu osobno sprawdza rzeczywiste bajty zapieczętowanego obiektu aktora oraz zgodność decyzji i skrótu audytowego. Genesis aktora ma te same z góry przypięte bajty co genesis mediatora; własny deskryptor do audytu. Procesy działają jako ten sam użytkownik, osobne procesy nie oznaczają niezależności organizacyjnej. Zależne generacje i powtórzenia nie spełniają warunku niezależnych jednostek.

Mierzone: CPU aktora (tworzenie i seal, IPC), mediatora (odczyt propozycji, digest, opcjonalne porównanie, podpis i przekazanie FD), odbiorcy (wyzwania, weryfikacja, ewentualny odczyt); wall-time transakcji aktora, rozdzielone odczyty mediatora i odbiorcy, bajty zapisów, payload, liczba FD, p99; indywidualne high-water RSS sumowane jako diagnostyka (nie jednoczesny peak całego procesu). Wytworzenie propozycji, bootstrap/genesis i dodatkowy oracle wspólnej procedury testowej poza krytyczną ścieżką; start procesów odrębnie, brak narzutów transportu kernelowego, trwałego archiwum, pełnej produkcyjnej niezawodności, budżetów wszystkich zasobów per sesja. Nie jest to bezpośredni benchmark OTel. Wykonanie digestu warunkuje sens porównania, w zadaniach bez obowiązku hashowania jego koszt byłby innym czynnikiem; nie można przypisać wyniku całemu cybersecurity.

```bash
PYTHONPATH=../d21:../d22:../d23 python -B r21_d24.py --n 800 --repeats 8 --out reproduced-d24.json
```

## Wynik LAB-DEBIAN, 17.12.2026

Wszystkie cztery ramiona: 800/800 poprawnych bitów efektu w obu przydziałach i we wszystkich blokach, identyczny skrót audytowy. Mierzone mediany CPU aktora + mediatora + odbiorcy:

| Ramię | Małe (ms) | Duże (ms) |
|---|---:|---:|
| Dokładne poświadczenie | 271,06 | 715,19 |
| Poświadczenie z już obowiązkowego SHA256 | 268,03 | 721,68 |
| Dokładne porównanie fragmentów | 271,49 | 753,85 |
| Dokładny odczyt z pamięcią poprzedniej zawartości | 273,82 | 857,08 |

Wyniki sparowane (mediana zmian względnych, nie iloraz tabelarycznych median): dokładne poświadczenie wobec odczytu fragmentami dla dużych obiektów oszczędza 44,07% bajtów odczytu całej badanej ścieżki, 4,24% łącznego CPU (7/8 bloków), 28,26% CPU odbiorcy (8/8) i 3,49% wall-time (6/8); p99 wzrasta o medianę 1,20%. Dla małych obiektów spadek odczytu 50,00%, lecz CPU rośnie 0,40% (4/8 korzystnych bloków). W stosunku do odczytu z pamięcią korzyść CPU 1,68%/15,84% (5/8 i 8/8); odczyt mniej o 50%/50%.

**Najsilniejsze źródłowo równoważne porównanie:** gdy SHA-256 jest już wymagany przez zadanie, wyprowadzenie bitu z gotowego skrótu remisuje jakościowo, w bajtach odczytu i liczbie komunikatów. Dokładne porównanie buforów ma względem niego wzrost mediany sparowanego łącznego CPU o 1,49% i 0,61% (tylko 2/8 i 3/8 bloków korzystnych), wall-time o 2,24% i 0,90%. Porównanie buforów zachowuje jednak deterministyczną dokładność efektu przy poprawnym zaufanym mediatorze; porównanie SHA256 zakłada bezpieczeństwo skrótu, a nie matematyczną bezkolizyjność. Nie dowiedziono ogólnej przewagi nad najsilniejszą referencją. W razie już dostępnego wiarygodnego skrótu nie należy tworzyć kosztownej redundantnej warstwy tylko dla przesłania tego samego faktu.

[Raport](d24-full.json.gz): SHA256 rozpakowanego JSON `6c5396fd57faedcfaeae06988372632f25a53cfa0dbb575adccc32d7a3a143d2`. Smoke test lokalny pełnej ścieżki 8 generacji na przydział i ramię, następnie pełny pomiar na LAB-DEBIAN. Nie zmieniano MOON i nie instalowano dodatkowych usług.

## Wniosek metodologiczny

Wynik D24 jest ważną falsyfikacją przenoszenia zysku źródłowego na pełną ścieżkę: wraz z uwzględnieniem rzeczywistego odczytu i wymaganego hashowania przez mediatora zysk wobec silnego odczytu spada z 12,64% (D22, duże obiekty w innym, prostszym torze) do 4,24% (D24, duże obiekty, inny generator i dodatkowy proces; nie jest to sparowany kontrast D22–D24). Wobec referencji wykorzystującej znany digest nie ma przewagi. Informacja wystarczająca do rozstrzygnięcia nie powinna być pozyskiwana ponownie tylko po to, aby zbudować odrębny system obserwacji. Kolejny kierunek to przyczynowe rozróżnienia, których nie koduje pojedynczy digest ani prosta relacja równości, ze wspólną informacją dla wszystkich ramion, niezależnymi źródłami etykiet, adaptacyjnym wyborem rozstrzygającego dowodu oraz pełnymi limitami per sesja.

[Audyt wszystkich etapów D19–D24](development-audit.json) jest reprodukowalny poniższym poleceniem i zachowuje negatywne wyniki. Nie zastępuje niezależnego holdoutu ani właściwej bramki R21.

```bash
python -B development_audit_d19_d24.py ../d19/d19-full.json.gz ../d20/d20-full.json.gz ../d21/d21-full.json.gz ../d22/d22-full.json.gz ../d23/d23-full.json ../d24/d24-full.json.gz --out reproduced-audit.json
python -B -m unittest -q test_development_audit
```
