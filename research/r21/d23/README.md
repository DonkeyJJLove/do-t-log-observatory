# R21-D23 — rozdzielenie procesów i odmowa podpisu nieprawidłowej propozycji

**Status: kontrolowany dowód komponentowy granicy mediatora, nie niezależna kwalifikacja.** D21 wykazał, że podpisanie fałszywego bitu przez zaufanego mediatora nadal może oszukać odbiorcę. D23 oddziela proces autora propozycji, proces mediatora wyliczającego bit i proces odbiorcy. Propozycja to tylko numer generacji i rzeczywisty zapieczętowany deskryptor. Autor nie otrzymuje klucza MAC, nie ustala bitu efektu ani wyzwania odbiorcy. Mediator weryfikuje schemat, generację, seals i długość, czyta zapieczętowane bajty i wylicza efekt. Odbiorca generuje nonce, weryfikuje powiązanie poprzedniej generacji i podpis, odczytuje także rzeczywiste bajty jako oracle testowy. Kluczem dysponują mediator, odbiorca i zaufany harness; nie jest to model z niezależnym podpisem asymetrycznym ani arbitrażem organizacyjnym.

Procesy chronione ustawiają własną flagę PR_SET_DUMPABLE=0 (bez modyfikacji konfiguracji hosta). Testowy autor sprawdza wyłącznie uprawnienie do otwarcia /proc/<pid>/mem i katalogu /proc/<pid>/fd trzech własnych procesów pomocniczych, bez odczytu treści/deskryptorów. Zob. [PR_SET_DUMPABLE](https://man7.org/linux/man-pages/man2/PR_SET_DUMPABLE.2const.html), [ptrace i kontrole uprawnień](https://man7.org/linux/man-pages/man2/ptrace.2.html). Nie jest to dowód przeciw uprzywilejowanemu procesowi/capability CAP_SYS_PTRACE, złośliwemu jądru, wyciekom klucza poza tymi kanałami, DOS, kompromitacji mediatora ani wykonaniu dowolnego kodu w jego procesie. Wszystkie procesy działają jako ten sam użytkownik i nie stanowią niezależnych organizacyjnie domen. D23 nie sprawdza wpływu na żaden system użytkownika.

## Wynik LAB-DEBIAN, 17.12.2026

- 1600 poprawnych propozycji w jednym zależnym łańcuchu, 1600 podpisów, 1600 weryfikacji zgodnych z rzeczywistymi bajtami.
- 4800 nieprawidłowych propozycji (zły następny numer generacji, dodatkowy bajt rzekomego efektu, obiekt bez seals) odrzuconych przed podpisaniem, dokładnie trzy na zaakceptowaną generację.
- 6/6 prób otwarcia chronionych ścieżek pomocniczych odrzuconych przez jądro. Nie badano pełnego zestawu mechanizmów izolacji.
- CPU mediatora 132,33 ms w zaakceptowanych transakcjach, 45 334 152 bajty odczytanych danych propozycji; oracle odbiorcy odczytał 90 717 457 bajtów, cały czas ścienny z negatywnymi propozycjami i uruchomieniem 1,375 s. Brak równie mierzonego komparatora w tym doświadczeniu, nie jest to dowód przewagi wydajności.

[Raport](d23-full.json), SHA256 JSON `9999e00fe5a9e3a7b07fe10c8399e99a3d47d56059577b68737778baf9fc0775`. Jeden test jednostkowy sprawdzający prawidłowy i cztery nieprawidłowe warianty propozycji.

```bash
PYTHONPATH=../d21:../d22 python -B -m unittest -q
PYTHONPATH=../d21:../d22 python -B r21_d23.py --n 1600 --out reproduced-d23.json
```

D23 celowo nie udaje niezależnej granicy zaufania w wymagającym kwalifikacji środowisku produkcyjnym. Dowodzi jedynie, że w tej kontrolowanej architekturze mediator sam wyznacza bit, a wybrane próby dostępu i nieprawidłowe propozycje zostały odrzucone. Kolejny etap musi rozliczyć także rzeczywiste odczyty mediatora i porównać silniejsze referencje.
