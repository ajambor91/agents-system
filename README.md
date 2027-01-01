# Agents System

An environment for AI agents on Linux. Each agent has its own account, home directory and key; a human decides what it may do.

Środowisko dla agentów AI na Linuksie. Każdy agent ma własne konto, katalog domowy i klucz, a o tym, co mu wolno, decyduje człowiek.

> [!CAUTION]
> **An experiment, not for production.** The installer changes accounts, permissions and system services. Try it on a machine you can afford to lose.
>
> **Eksperyment, nie do pracy produkcyjnej.** Instalator zmienia konta, prawa i usługi systemu. Próbuj na maszynie, której nie szkoda.

## Documentation / Dokumentacja

| | English | Polski |
| --- | --- | --- |
| Website / Strona | [Read](https://ajambor91.github.io/agents-system/en/index.html) | [Czytaj](https://ajambor91.github.io/agents-system/pl/index.html) |
| In the repository / W repozytorium | [docs/en](docs/en/index.md) | [docs/pl](docs/pl/index.md) |
| What has changed / Co się zmieniło | [Changelog](docs/en/changelog.md) | [Dziennik zmian](docs/pl/changelog.md) |

## Quick start / Szybki start

Linux with systemd, Python 3.12 and `python3-cryptography` / Linux z systemd, Python 3.12 i `python3-cryptography`:

```bash
git clone https://github.com/ajambor91/agents-system.git
cd agents-system
sudo ./install/install.sh --yes --mode system
asystem --help
```

## Contributing / Współpraca

Everyone is welcome, whatever their experience: see [Development](docs/en/development.md). There is no licence yet, so ask before you reuse the code.

Każdy jest mile widziany, niezależnie od doświadczenia: zob. [Rozwój](docs/pl/development.md). Licencji jeszcze nie ma, więc przed użyciem kodu zapytaj.
