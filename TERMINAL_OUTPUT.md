adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem
asystem              asystem-reinstall    
asystem-reconfigure  asystem-uninstall    
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem
<30>1 2026-12-31T15:08:31.211685Z adam-GF63-Thin-11UC agents-system-cli 418846 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:08:31.214054Z adam-GF63-Thin-11UC agents-system-cli 418846 application - ﻿Console initialized: modules=8 runtime_connected=True
● runtime: połączony

agents-system

Użycie
  asystem [tryb] <sekcja> <komenda> [flagi]

Sekcje
  agents   Agents Manager
           Instalacja, aktualizacja, wykonanie, stan i narzędzia lokalnych
           agentów OpenClaw.
  system   Agents System
           Publiczne API Agents System: lista modułów zainstalowanych i
           działających w runtime.

Moduły
  agents_data_backend   Backend trwałych danych, cache i streamów systemu
                        agentów.
  agents_shell          Wspólna powłoka w root runtime: wykonuje polecenie jako
                        użytkownik, który je wysłał.

Tryby wyjścia
  --human         czytelny, kolorowy widok (domyślny)
  --human-raw     czysty tekst bez kolorów
  --agent         zwarty JSON dla agenta
  --json          pełny JSON manifestu lub wyniku
  --interactive   interaktywna konsola

Pomoc sekcji: asystem <sekcja> --help
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend
<30>1 2026-12-31T15:08:48.914133Z adam-GF63-Thin-11UC agents-system-cli 418990 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:08:48.916174Z adam-GF63-Thin-11UC agents-system-cli 418990 application - ﻿Console initialized: modules=8 runtime_connected=True
agents_data_backend
Backend trwałych danych, cache i streamów systemu agentów.

Użycie
  asystem agents_data_backend <command> [flags]

Komendy
  docker_status
    Pokazuje brakujące i obce zasoby stacka Docker oraz stan zdrowia kontenerów.
    asystem agents_data_backend docker_status --show

  docker_refresh
    Ponownie wczytuje plik compose, skanuje Dockera i zwraca status.
    asystem agents_data_backend docker_refresh --run

  docker_up
    Tworzy brakujące zasoby z compose i uruchamia zatrzymane kontenery stacka. Zasobów
    bez etykiety stacka nie rusza.
    asystem agents_data_backend docker_up --run [--recreate] [--health-timeout SECONDS]

  docker_stop
    Zatrzymuje kontenery stacka w odwrotnej kolejności zależności.
    asystem agents_data_backend docker_stop --run [--timeout SECONDS]

  docker_remove
    Zatrzymuje i usuwa kontenery oraz sieci stacka. Wolumeny i obrazy zostają.
    asystem agents_data_backend docker_remove --force [--timeout SECONDS]

Pomoc komendy: asystem agents_data_backend <command> --help
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_status
<30>1 2026-12-31T15:08:58.660954Z adam-GF63-Thin-11UC agents-system-cli 419058 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:08:58.663311Z adam-GF63-Thin-11UC agents-system-cli 419058 application - ﻿Console initialized: modules=8 runtime_connected=True
docker_status
Pokazuje brakujące i obce zasoby stacka Docker oraz stan zdrowia kontenerów.

Użycie
  asystem agents_data_backend docker_status --show

