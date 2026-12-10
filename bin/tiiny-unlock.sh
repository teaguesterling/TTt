#!/usr/bin/env bash
# Unlock the Tiiny device's encrypted /data after a reboot / power-cycle.
#
# `ttt unlock` does the same thing and is the portable path — prefer it. This
# script stays for hosts where pcsvr keeps the key, and for scripting the
# unlock without the CLI.
#
# The device boots with /data (LUKS2, detached header) locked. Until it's
# unlocked, docker.service won't start (Requires=data-unlocked.target,
# ConditionPathIsMountPoint=/data) and the model API returns 502. This drives
# the same unlock the TiinyOS app uses:
#
#   POST /api/v1/account/unlock_with_auth_key  {auth_key}   -> data_state: unlocking
#   then poll /api/v1/connect until data_state == unlocked
#
# NOTE: unlock succeeds with the AUTH KEY ALONE — the main/decryption password
# is not required by this endpoint. Worth knowing when deciding where that key
# may be stored. If a password becomes required, set TIINY_MAIN_PASSWORD in the
# environment (never pass it as an argument) and this falls back to
# check_main_password first.
#
# Which device: the same lookup `ttt` uses, so the address and the key always
# belong together. TIINY_IP, TIINY_HOST and TIINY_AUTH_KEY work as for `ttt`.
set -uo pipefail
. "$(dirname "$(readlink -f "$0")")/pysafe.sh" python3 || exit 3  # imports nothing from cwd

HERE="$(dirname "$(readlink -f "$0")")"
# A selected device must supply address and key together: that is `ttt unlock`.
if [ -n "${TTT_DEVICE:-}${TTT_SELECT_CONFIG:-}" ]; then exec "$HERE/ttt" unlock; fi

e="$(python3 "$HERE/tiinylib.py" shell-env)" || exit 1
eval "$e"
BASE="$TL_AUTH_BASE"; KEY="$TL_KEY"
# A direct address needs to be told which vhost the request is for.
H=()
[ -z "$TL_DIRECT" ] || H=(-H "Host: ${TIINY_AUTH_HOST:-auth.api.tiiny}")
# Secrets reach curl on a file descriptor, never in argv (`ps` shows argv).
bearer() { printf 'Authorization: Bearer %s\n' "$KEY"; }

# data_state needs no token, so it answers even when the key is wrong.
state() {
  timeout 8 curl -sS "${H[@]}" -X POST -H 'Content-Type: application/json' \
    -d '{"auth_key":""}' "$BASE/connect" 2>/dev/null \
    | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("data_state","?"))
except Exception: print("?")' 2>/dev/null
}

cur=$(state)
echo "device data_state: $cur"
[ "$cur" = "unlocked" ] && { echo "already unlocked."; exit 0; }

# Optional password pre-check, only if one is provided via env (never an arg).
if [ -n "${TIINY_MAIN_PASSWORD:-}" ]; then
  echo "verifying main password…"
  timeout 15 curl -sS "${H[@]}" -X POST -H 'Content-Type: application/json' \
    -d @<(printf '{"main_password":"%s"}' "$TIINY_MAIN_PASSWORD") \
    "$BASE/account/check_main_password" >/dev/null 2>&1 || true
fi

echo "requesting unlock…"
resp=$(timeout 40 curl -sS "${H[@]}" -X POST -H 'Content-Type: application/json' \
  -d @<(printf '{"auth_key":"%s"}' "$KEY") "$BASE/account/unlock_with_auth_key" 2>/dev/null)
echo "  $(echo "$resp" | python3 -c 'import json,sys
try: d=json.load(sys.stdin); print("status:",d.get("status"),"data_state:",d.get("data_state"))
except Exception: print(sys.stdin.read()[:120])' 2>/dev/null)"

# data_state flips before the backend is ready, so wait on the model API too.
MODELS="$TL_BASE/v1/models"
echo "waiting for /data to mount and the backend to come up…"
for i in $(seq 1 45); do
  s=$(state)
  code=$(timeout 8 curl -sS -o /dev/null -w '%{http_code}' -H @<(bearer) "$MODELS" 2>/dev/null)
  if [ "$s" = "unlocked" ] && [ "$code" = "200" ]; then
    echo "  unlocked — model API ready (t+$((i*6))s)"; exit 0
  fi
  [ $((i % 3)) -eq 0 ] && echo "  t+$((i*6))s: data_state=$s model_api=$code"
  sleep 6
done
echo "unlock reported but the backend was not ready after ~4½ min — check 'ttt status'" >&2
exit 1
