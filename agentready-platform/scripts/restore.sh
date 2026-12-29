#!/bin/sh
# Bring the platform back from a backup, on this machine or on an empty one. Usage: make restore [ID=1a2b3c4d]
set -eu
id=${1:-latest}
compose="docker compose --profile backup"
if grep -q '^AR_DOMAIN=.' .env 2>/dev/null; then
  compose="docker compose -f compose.yaml -f deploy/https.yaml --profile backup"
fi

echo "This replaces all databases and store data with backup: $id"
echo "If there is data now, it is saved first as a \"before-restore\" backup."
if [ "${YES:-}" != 1 ]; then
  printf 'Type restore to continue: '
  read -r answer
  [ "$answer" = restore ] || { echo "Nothing was changed."; exit 1; }
fi

# Everything that writes stops. A running container keeps its old data open otherwise.
$compose build init backup
for service in backup woo-sync gateway console commerceflow-api commerceflow-worker knowledgecore-api; do
  $compose stop "$service" >/dev/null 2>&1 || true
done
$compose up -d --wait postgres
$compose run --rm -T init                             # creates the logins on an empty machine
$compose run --rm -T --no-deps backup restore "$id"
$compose run --rm -T init                             # brings an older backup up to the present version
$compose up -d --wait
echo "Restored. Sign in and check the newest orders before you let shops send data again."
