#!/bin/sh
# Start the temporary HTTPS address and print the line for wp-config.php.
set -eu
compose="docker compose -f compose.yaml -f deploy/tunnel.yaml"
$compose up -d --wait gateway
$compose up -d --force-recreate edge tunnel
i=0
while [ "$i" -lt 45 ]; do
  url=$($compose logs --no-log-prefix tunnel 2>&1 | grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -n 1 || true)
  if [ -n "$url" ]; then
    printf '\nTemporary address: %s\n\nwp-config.php:\n' "$url"
    printf "define( 'AR_CATALOG_URL', '%s' );\n\n" "$url"
    echo "Only connector requests with a store key pass. Everything else answers 404."
    echo "Stop it with: make tunnel-stop"
    exit 0
  fi
  i=$((i + 1))
  sleep 2
done
echo "No address yet. Look at: $compose logs tunnel" >&2
exit 1