Flagi
  --show
    Zwraca status stacka.
    wymagana · domyślnie: false
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_status --show
<30>1 2026-12-31T15:09:01.685899Z adam-GF63-Thin-11UC agents-system-cli 419089 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:09:01.687929Z adam-GF63-Thin-11UC agents-system-cli 419089 application - ﻿Console initialized: modules=8 runtime_connected=True
{"compose_file": "/opt/agents-system/src/agents_data_backend/docker/docker_files/docker-compose.yml", "plan": {"to_create": {"volume": [{"kind": "volume", "key": "mongodb_data", "name": "mongodb_data", "status": "missing"}], "network": [{"kind": "network", "key": "backend-network", "name": "backend-network", "status": "missing"}], "image": [{"kind": "image", "key": "app-data", "name": "agents-data-backend-app-data:latest", "status": "missing"}, {"kind": "image", "key": "app-comm", "name": "agents-data-backend-app-comm:latest", "status": "missing"}, {"kind": "image", "key": "app-sync", "name": "agents-data-backend-app-sync:latest", "status": "missing"}], "container": [{"kind": "container", "key": "app-data", "name": "app-data", "status": "missing"}, {"kind": "container", "key": "app-comm", "name": "app-comm", "status": "missing"}, {"kind": "container", "key": "app-sync", "name": "app-sync", "status": "missing"}, {"kind": "container", "key": "redis-cache", "name": "redis-cache", "status": "missing"}, {"kind": "container", "key": "redis-streams", "name": "redis-streams", "status": "missing"}, {"kind": "container", "key": "mongodb", "name": "mongodb", "status": "missing"}]}, "to_check": {"volume": [], "network": [], "image": [{"kind": "image", "key": "redis-cache", "name": "redis:7-alpine", "status": "managed"}, {"kind": "image", "key": "redis-streams", "name": "redis:7-alpine", "status": "managed"}, {"kind": "image", "key": "mongodb", "name": "mongo:6", "status": "managed"}], "container": []}, "conflicts": [], "drifted": []}, "health": {"overall": "down", "units": [], "problems": ["app-data: container does not exist", "app-comm: container does not exist", "app-sync: container does not exist", "redis-cache: container does not exist", "redis-streams: container does not exist", "mongodb: container does not exist"]}}
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_up
<30>1 2026-12-31T15:09:14.212651Z adam-GF63-Thin-11UC agents-system-cli 419187 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:09:14.214686Z adam-GF63-Thin-11UC agents-system-cli 419187 application - ﻿Console initialized: modules=8 runtime_connected=True
docker_up
Tworzy brakujące zasoby z compose i uruchamia zatrzymane kontenery stacka. Zasobów bez
etykiety stacka nie rusza.

Użycie
  asystem agents_data_backend docker_up --run [--recreate] [--health-timeout SECONDS]

