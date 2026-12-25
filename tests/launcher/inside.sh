#!/bin/bash
# Runs in the sandbox that test_launcher.py builds. Nothing here can see the real home, network or bus.
set -u
export PYTHONDONTWRITEBYTECODE=1
mkdir -p -m 700 /tmp/run /tmp/h /tmp/state /tmp/lab /tmp/stub /tmp/fake /tmp/cfg
cp -r /shell/Commons /shell/Ui /tmp/cfg/
cp /fixture/OverlayWindow.qml /tmp/cfg/Ui/
cp /fixture/shell.qml /tmp/cfg/
# A layer-shell namespace needs a compositor. That one line is the only change to the launcher.
cp -r /plug /tmp/cfg/plug
sed -i '/WlrLayershell.namespace:/d' /tmp/cfg/plug/UrbitApps.qml
for name in omarchy-launch-editor omarchy-launch-terminal omarchy-shell notify-send chromium docker; do
  printf '#!/bin/sh\necho "%s $*" >> /tmp/fake/launched\n' "$name" > "/tmp/stub/$name"
  chmod +x "/tmp/stub/$name"
done
printf '#!/bin/sh\n' > /tmp/stub/hyprctl && chmod +x /tmp/stub/hyprctl
if [[ ${MODE:-} != none ]]; then
  release=$(printf 'b%.0s' {1..64})
  mkdir -p "/tmp/cache/omabit/releases/$release/bin" /tmp/state/omabit/bootstrap
  cp /fixture/omabit "/tmp/cache/omabit/releases/$release/bin/omabit"
  cp /fixture/omabit "/tmp/cache/omabit/releases/$release/bin/urbit-collector"
  chmod +x /tmp/cache/omabit/releases/*/bin/*
  echo "{\"profiles\":{\"default\":{\"active\":\"$release\"}}}" > /tmp/state/omabit/bootstrap/state.json
fi
python3 -IB - <<'EOF'
import json, os, pathlib, sys
sys.path.insert(0, '/plug')
import lab
for name in ('hello', 'other'):
    folder = pathlib.Path('/tmp/lab')/name
    lab.scaffold(folder, name)
    (folder/'omabit.manifest').write_text(json.dumps(dict(project=name, ships=[dict(id=i, ship='~'+i) for i in ('zod', 'nec')])))
if os.getenv('MODE') not in ('none', 'stock'):
    os.environ['DELAY'] = '0'
    lab.Project('/tmp/lab/hello').adopt('r1:' + 'a'*32 + ':1')
EOF
rm -f /tmp/fake/observed
python3 -B /fixture/ships.py &
sleep 0.2
eval "${BEFORE_SHELL:-}"
timeout 80 quickshell -n -p /tmp/cfg 2>&1 | tee /tmp/fake/log | grep -o 'STEP {.*'
sleep "${AFTER:-0}"
echo "FILES"
python3 -IB - <<'EOF'
import json, pathlib
root, lines = pathlib.Path('/tmp/fake'), lambda p: p.read_text().splitlines() if p.exists() else []
state = pathlib.Path('/tmp/state/urbit-lab/hello')
print(json.dumps(dict(
    submitted=lines(root/'submitted'), observed=len(lines(root/'observed')), launched=lines(root/'launched'),
    pending=(state/'pending.json').exists(), results=[json.loads(p.read_text())['result'] for p in sorted(state.glob('*-receipt.json'))
                                                      if 'result' in json.loads(p.read_text())],
    projects=sorted(p.name for p in pathlib.Path('/tmp/lab').iterdir()),
    leaked=[p.name for p in state.glob('job.json') if 'SECRET' in p.read_text()]
           + [str(p) for d in ('state', 'h', 'run') for p in pathlib.Path('/tmp', d).rglob('*')
              if p.is_file() and '0v5.fakes' in p.read_text(errors='replace')],
    warnings=[l for l in lines(root/'log') if 'plug/UrbitApps.qml' in l or 'shell.qml' in l and 'rror' in l])))
EOF
