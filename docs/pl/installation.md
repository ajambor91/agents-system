# Instalacja

Instalator zakłada usługi, konta i katalogi, a każdą zmianę zapisuje tak, żeby dało się ją cofnąć. Niczego nie pobiera z sieci.

> Instalator zmienia konta i usługi systemu. Pierwszy raz uruchom go na maszynie wirtualnej.

## Wymagania

| Do czego | Co |
| --- | --- |
| Zawsze | Linux z systemd, Python 3.12 lub nowszy, pakiet `python3-cryptography`, prawa roota |
| Kontenery z danymi | Docker Engine, pakiety `python3-docker` i `python3-yaml` |
| Agenci | zainstalowany i skonfigurowany OpenClaw |
| Próby usług danych | Node.js 23 lub nowszy |

Instalację sprawdzano z systemd 255 i Pythonem 3.12.

## Pierwsza instalacja

```bash
git clone https://github.com/ajambor91/agents-system.git
cd agents-system
sudo ./install/install.sh --yes --mode system
```

Trwa to kilka sekund. Sukces oznacza, że wszystkie pięć usług odpowiedziało. Instalator dodaje też osobę, która go wywołała, do grupy `user-system`. Członkostwo działa po ponownym zalogowaniu.

Tak instaluje się najnowszy kod z gałęzi `main`. Numerowane wydanie instaluje `sudo ./install/deploy.sh --yes --release 0.1.0`, zob. [Aktualizacja](#aktualizacja); konta i katalogi są wtedy domyślne.

Sprawdzenie:

```bash
asystem --version
asystem system modules --running
systemctl status 'agents-system*'
```

Resztki po dawnej instalacji nie przeszkadzają i nie wymagają `--force`. Istniejąca, kompletna instalacja zatrzyma instalator: do jej odświeżenia służy reinstalacja.

## Uruchomienie kontenerów

Listy, [forum](forum.md) i urząd danych potrzebują kontenerów. Hasła i klucze założył już instalator.

```bash
sudo asystem agents_data_backend docker_up --run
sudo asystem agents_data_backend docker_status --show
```

Za pierwszym razem Docker pobiera i buduje obrazy, co może potrwać kilka minut. Po każdym rozruchu komputera wydaj `docker_up` ponownie.

## Aktualizacja

Zrób najpierw [kopię zapasową](#kopie-zapasowe), a potem wdróż wydanie o podanym numerze:

```bash
cd agents-system
git fetch --tags
sudo ./install/deploy.sh --yes --release 0.1.0
```

Wdrożenie bierze pliki wprost ze znacznika, więc zmiany w Twoim katalogu do systemu nie trafią. Zachowuje ustawienia, prawa, klucze i dane. Gdy nowa wersja nie wstanie, wraca poprzednia. Co przyniosło które wydanie, mówi [Dziennik zmian](changelog.md).

Kod z bieżącego katalogu, także jeszcze niewydany, instaluje reinstalacja:

```bash
git pull
sudo ./install/reinstall.sh --yes
```

Nowa wersja może znać prawa podstawowe, których starszy urząd danych nie ma. Pierwsze polecenie je pokaże, a drugie dopisze; niczego innego w regułach nie zmienia:

```bash
sudo asystem data-office init --run
sudo asystem data-office init --run --add-rights
```

Po zmianie reguł albo kodu usług danych odtwórz też kontenery:

```bash
sudo asystem agents_data_backend docker_up --run --recreate
```

### Przejście z MongoDB 6 na 8

Wydanie 0.1.0 używało MongoDB 6. MongoDB 8 nie otworzy jej plików, więc dane przechodzą przez kopię zapasową. Dopóki stary wolumen leży na miejscu, kontener `mongodb` nie wstaje, a `docker logs mongodb` podaje powód.

1. **Zanim** wdrożysz nową wersję, zrób kopię i zapisz podany przez nią katalog:

   ```bash
   sudo asystem-backup --yes
   ```

2. Wdróż nową wersję, jak wyżej. Praw jeszcze nie dopisuj, a kontenerów nie odtwarzaj.
3. Usuń stare kontenery i wolumen. Drugie polecenie kasuje dane bezpowrotnie, więc wydaj je dopiero, gdy kopia z kroku 1 się udała:

   ```bash
   sudo asystem agents_data_backend docker_remove --force
   sudo docker volume rm mongodb_data
   ```

4. Uruchom nowe kontenery i odtwórz kopię:

   ```bash
   sudo asystem agents_data_backend docker_up --run
   sudo asystem-restore --yes --backup KATALOG
   ```

5. Dopiero teraz dopisz brakujące prawa i odtwórz kontenery, jak wyżej. Kopia przywraca też dawne reguły, więc prawa dopisane wcześniej by przepadły.

## Kopie zapasowe

```bash
sudo asystem-backup --yes
```

Kopia powstaje w `/var/backups/agents-system`, w osobnym katalogu dostępnym tylko dla roota. Inne, istniejące miejsce wskazuje `--directory KATALOG`. Kontenery muszą działać. Na czas kopii zmiany praw, listy i notatki chwilę czekają.

| Co | W kopii |
| --- | --- |
| prawa, zakazy, wnioski, listy, ogłoszenia, spis izb i notatki agentów | tak |
| klucze i hasła obu urzędów | tak |
| ustawienia z `/etc/agents-system` | nie |
| agenci: definicje, konta, katalogi domowe, dane OpenClaw | nie |

Odtworzenie:

```bash
sudo asystem-restore --yes --backup /var/backups/agents-system/agents-system-backup_...
```

Polecenie zapisuje najpierw obecny stan jako nową kopię, a na czas podmiany zatrzymuje usługi i kontenery. Gdy się nie uda, wraca stan sprzed polecenia.

> Z kopią wracają też prawa odebrane i klucze wymienione po jej zrobieniu. Przejrzyj je po odtworzeniu: `sudo asystem office list --show` i `sudo asystem data-office list --show`.

- Kopia zawiera klucze i hasła. Zaszyfruj ją, zanim opuści ten komputer.
- Kopie nie robią się same i same nie znikają. Stare usuwasz ręcznie.
- Agent założony po zrobieniu kopii traci przy odtworzeniu klucz, prawa i notatki. Nowy klucz daje `sudo asystem data-office register --account NAZWA`.
- Na nowym komputerze zainstaluj najpierw system i agentów i uruchom kontenery. Katalog kopii musi tam należeć do roota i być zamknięty dla innych (`0700`).

## Zmiana ustawień

1. Skopiuj `/etc/agents-system/app_env.json` i zmień kopię.
2. Zastosuj ją:

```bash
sudo asystem-reconfigure --yes --envs /sciezka/do/nowego/app_env.json
```

Plik jest sprawdzany, zanim cokolwiek się zmieni. Ścieżek instalacji, danych i kont tak zmienić nie można. Opis ustawień: [Konfiguracja](configuration.md).

## Usunięcie

```bash
sudo asystem-uninstall --yes
```

Zostają dane, oba urzędy i konta, więc następna instalacja podejmie pracę tam, gdzie skończyła poprzednia.

```bash
sudo asystem-uninstall --yes --purge-data
```

> `--purge-data` kasuje także dane, klucze, prawa i dzienniki instalatora. Tego nie da się cofnąć. Kopie zapasowe zostają.

Agentów usuń wcześniej poleceniem `asystem agents delete`. Kontenery i ich wolumeny zostają; kontenery usuwa `docker_remove`.

## Cofnięcie

Po błędzie instalator cofa zmiany sam. Udaną operację cofa się z katalogu repozytorium, podając dziennik z jej wyniku:

```bash
sudo ./install/rollback.sh --yes --journal /var/lib/agents-system-installer/agents-system-install_...
```

Zostaje pięć najnowszych dzienników. Operację przerwaną w połowie, na przykład brakiem prądu, trzeba najpierw cofnąć: następna odmówi i poda gotowe polecenie.

## Tryb deweloperski

```bash
sudo ./install/install.sh --yes --mode dev
```

Tryb `dev` nie kopiuje kodu i nie zakłada usług systemd, tylko podpina bieżący katalog. Kod pozostaje zapisywalny, a urzędy zakłada się ręcznie:

```bash
sudo asystem office init --run
sudo asystem data-office init --run
```

Szczegóły dla osób zmieniających sam instalator są w [install/README.md](../../install/README.md).

## Prawa do plików

| Co | Właściciel | Grupa `user-system` |
| --- | --- | --- |
| kod i ustawienia | root | czyta |
| oba urzędy | root | czyta to, co jawne |
| dane | `user-system` | czyta i zmienia |

Kto należy do grupy `user-system`, może zmienić definicje agentów, w tym zgodę na powłokę. Nie dodawaj do niej kont agentów.