Flagi
  --run
    Stawia stack.
    wymagana · domyślnie: false

  --recreate
    Odtwarza kontenery i obrazy stacka, których definicja w compose się zmieniła.
    domyślnie: false

  --health-timeout <integer>
    Maksymalny czas oczekiwania na zależności service_healthy.
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_up --run
<30>1 2026-12-31T15:09:18.381295Z adam-GF63-Thin-11UC agents-system-cli 419221 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:09:18.383325Z adam-GF63-Thin-11UC agents-system-cli 419221 application - ﻿Console initialized: modules=8 runtime_connected=True
{"created": {"volume": ["mongodb_data"], "network": ["backend-network"], "image": ["agents-data-backend-app-data:latest", "agents-data-backend-app-comm:latest", "agents-data-backend-app-sync:latest"], "container": ["redis-cache", "mongodb", "app-data", "redis-streams", "app-comm", "app-sync"]}, "recreated": [], "started": ["redis-cache", "mongodb", "app-data", "redis-streams", "app-comm", "app-sync"], "failed": {}, "drifted": [], "conflicts": [], "health": {"overall": "healthy", "units": [{"key": "app-data", "name": "app-data", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.454537458Z", "problems": []}, {"key": "app-comm", "name": "app-comm", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.637353889Z", "problems": []}, {"key": "app-sync", "name": "app-sync", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.735259807Z", "problems": []}, {"key": "redis-cache", "name": "redis-cache", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.22649273Z", "problems": []}, {"key": "redis-streams", "name": "redis-streams", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.539465225Z", "problems": []}, {"key": "mongodb", "name": "mongodb", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31Tadam@adam-GF63-Thin-11UC:~/projects/agents-system$ 

adam@adam-GF63-Thin-11UC:~/projects/agents-system$ docker containers
docker: unknown command: docker containers

Run 'docker --help' for more information
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ docker containers list
docker: unknown command: docker containers

Run 'docker --help' for more information
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ docker container list
CONTAINER ID   IMAGE                                 COMMAND                  CREATED          STATUS          PORTS                                                   NAMES
2586a8a373be   agents-data-backend-app-sync:latest   "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   0.0.0.0:3002->3002/tcp, [::]:3002->3002/tcp             app-sync
b39af32f93e5   agents-data-backend-app-comm:latest   "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   0.0.0.0:3001->3001/tcp, [::]:3001->3001/tcp             app-comm
4bfdbaf1cf39   redis:7-alpine                        "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   6379/tcp, 0.0.0.0:6380->6380/tcp, [::]:6380->6380/tcp   redis-streams
c19478dad7bf   agents-data-backend-app-data:latest   "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   0.0.0.0:3000->3000/tcp, [::]:3000->3000/tcp             app-data
f58c80de06b1   mongo:6                               "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   0.0.0.0:27017->27017/tcp, [::]:27017->27017/tcp         mongodb
b52c55c7d446   redis:7-alpine                        "docker-entrypoint.s…"   31 seconds ago   Up 30 seconds   0.0.0.0:6379->6379/tcp, [::]:6379->6379/tcp             redis-cache
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_up --run
<30>1 2026-12-31T15:12:24.021680Z adam-GF63-Thin-11UC agents-system-cli 422125 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:12:24.023893Z adam-GF63-Thin-11UC agents-system-cli 422125 application - ﻿Console initialized: modules=8 runtime_connected=True
{"created": {"volume": [], "network": [], "image": [], "container": []}, "recreated": [], "started": [], "failed": {}, "drifted": [], "conflicts": [], "health": {"overall": "healthy", "units": [{"key": "app-data", "name": "app-data", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.454537458Z", "problems": []}, {"key": "app-comm", "name": "app-comm", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.637353889Z", "problems": []}, {"key": "app-sync", "name": "app-sync", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.735259807Z", "problems": []}, {"key": "redis-cache", "name": "redis-cache", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.22649273Z", "problems": []}, {"key": "redis-streams", "name": "redis-streams", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.539465225Z", "problems": []}, {"key": "mongodb", "name": "mongodb", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.356775585Z", "problems": []}], "problems": []}}
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_up --recreate
<30>1 2026-12-31T15:12:42.728165Z adam-GF63-Thin-11UC agents-system-cli 422261 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:12:42.730262Z adam-GF63-Thin-11UC agents-system-cli 422261 application - ﻿Console initialized: modules=8 runtime_connected=True
{"created": {"volume": [], "network": [], "image": [], "container": []}, "recreated": [], "started": [], "failed": {}, "drifted": [], "conflicts": [], "health": {"overall": "healthy", "units": [{"key": "app-data", "name": "app-data", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.454537458Z", "problems": []}, {"key": "app-comm", "name": "app-comm", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.637353889Z", "problems": []}, {"key": "app-sync", "name": "app-sync", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.735259807Z", "problems": []}, {"key": "redis-cache", "name": "redis-cache", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.22649273Z", "problems": []}, {"key": "redis-streams", "name": "redis-streams", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.539465225Z", "problems": []}, {"key": "mongodb", "name": "mongodb", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.356775585Z", "problems": []}], "problems": []}}
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_up 
<30>1 2026-12-31T15:12:57.271921Z adam-GF63-Thin-11UC agents-system-cli 422379 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:12:57.274042Z adam-GF63-Thin-11UC agents-system-cli 422379 application - ﻿Console initialized: modules=8 runtime_connected=True
docker_up
Tworzy brakujące zasoby z compose i uruchamia zatrzymane kontenery stacka. Zasobów bez
etykiety stacka nie rusza.

Użycie
  asystem agents_data_backend docker_up --run [--recreate] [--health-timeout SECONDS]

Flagi
  --run
    Stawia stack.
    wymagana · domyślnie: false

  --recreate
    Odtwarza kontenery i obrazy stacka, których definicja w compose się zmieniła.
    domyślnie: false

  --health-timeout <integer>
    Maksymalny czas oczekiwania na zależności service_healthy.
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend 
<30>1 2026-12-31T15:13:05.671445Z adam-GF63-Thin-11UC agents-system-cli 422461 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:13:05.673488Z adam-GF63-Thin-11UC agents-system-cli 422461 application - ﻿Console initialized: modules=8 runtime_connected=True
agents_data_backend
Backend trwałych danych, cache i streamów systemu agentów.

Użycie
  asystem agents_data_backend <command> [flags]

Komendy
  docker_status
    Pokazuje brakujące i obce zasoby stacka Docker oraz stan zdrowia kontenerów.
    asystem agents_data_backend docker_status --show

  docker_refresh
    Ponownie wczytuje plik compose, skanuje Dockera i zwraca status.
    asystem agents_data_backend docker_refresh --run

  docker_up
    Tworzy brakujące zasoby z compose i uruchamia zatrzymane kontenery stacka. Zasobów
    bez etykiety stacka nie rusza.
    asystem agents_data_backend docker_up --run [--recreate] [--health-timeout SECONDS]

  docker_stop
    Zatrzymuje kontenery stacka w odwrotnej kolejności zależności.
    asystem agents_data_backend docker_stop --run [--timeout SECONDS]

  docker_remove
    Zatrzymuje i usuwa kontenery oraz sieci stacka. Wolumeny i obrazy zostają.
    asystem agents_data_backend docker_remove --force [--timeout SECONDS]

Pomoc komendy: asystem agents_data_backend <command> --help
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_refresh
<30>1 2026-12-31T15:13:12.654301Z adam-GF63-Thin-11UC agents-system-cli 422514 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:13:12.656426Z adam-GF63-Thin-11UC agents-system-cli 422514 application - ﻿Console initialized: modules=8 runtime_connected=True
docker_refresh
Ponownie wczytuje plik compose, skanuje Dockera i zwraca status.

Użycie
  asystem agents_data_backend docker_refresh --run

Flagi
  --run
    Wykonuje odświeżenie.
    wymagana · domyślnie: false
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ asystem agents_data_backend docker_refresh --run
<30>1 2026-12-31T15:13:14.887987Z adam-GF63-Thin-11UC agents-system-cli 422532 get_config - ﻿Configuration loaded: path=/etc/agents-system/app_env.json variables=65
<30>1 2026-12-31T15:13:14.890079Z adam-GF63-Thin-11UC agents-system-cli 422532 application - ﻿Console initialized: modules=8 runtime_connected=True
{"compose_file": "/opt/agents-system/src/agents_data_backend/docker/docker_files/docker-compose.yml", "plan": {"to_create": {"volume": [], "network": [], "image": [], "container": []}, "to_check": {"volume": [{"kind": "volume", "key": "mongodb_data", "name": "mongodb_data", "status": "managed"}], "network": [{"kind": "network", "key": "backend-network", "name": "backend-network", "status": "managed"}], "image": [{"kind": "image", "key": "app-data", "name": "agents-data-backend-app-data:latest", "status": "managed"}, {"kind": "image", "key": "app-comm", "name": "agents-data-backend-app-comm:latest", "status": "managed"}, {"kind": "image", "key": "app-sync", "name": "agents-data-backend-app-sync:latest", "status": "managed"}, {"kind": "image", "key": "redis-cache", "name": "redis:7-alpine", "status": "managed"}, {"kind": "image", "key": "redis-streams", "name": "redis:7-alpine", "status": "managed"}, {"kind": "image", "key": "mongodb", "name": "mongo:6", "status": "managed"}], "container": [{"kind": "container", "key": "app-data", "name": "app-data", "status": "managed"}, {"kind": "container", "key": "app-comm", "name": "app-comm", "status": "managed"}, {"kind": "container", "key": "app-sync", "name": "app-sync", "status": "managed"}, {"kind": "container", "key": "redis-cache", "name": "redis-cache", "status": "managed"}, {"kind": "container", "key": "redis-streams", "name": "redis-streams", "status": "managed"}, {"kind": "container", "key": "mongodb", "name": "mongodb", "status": "managed"}]}, "conflicts": [], "drifted": []}, "health": {"overall": "healthy", "units": [{"key": "app-data", "name": "app-data", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.454537458Z", "problems": []}, {"key": "app-comm", "name": "app-comm", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.637353889Z", "problems": []}, {"key": "app-sync", "name": "app-sync", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.735259807Z", "problems": []}, {"key": "redis-cache", "name": "redis-cache", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.22649273Z", "problems": []}, {"key": "redis-streams", "name": "redis-streams", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.539465225Z", "problems": []}, {"key": "mongodb", "name": "mongodb", "state": "running", "health": null, "exit_code": 0, "restart_count": 0, "started_at": "2026-12-31T15:10:08.356775585Z", "problems": []}], "problems": []}}
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ docker container list
CONTAINER ID   IMAGE                                 COMMAND                  CREATED         STATUS         PORTS                                                   NAMES
2586a8a373be   agents-data-backend-app-sync:latest   "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   0.0.0.0:3002->3002/tcp, [::]:3002->3002/tcp             app-sync
b39af32f93e5   agents-data-backend-app-comm:latest   "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   0.0.0.0:3001->3001/tcp, [::]:3001->3001/tcp             app-comm
4bfdbaf1cf39   redis:7-alpine                        "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   6379/tcp, 0.0.0.0:6380->6380/tcp, [::]:6380->6380/tcp   redis-streams
c19478dad7bf   agents-data-backend-app-data:latest   "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   0.0.0.0:3000->3000/tcp, [::]:3000->3000/tcp             app-data
f58c80de06b1   mongo:6                               "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   0.0.0.0:27017->27017/tcp, [::]:27017->27017/tcp         mongodb
b52c55c7d446   redis:7-alpine                        "docker-entrypoint.s…"   3 minutes ago   Up 3 minutes   0.0.0.0:6379->6379/tcp, [::]:6379->6379/tcp             redis-cache
adam@adam-GF63-Thin-11UC:~/projects/agents-system$ 
