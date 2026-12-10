# shellcheck shell=bash
# Sourced by ttt and the other scripts here that start Python.
#
# Nothing runs from the directory you are in. `python -c` and `python -` would
# import from it first, and what these scripts run gets the device key.
# PYTHONSAFEPATH stops that from Python 3.11; an older one ignores it, so it is
# refused. Checks $PY if the script set one, else python3.
export PYTHONSAFEPATH=1
if [ -n "${PYTHONPATH:-}" ]; then  # an empty or relative entry means that directory too
  IFS=: read -r -a _entries <<<"$PYTHONPATH"
  PYTHONPATH=""
  for _e in ${_entries[@]+"${_entries[@]}"}; do
    case "$_e" in /*) PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$_e";; esac
  done
  export PYTHONPATH
fi
"${PY:-python3}" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
  _me="${0##*/}"
  echo "$_me: needs Python 3.11 or newer; ${PY:-python3} is older" >&2
  exit 3
}
