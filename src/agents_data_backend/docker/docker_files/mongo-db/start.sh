#!/bin/bash
# Users and passwords of the database follow the files in /run/office at every start,
# whatever the volume remembers. They are set over a server without passwords that
# only this container can reach; the real one starts afterwards.
set -euo pipefail

mkdir -p /data/db
chown -R mongodb:mongodb /data/db
gosu mongodb mongod --dbpath /data/db --bind_ip 127.0.0.1 --port 27018 --fork --logpath /tmp/setup.log >/dev/null
mongosh --quiet --port 27018 /setup/users.js
gosu mongodb mongod --dbpath /data/db --shutdown >/dev/null
exec docker-entrypoint.sh mongod --auth --bind_ip_all
