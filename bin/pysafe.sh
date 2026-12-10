# shellcheck shell=bash
# Sourced by ttt and the other scripts here that start Python.
#
# Nothing runs from the directory you are in. `python -c` and `python -` would
# import from it first, and what these scripts run gets the device key.
# PYTHONSAFEPATH stops that from Python 3.11; an older one ignores it, so it is
# refused.
#
#   . pysafe.sh INTERPRETER
#
# Name the interpreter the script goes on to run: that one is checked. It is an
# argument so that a PY exported by the caller cannot stand in for it.
export PYTHONSAFEPATH=1
if [ -n "${PYTHONPATH:-}" ]; then  # an empty or relative entry means that directory too
  IFS=: read -r -a _entries <<<"$PYTHONPATH"
  PYTHONPATH=""
  for _e in ${_entries[@]+"${_entries[@]}"}; do
    case "$_e" in /*) PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$_e";; esac
  done
  export PYTHONPATH
fi
"$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
  _me="${0##*/}"
  echo "$_me: needs Python 3.11 or newer; $1 is older" >&2
  exit 3
}
