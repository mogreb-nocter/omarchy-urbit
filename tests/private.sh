#!/bin/bash
set -eu
export OLD_BUS=${DBUS_SESSION_BUS_ADDRESS:-}
export TEST_ROOT=$(mktemp -d "$TMPDIR/urbit-fixture.XXXXXX")
trap 'rm -rf -- "$TEST_ROOT"' EXIT
export HOME=$TEST_ROOT XDG_CONFIG_HOME=$TEST_ROOT/config XDG_DATA_HOME=$TEST_ROOT/data XDG_STATE_HOME=$TEST_ROOT/state XDG_RUNTIME_DIR=$TEST_ROOT/run XDG_CACHE_HOME=$TEST_ROOT/cache
mkdir -m700 "$XDG_RUNTIME_DIR"
unset GNOME_KEYRING_CONTROL DISPLAY WAYLAND_DISPLAY
exec_test='set -eu; head -c 32 /dev/urandom | base64 | gnome-keyring-daemon --unlock --components=secrets >/dev/null; /usr/bin/python3 -IB tests/private.py'
dbus-run-session -- bash -c "$exec_test"