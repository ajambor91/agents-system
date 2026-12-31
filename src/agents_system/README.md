# agents_system

Publiczny moduł wspólnego runtime. Przyjmuje od konsoli wszystkie komendy i
przekazuje je modułom, a sam wykonuje sekcję `asystem system`:

| Komenda | Działanie |
| --- | --- |
| `asystem system modules --installed` | Moduły z plików JSON w `INSTALLED_MODULES_DIR`; działa też bez runtime. |
| `asystem system modules --running` | Moduły działające w runtime. |
| `asystem system logging --level DEBUG` | Poziom logowania działającego runtime, do jego restartu. Na stałe ustawia go `AGENTS_MANAGER_LOG_LEVEL`. |

`Application(configuration, manifests)` ma trzy metody publiczne:

- `execute(method_name, flags, module_name)`: komenda tego modułu albo, gdy
  podano inny `module_name`, metoda `execute` tamtego modułu;
- `help(method_name, flags, module_name)`: tak samo dla pomocy;
- `initialize(runtime_api)`: woła ją runtime po zbudowaniu modułów. Bez tego
  aplikacja działa lokalnie i nie sięga do innych modułów.

Komendy opisuje [`resources/agents_system.module.json`](resources/agents_system.module.json);
po nazwie można wywołać tylko te z `AppService.COMMANDS`.

Budowa: `app/services/app_service.py` wybiera komendę, `asystem.py` działa
lokalnie, `asystem_remote.py` w runtime, a `installed_modules.py` czyta rejestry
modułów.
