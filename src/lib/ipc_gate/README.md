# lib.ipc_gate

Strażnik jednego runtime'u: rozstrzyga każde żądanie, zanim zobaczy je dispatcher.
Reguły i kolejność decyzji opisuje [AUTHORIZATION_CONTRACT.md](../../../AUTHORIZATION_CONTRACT.md),
a prawa nadaje [agents_ipc_office](../../agents_ipc_office/README.md).

```python
Runtime(settings, dispatcher, gate=IpcGate.for_runtime(configuration, "agents_manager_runtime"))
```

**Kto pyta.** Konto podaje jądro (`SO_PEERCRED`). Wyjątek jest jeden: główny
runtime (`main`) przekazuje polecenia dalej i dołącza podpisane poświadczenie,
kto go o to prosił. Kolejny runtime przyjmuje je tylko z konta `USER_SYSTEM`,
raz, przez 60 s, dla siebie i dla tej jednej treści. Prawo musi więc mieć osoba,
a nie wspólny runtime. Jedno polecenie `asystem agents …` pyta o dwa zasoby: w `main`
i w `agents_manager_runtime`.

**O co pyta.** Zasób powstaje z treści żądania:

| Żądanie | Zasób |
| --- | --- |
| `asystem agents run -n mimir` w głównym runtime | `ipc/main/agents_manager/run/mimir` |
| to samo w runtime agentów | `ipc/agents_manager_runtime/run_agent/mimir` |
| polecenie powłoki | `ipc/agents_shell/shell_exec` |
| pomoc | `ipc/main/help/agents_manager/run` |

Myślnik i podkreślenie to ta sama nazwa. Żądania, którego nie da się nazwać
jednoznacznie, strażnik odmawia także rootowi.

**Skąd wie.** `lib.office.OfficeFiles` czyta katalog `IPC_OFFICE_DIR`. Reguły (`rules.json`)
czyta raz, przy starcie; klucze, zakazy i prawa przy każdym żądaniu, więc zmiana
działa od razu. Każdy plik i katalog musi należeć do roota i nie może być
zapisywalny dla innych. Gdy reguł nie da się odczytać, runtime nie wstaje; gdy
później zepsują się zakazy albo klucze, odmawia każdemu (`OFFICE_UNAVAILABLE`).

Odmowa trafia do logu z kodem, kontem i zasobem, a do nadawcy jako błąd
`{"code", "message", "details"}`; `details.resource` to dokładnie to, co
trzeba nadać.
