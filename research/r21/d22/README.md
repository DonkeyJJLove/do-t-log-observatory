# R21-D22 — binarne pokwitowania i retencja deskryptora zapieczętowanej generacji

**Status: kontrolowany eksperyment kosztu i zgodności, nie kwalifikacja R21.** Kontynuacja [D21](../d21/README.md). Odbiorca utrzymuje żywy deskryptor poprzednio zaakceptowanej generacji i zna jej tożsamość. Nieodwracalne seals memfd dotyczą konkretnego inode. D22 sprawdza, czy jednokrotna weryfikacja seals poprzedniej generacji i utrzymanie jej deskryptora pozwalają zrezygnować z ponownego przesyłania starego FD. Każdy nowy uchwyt jest nadal sprawdzany, MAC wiąże oba obiekty, zakres, numer generacji, jednorazowe wyzwanie odbiorcy i bit efektu. Binarna koperta ma 125 bajtów, wersję/magic i przypięty schemat. Zmiana kodowania nie zastępuje wymogu zaufania mediatorowi.

Pięć ramion: JSON z dwoma FD; binarny z dwoma FD; binarny z jednym FD; binarny z jednym FD i dokładnym odczytem nowego obiektu przez odbiorcę, przechowującego kopię starych bajtów; binarny z jednym FD i dokładnym porównaniem fragmentów obu obiektów, rozstrzygającym od razu przy różnicy długości. Warianty odczytowe otrzymują uwierzytelniony kontekst obiektu, ale bit efektu oznaczony jako nieznany. Wszystkie ramiona używają tego samego transportu SOCK_SEQPACKET/SCM_RIGHTS, takiej samej procedury publikacji, tego samego strumienia generacji; w dwóch wariantach pokwitowaniowych producent wykorzystuje bufory już obecne w jego pamięci. Zestawy rozmiarów 4/16/64 KiB oraz 64/256/1024 KiB, z identycznym zapisem, zmianą pozycji bajtu, nową losową zawartością i zmianą długości. Ziarna 202612172201/02; 800 generacji w każdym przydziale, 8 sparowanych losowo uporządkowanych bloków w każdym. Jednostki w obrębie łańcucha zależne od poprzedniego stanu, powtórzenia to pomiar wydajności, nie zwiększenie liczby niezależnych jednostek.

Pomiar zawiera CPU mediatora/producenta (zapisy i seals nowego memfd, MAC, transfer) i CPU konsumenta (wyzwanie, odbiór, weryfikacja, porównanie w ramionach odczytowych, ACK), wall-time od pobierania wyzwania do ACK. Generowanie propozycji, bootstrap/genesis oraz dodatkowy audyt rzeczywistych bajtów poza mierzoną ścieżką. CPU konsumenta mierzone dla całej pętli, CPU producenta sumowane w kolejnych mierzonych transakcjach. Właściwe bajty memfd, liczba FD, payload pokwitowań oraz wysokowodne RSS konsumenta raportowane osobno. Nie są to pełne narzucone limity per sesja, pominięto m.in. narzut nagłówków IPC, koszt zewnętrznego przetwarzania wejścia, trwałe logowanie i operatora. D22 nie jest pomiarem rzeczywistego Collectora; Unix IPC to inny transport. Nie wolno przypisać wyniku przewadze nad OTel.

## Wynik LAB-DEBIAN, 17.12.2026

Wszystkie ramiona we wszystkich blokach poprawnie odtworzyły efekt netto wszystkich 800 generacji w obu przydziałach, sprawdzony przez osobny kod odczytujący rzeczywiste zapieczętowane bajty. Nie jest to zewnętrzny arbiter.

| Porównanie binarnego jednego FD | Małe obiekty | Duże obiekty |
|---|---:|---:|
| Redukcja CPU producent+odbiorca vs JSON dwa FD | 20,22% (8/8) | 15,37% (8/8) |
| Redukcja CPU vs binarny dwa FD | -0,12% (4/8) | 1,89% (7/8) |
| Redukcja CPU vs dokładny odczyt z pamięcią poprzedniej zawartości | 6,00% (7/8) | 33,85% (8/8) |
| Redukcja CPU vs silny porównujący fragmenty | 3,64% (6/8) | 12,64% (8/8) |
| Redukcja wall-time vs silny porównujący fragmenty | 3,41% (6/8) | 12,85% (8/8) |

Wartości to mediany sparowanych względnych zmian; ujemna oznacza wzrost kosztu. W dużych obiektach względem silnego odczytu fragmentami minimalna korzyść CPU 9,40%, p99 czasu ściennego spadł o medianę 23,96% w 8/8 bloków. W małych obiektach p99 wzrósł o medianę 1,92% (4/8 korzystnych bloków). Payload binarny 100 000 bajtów na 800 generacji vs mediana 197 015/198 866 przy JSON. Odczyty przez konsumenta: zero dodatkowych bajtów zawartości dla poświadczeń, 23 576 252/251 788 728 bajtów dla porównań fragmentów (nie wliczając oracle). Mediana CPU całej mierzonej ścieżki dla dużych obiektów: 258,55 ms binarny jeden FD, 265,07 ms binarny dwa FD, 295,03 ms odczyt fragmentów, 387,47 ms z pamięcią, 302,58 ms JSON. Małe odpowiednio 153,93/156,79/159,56/163,02/193,38 ms. Wszystkie decyzje remisują i silna równie poinformowana referencja binarna dwa FD jest zbliżona kosztowo; brak kwalifikacji R21.

[Pełny raport](d22-full.json.gz), SHA256 rozpakowanego JSON `60d58817403c74a964387a8a87a3858b2b9dc6e254f327a438dc95392b709d85`. Cztery nowe testy jednostkowe: przekształcenia, MAC i kontekst, dokładny odczyt fragmentów, realny transfer FD. 
```bash
PYTHONPATH=../d21 python -B -m unittest -q
PYTHONPATH=../d21 python -B r21_d22.py --n 800 --repeats 8 --out reproduced-d22.json
```
