#!/bin/bash
# Users and passwords of the database follow the files in /run/office at every start,
# whatever the volume remembers. They are set over a server without passwords that
# only this container can reach; the real one starts afterwards.
set -euo pipefail

mkdir -p /data/db
chown -R mongodb:mongodb /data/db
# Without this the reason would stay in a file inside the container, and docker logs would be empty.
if ! gosu mongodb mongod --dbpath /data/db --bind_ip 127.0.0.1 --port 27018 --fork --logpath /tmp/setup.log >/dev/null; then
  if grep -q "Invalid featureCompatibilityVersion" /tmp/setup.log; then
    echo "Wolumen mongodb_data pochodzi ze starszej wersji MongoDB. Dane są nietknięte. Przejście opisuje docs/pl/installation.md, rozdział Aktualizacja." >&2
  else
    grep -E '"s":"(E|F)"' /tmp/setup.log | tail -n 5 >&2 || tail -n 5 /tmp/setup.log >&2
  fi
  exit 1
fi
mongosh --quiet --port 27018 /setup/users.js
gosu mongodb mongod --dbpath /data/db --shutdown >/dev/null
exec docker-entrypoint.sh mongod --auth --bind_ip_all
