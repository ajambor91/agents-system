# lib.office

Pliki obu urzędów, z tymi samymi zasadami odczytu i zapisu.

- `IPC_OFFICE`, `DATA_OFFICE` (`OfficeLayout`): jak dany urząd układa swój katalog.
- `OfficeFiles(directory, layout)`: reguły, klucze, zakazy, prawa i klucze prywatne.
  Każdy plik i katalog musi należeć do roota i nie może być zapisywalny dla innych;
  inaczej `ConfigurationInvalid`.
- `OfficeStorage(files)`: zapis w całości albo wcale, pod blokadą, z dziennikiem.
- `commands`: wspólne flagi i zdania poleceń obu urzędów.

Rozstrzyga `lib.authorization`; ta biblioteka tylko czyta i pisze.
