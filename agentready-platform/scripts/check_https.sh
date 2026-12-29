#!/bin/sh
# Send sample store data through the public address of a running `make demo` and check that nothing else is open.
# Usage: sh scripts/check_https.sh https://localhost [kept]
set -eu
base=$1
kept=${2:-}
compose="docker compose -f compose.yaml -f deploy/https.yaml"
call() { # expected status, then curl arguments
  expected=$1; shift
  got=$(curl -sk -o /tmp/ar-reply -w '%{http_code}' "$@")
  [ "$got" = "$expected" ] || { echo "FAIL  expected $expected, got $got: $*"; head -c 300 /tmp/ar-reply; exit 1; }
}
i=0
until curl -sk -o /dev/null "$base/login"; do
  i=$((i + 1)); [ "$i" -lt 30 ] || { echo "FAIL  no HTTPS answer"; exit 1; }; sleep 2
done

# Everything private happens inside the gateway container. Only the new store key comes out.
$compose run --rm -T --no-deps --entrypoint cat init /run/platform/demo-credentials.json \
  | $compose exec -T gateway sh -c 'umask 077; cat > /tmp/demo.json'
inside() { $compose exec -T gateway python - "$@" <<'PY'
import json, sys, urllib.request
owner = next(person for person in json.load(open("/tmp/demo.json")) if person["role"] == "owner")
def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"} | ({"Authorization": "Bearer " + token} if token else {})
    request = urllib.request.Request("http://127.0.0.1:8000" + path, json.dumps(body).encode() if body is not None else None, headers, method=method)
    return json.load(urllib.request.urlopen(request))
token = call("POST", "/auth/login", {"email": owner["email"], "password": owner["password"]})["token"]
if sys.argv[1] == "key":
    created = call("POST", "/stores/1/connector/key", {}, token)
    assert created["url"].startswith("https://"), created["url"]
    call("PUT", "/stores/1/costs", {"products": {"KAWA": 5000}, "order_costs": {"carrier": 1200, "packaging": 0, "payment_bps": 0}}, token)
    print(created["key"])
else:
    report = call("POST", "/stores/1/insights/v1/orders/report", {"days": 30}, token)
    assert report["contribution"] == 20000 - 2 * 5000 - 1200, report
    check = call("POST", "/stores/1/insights/v1/catalog/check", {"coupons": [{"kind": "percent", "value": 20}], "sold": {"KAWA": 9}}, token)
    assert check["items"][0]["stock_short"] and check["items"][0]["campaign_price"] == 8000, check
PY
}
json='Content-Type: application/json'
if [ -z "$kept" ]; then
  key=$(inside key | tr -d '\r\n')
  now=$(date -u +%Y-%m-%dT%H:%M:%S+00:00)
  day=$(date -u +%Y-%m-%d)
  orders="{\"currency\":\"PLN\",\"orders\":[{\"order_id\":\"9001\",\"occurred_at\":\"$now\",\"status\":\"completed\",\"shipping\":0,\"charged\":24600,\"lines\":[{\"line_id\":\"1\",\"sku\":\"KAWA\",\"label\":\"Kawa\",\"qty\":2,\"net_sales\":20000}]}]}"
  products="{\"source\":\"snapshot\",\"currency\":\"PLN\",\"day\":\"$day\",\"items\":{\"KAWA\":{\"net_unit_price\":10000,\"stock\":3}}}"
  call 200 -X PUT -H "X-AgentReady-Catalog: $key" -H "$json" -d "$orders" "$base/stores/1/insights/v1/orders"
  call 200 -X PUT -H "X-AgentReady-Catalog: $key" -H "$json" -d "$products" "$base/stores/1/insights/v1/catalog/daily"
  call 401 -X PUT -H "X-AgentReady-Catalog: wrong" -H "$json" -d "$orders" "$base/stores/1/insights/v1/orders"
  call 307 -X POST -H "X-AgentReady-Catalog: $key" -H "$json" -d '{}' "$base/stores/1/insights/v1/orders/report"
  call 200 -H "X-AgentReady-Catalog: $key" "$base/stores/1/insights/v1/summary"
  call 201 -X POST -H "X-AgentReady-Catalog: $key" -H "$json" -d '{"wp_user":1,"wp_name":"anna"}' "$base/stores/1/insights/v1/open"
  grep -q '/open#' /tmp/ar-reply
  call 307 "$base/stores/1/insights/v1/summary"
  call 200 "$base/open"
fi
call 200 "$base/login"
call 307 "$base/stores/1/connector"
call 307 "$base/me"
call 307 "$base/connector/plugin"
call 307 -X POST -H "$json" -d '{}' "$base/webhooks/stripe"
call 400 -X POST -H "$json" -H "Stripe-Signature: t=1,v1=00" -d '{}' "$base/webhooks/stripe"
inside report
$compose exec -T gateway rm /tmp/demo.json
rm -f /tmp/ar-reply
echo "HTTPS, store data and saved costs work. The private API is closed."
