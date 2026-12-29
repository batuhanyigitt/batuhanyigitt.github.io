#!/bin/sh
# Add a shop to a running platform the way a person does, then ask its documents as its owner.
set -eu
name="Kawa $(date +%s)"
email="owner-$(date +%s)@kawa.example"
out=$(printf '%s\nsklep-kawa.pl\n%s\nAnna\n\n' "$name" "$email" | make -s new-store TTY=-T)
store=$(printf '%s' "$out" | sed -n 's/.*(store number \([0-9]*\)).*/\1/p')
password=$(printf '%s' "$out" | sed -n 's/.*Password: \([^ ]*\)$/\1/p' | tail -1)
[ -n "$store" ] && [ -n "$password" ] || { echo "FAIL  no shop was created"; exit 1; }
mkdir -p "stores/$store/public" "stores/$store/internal"
printf '# Zwroty\n\nMasz 30 dni na zwrot towaru od dnia dostawy.\n' > "stores/$store/public/zwroty.md"
printf 'Marża na kawie wynosi 42 procent.\n' > "stores/$store/internal/marze.txt"
make -s store-docs STORE="$store"
printf '%s\n' "$email" "$password" "$name" "$store" | docker compose exec -T gateway python -c '
import json, sys, urllib.request
email, password, name, store = sys.stdin.read().splitlines()
def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"} | ({"Authorization": "Bearer " + token} if token else {})
    request = urllib.request.Request("http://127.0.0.1:8000" + path, json.dumps(body).encode() if body else None, headers, method=method)
    return json.load(urllib.request.urlopen(request))
token = call("POST", "/auth/login", {"email": email, "password": password})["token"]
stores = [item for org in call("GET", "/me", token=token)["organizations"] for item in org["stores"]]
assert [(item["name"], str(item["id"])) for item in stores] == [(name, store)], stores
def ask(question, view):
    return call("POST", f"/stores/{store}/knowledge/ask", {"question": question, "language": "pl", "view": view}, token)
assert "30 dni" in ask("Ile dni mam na zwrot towaru?", "customer")["answer"]
assert "42" in ask("Jaka jest marża na kawie?", "team")["answer"]
assert ask("Jaka jest marża na kawie?", "customer")["status"] == "insufficient_evidence"
print("new shop ok: own store only, public and internal documents kept apart")
'
