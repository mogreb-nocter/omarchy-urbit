from pathlib import Path
import unittest

class Layout(unittest.TestCase):
    def test_compact(self):
        q=(Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        self.assertIn('maxColumns: 5',q.splitlines()[next(i for i,l in enumerate(q.splitlines()) if 'maxColumns:' in l)])
        self.assertIn('Lab (WIP)',q)
        self.assertIn('Qt.Key_1',q)
        self.assertIn('headerFocus',q)

    def test_fleet_controls(self):
        q = (Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        self.assertIn('thelifeandtimes.omabit.monitor', q.split('function launch(index)')[1].split('function run(')[0])
        self.assertIn('positionViewAtIndex(root.shipIndex', q)
        self.assertIn('fleet.route', q)
        self.assertNotIn('app-fleet-connect', q)

    def test_refresh_never_retargets_enter(self):
        import shutil
        import subprocess
        if not shutil.which('node'):
            self.skipTest('Node required to exercise QML handlers')
        q = (Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        handlers = q[q.index('  function load('):q.index('  function run(')]
        subprocess.run(['node', '-e', handlers + """
const assert = require('node:assert/strict'), calls = []
const root = {opened:true, loaded:true, ships:[], shipIndex:1, selectedIndex:0,
  filterText:'tl', get ship(){return this.ships[this.shipIndex]}, rebuild, setShip,
  dismiss(){}, launch}
const pointerGate={reset(){}}, Qt={callLater(){}}, grid={positionViewAtBeginning(){}},
  Quickshell={execDetached(args){calls.push(args.slice(-2))}}, strings={t(k,s){return s}}
const tab = profile => ({profile, apps:[{title:'Tlon',desk:'groups'}]})
root.ships=[tab('a'),tab('b')]
load(JSON.stringify({ships:[tab('b'),tab('a')]}))
assert.equal(root.ship.profile,'b')
load(JSON.stringify({ships:[tab('a')]}))
launch(root.selectedIndex)
assert.deepEqual(calls,[])
assert.equal(root.filterText,'')
assert.equal(root.ship,undefined)
root.headerFocus=false; setShip(0); launch(0)
assert.deepEqual(calls,[['a','groups']])
"""], check=True)
