# Kontrola opublikowanego eksperymentu, 11 grudnia 2026

Pobraliśmy czysty klon publicznego repozytorium dla rewizji `3d52a040f0eeccd59751c78a6651eb9d20d7fd9a`. Kontrolę wykonał zespół przygotowujący badanie. Użyto tych samych publicznych danych ze zweryfikowanej pamięci podręcznej oraz nowego katalogu roboczego dla artefaktów pośrednich, wag i prognoz. [Sprawdzona rewizja](https://github.com/DonkeyJJLove/do-t-log-observatory/tree/3d52a040f0eeccd59751c78a6651eb9d20d7fd9a)

Pełne odtworzenie poleceniem `python reproduce.py --cache data --out runs/reprodukcja --refit` zakończyło się kodem 0. Użyto Pythona 3.12.16, NumPy 2.3.5, SciPy 1.17.0, scikit-learn 1.8.0 i threadpoolctl 3.6.0. SHA-256 manifestu sprawdzonej rewizji wynosi `2be2fdb3e1abb030a36339bee03cc14d459bba1e718b85a294cced01206ae353`.

Odtworzono przygotowanie jednostek z archiwów, oba treningi, sześć skrótów modeli i ich rejestracji, prognozy i klucze ocen HDFS, BGL, Hadoop i OpenSSH. Zgodne były sumy wszystkich deterministycznych plików wynikowych oraz liczniki historycznych prób DEVELOPMENT HDFS i OpenStack. Ponownie ujawniono tę samą różnicę jednego wzorca w całym historycznym podziale HDFS. Dla archiwalnych modeli powtarzano wnioskowanie przy ustalonych wagach. Osobno sprawdzono, że samodzielny interfejs prognozy OpenSSH daje te same decyzje dla wszystkich 49 964 prefiksów testowych. Porównanie bajtowe pomija pliki zawierające zmienny pomiar czasu wykonania.

Jest to kontrola powtarzalności kodu i materiału dowodowego w tym środowisku. Walidacja prospektywna na kolejnej niezależnej instalacji pozostaje otwarta. [Instrukcja samodzielnej reprodukcji](../README.md) · [Macierze pomyłek i rozliczenie wymagań](wyniki.md)
