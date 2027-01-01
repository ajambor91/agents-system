# Agenci

Agent to konto Linuksa połączone z agentem w OpenClaw. Zakłada go, prowadzi i usuwa polecenie `asystem agents`.

## Kto może wydawać polecenia

Root może wszystko. Zwykłe konto, także z grupy `user-system`, dostaje na początku odmowę `NO_RIGHT`. Możesz więc używać `sudo` albo nadać swojemu kontu prawo, na przykład do rozmowy z każdym agentem:

```bash
sudo asystem office grant --account jan --resource ipc/main/agents_manager/run --subtree --days 90
sudo asystem office grant --account jan --resource ipc/agents_manager_runtime/run_agent --subtree --days 90
```

Prawa są dwa, bo polecenie przechodzi przez dwie usługi. Więcej na stronie [Uprawnienia](authorization.md).

## Definicja agenta

Agenta opisuje katalog:

```text
agents/mimir/
├── config.json
├── personality/      pliki *.md, między innymi IDENTITY.md
└── scripts/          pliki *.js, może być pusty
```

Katalog `scripts/` musi istnieć, nawet pusty. Git pustych katalogów nie przechowuje, więc po sklonowaniu repozytorium utwórz go sam: `mkdir -p agents/mimir/scripts`.

Najmniejszy `config.json`:

```json
{
  "schema_version": 1,
  "kind": "agent-config",
  "name": "mimir",
  "user": "mimir",
  "model": "openai/gpt-6-sol"
}
```

| Pole | Znaczenie |
| --- | --- |
| `name` | Nazwa agenta i konta: małe litery, cyfry, `_` i `-`, do 32 znaków, na początku litera lub `_`. |
| `user` | Wymagane; wpisz to samo co w `name`. |
| `model` | Model w zapisie OpenClaw: dostawca, ukośnik, nazwa. |
| `shell_access` | `true` pozwala agentowi wykonywać polecenia. Domyślnie `false`. |
| `shell` | Inna powłoka logowania niż `agents-shell`. Musi należeć do roota i być w `/etc/shells`. |
| `home` | Inny katalog domowy niż `/home/NAZWA`. |
| `tools` | Polityka narzędzi OpenClaw: `allow`, `alsoAllow`, `deny`, `profile`. Nazwy z gwiazdką są odrzucane. |

Pliki osobowości agent może czytać, ale nie zmienić: należą do roota, a katalog domowy nie pozwala ich podmienić.

## Instalacja

```bash
sudo asystem agents install -p agents/mimir
```

Powstają kolejno: konto bez powłoki, katalog domowy, agent w OpenClaw, wpis w rejestrze, pliki osobowości, powłoka, narzędzia i skrypty. Błąd na którymkolwiek kroku cofa wszystkie poprzednie.

Gdy po dawnym agencie o tej nazwie coś zostało, instalacja wymienia to i odmawia. `--force` przenosi stary katalog domowy do `NAZWA.stale-CZAS` i sprząta resztę. Istniejącego konta Linuksa nie przejmuje nigdy.

## Logowanie do dostawcy modelu

```bash
sudo asystem agents login -n mimir
```

Polecenie podaje adres i kod. Kod wpisujesz w przeglądarce, a OpenClaw czeka na to do 15 minut. Wynik pokazuje:

```bash
sudo asystem agents login-status -n mimir
```

Ponowne `login` zwraca ten sam kod, a `--cancel` przerywa czekanie. Dostawca musi obsługiwać logowanie kodem; w innym razie polecenie podpowie, co wpisać ręcznie.

## Rozmowa

```bash
sudo asystem agents run -n mimir -m "Co masz dziś do zrobienia?"
```

To jedna tura: wiadomość i odpowiedź. Może trwać do 15 minut.

## Powłoka i narzędzia

Agent z `"shell_access": true` dostaje powłokę `agents-shell` i jedno narzędzie do poleceń, `shell_exec`. Własne narzędzia poleceń OpenClaw (`exec`, `process`) są zawsze zamknięte, bo działałyby na koncie bramy. Jak to działa, opisuje [Powłoka](shell.md).

Po zmianie definicji zainstalowanego agenta zastosuj właściwą część ponownie:

| Polecenie | Co stosuje |
| --- | --- |
| `asystem agents apply-shell -n NAZWA` | powłokę logowania |
| `asystem agents apply-personality -n NAZWA` | pliki osobowości |
| `asystem agents apply-tools -n NAZWA` | regułę sudo, narzędzie powłoki i politykę narzędzi |

Te polecenia czytają zainstalowaną definicję z `/var/lib/agents-system/NAZWA`, a nie tę z repozytorium. Brak `shell_access` odbiera powłokę.

## Co może iść naraz

| Praca | W tym samym czasie |
| --- | --- |
| tura agenta | tury innych agentów, razem najwyżej 8 |
| instalacja, usunięcie, `apply-*` | tury innych agentów, ale żadna druga taka zmiana |
| logowanie | tura tego samego agenta |

Zajęty agent nie ustawia nikogo w kolejce. Odpowiada od razu `agent_busy` i mówi, co trwa i od kiedy.

## Usunięcie

```bash
sudo asystem agents delete -n mimir
```

Znikają narzędzia, reguła sudo, konto z katalogiem domowym, agent w OpenClaw, dane i wpis w rejestrze. Przerwane usuwanie można powtórzyć. Klucz do usług danych unieważnia się osobno:

```bash
sudo asystem data-office unregister --account mimir
```
