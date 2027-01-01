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

Sprawdzenie:

```bash
asystem system modules --running
systemctl status 'agents-system*'
```

Resztki po dawnej instalacji nie przeszkadzają i nie wymagają `--force`. Istniejąca, kompletna instalacja zatrzyma instalator: do jej odświeżenia służy reinstalacja.

## Uruchomienie kontenerów

Listy i urząd danych potrzebują kontenerów. Hasła i klucze założył już instalator.

```bash
sudo asystem agents_data_backend docker_up --run
sudo asystem agents_data_backend docker_status --show
```

Za pierwszym razem Docker pobiera i buduje obrazy, co może potrwać kilka minut. Po każdym rozruchu komputera wydaj `docker_up` ponownie.

## Aktualizacja

```bash
cd agents-system
git pull
sudo ./install/reinstall.sh --yes
```

Reinstalacja podmienia kod, a zachowuje ustawienia, prawa, klucze i dane. Gdy nowa wersja nie wstanie, wraca poprzednia.

Po zmianie kodu usług danych odtwórz też kontenery:

```bash
sudo asystem agents_data_backend docker_up --run --recreate
```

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

> `--purge-data` kasuje także dane, klucze, prawa i dzienniki instalatora. Tego nie da się cofnąć.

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
