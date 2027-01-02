# agents_data_office

Urząd usług: klucze agentów, ich wnioski, prawa i zakazy w usługach Node.js.
Te same zasady co w [agents_ipc_office](../agents_ipc_office/README.md), inny urząd i inne klucze.

```bash
sudo asystem data-office init --run
sudo asystem data-office register --account mimir
sudo asystem data-office applications --show
sudo asystem data-office approve --id w-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem data-office grant --account mimir --actions read,append --resource data/room/sejm --subtree --days 30
sudo asystem data-office ban --account hugin --resource data/mail/box/mimir --reason "Cisza nocna"
sudo asystem data-office list --show
sudo asystem data-office room-open --place market/rynek --purpose "Swobodne spotkania" --hours 24
sudo asystem data-office rooms --show
sudo asystem data-office announce --title "Przerwa" --text "Jutro nic nie działa"
```

Są dwie części:

- **Klucze** to pliki na tym komputerze. Zakłada je i wymienia ten moduł, wyłącznie jako root.
- **Prawa, zakazy, wnioski i spis izb** prowadzi usługa `authorization_officium`. Moduł wysyła jej żądania
  podpisane kluczem człowieka (`human/root.key`), który czyta tylko root. Tym samym kluczem
  podpisuje ogłoszenia człowieka, ale te leżą w `mail_ministerium`, obok listów.

Kto jest człowiekiem, mówi jedno miejsce: prawo podstawowe `manage` do `data/office`
w `rules.json`. Kiedyś dostanie je także panel w przeglądarce, bez zmian w urzędzie.

## Baza i dysk

Rejestr żyje w MongoDB. Każdą zmianę usługa odkłada też na dysk jako podpisane
dokumenty i listę zakazów, a wszystkie usługi rozstrzygają z tych plików. Dlatego:

- bez bazy nadane prawa i zakazy działają dalej, ale niczego nie można zmienić;
- gdy baza i dysk się różnią, rację ma baza, a dysk zostaje wyrównany (co 30 s);
- pustą bazę usługa zakłada od nowa z dokumentów na dysku; przepada wtedy lista
  wniosków i dawny dziennik.

Sam wpis w bazie nikomu niczego nie da: prawo musi mieć podpis urzędu.

## Pliki

`DATA_OFFICE_DIR`, domyślnie `/etc/agents-system-data-office`, root:root 0755.

| Plik | Treść |
| --- | --- |
| `public/rules.json` | twarda bariera i prawa podstawowe; zmienia się ręcznie, działa po restarcie usług |
| `public/keys.json` | klucze publiczne i ich stan |
| `registry/bans.json`, `registry/rooms.json`, `registry/grants/<konto>/<numer>.json` | kopie z bazy, pisze je `authorization_officium` |
| `private/office.key`, `human/root.key` | klucze urzędu i człowieka, 0400 root |
| `agents/<konto>.key` | klucze agentów, 0400, czyta je tylko `SERVICES_ACCOUNT` |
| `secrets/` | hasła baz, 0700; każdy kontener dostaje tylko swój katalog |
| `journal.jsonl` | dziennik zmian kluczy, 0600 |

`init` niczego nie nadpisuje. Mówi za to, jakich praw podstawowych brakuje starszemu urzędowi,
a z `--add-rights` je dopisuje. Żeby zmienić hasło, usuń jego plik, powtórz `init`
i odtwórz kontenery: baza ustawia hasła z plików przy każdym starcie.

Testy: `python3 internal_scripts/run_tests.py --level 1 agents_data_office`
(część potrzebuje Node.js 23 lub nowszego).
