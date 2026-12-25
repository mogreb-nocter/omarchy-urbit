from pathlib import Path
import unittest

class Layout(unittest.TestCase):
    def test_compact(self):
        q=(Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        self.assertIn('maxColumns: 5',q.splitlines()[next(i for i,l in enumerate(q.splitlines()) if 'maxColumns:' in l)])
        self.assertIn('active: root.inLab', q.split('id: setupTabs')[1].split('text: "Setup"')[0])
        self.assertNotIn('Lab (WIP)', q)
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
  filterText:'tl', get ship(){return this.ships[this.shipIndex]}, rebuild, setShip, labRefresh, labBuilt:'', labPress:null, labStage:'', get labBusy(){return this.labPress!==null||this.labStage!==''},
  get inLab(){return this.shipIndex===this.ships.length}, get labItems(){return labTools()}, dismiss(){}, launch}
const pointerGate={reset(){}}, Qt={callLater(){}}, grid={positionViewAtBeginning(){}},
  Quickshell={execDetached(args){calls.push(args.slice(-2))}}, strings={t(k,s){return s}},
  labStatus={running:false}, labPeek={running:false}, labJob={running:false}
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

    def test_lab_is_a_tab_not_a_ship(self):
        import shutil
        import subprocess
        if not shutil.which('node'):
            self.skipTest('Node required to exercise QML handlers')
        q = (Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        handlers = q[q.index('  function load('):q.index('  function run(')]
        result = subprocess.run(['node', '-e', handlers + """
const assert = require('node:assert/strict'), calls = []
const root = {opened:true, loaded:true, ships:[], shipIndex:0, selectedIndex:0,
  filterText:'', get ship(){return this.ships[this.shipIndex]}, rebuild, setShip, labRefresh, labBuilt:'', labPress:null, labStage:'', get labBusy(){return this.labPress!==null||this.labStage!==''},
  styles:['native','illustrated','manual'],bitmaps:['groups'],
  get inLab(){return this.shipIndex===this.ships.length}, labNames:Array.from({length:30},(_,i)=>'hello'+i), bench:'', labAsk:'', labPower:'', labHelper:'/safe path/lab.py', launcher:'/safe path/launch.py', get labItems(){return labTools()}, script:'/safe path/urbit_layer.py',
  dismiss(){}, launch, setFilter}
const pointerGate={reset(){}}, Qt={callLater(){}}, grid={positionViewAtBeginning(){}},
  Quickshell={env(){return '/home/demo'},execDetached(args){calls.push(args)}}, strings={t(k,s){return s}}
const labStatus={running:false},labPeek={running:false},labJob={running:false},GridView={Contain:1};grid.positionViewAtIndex=i=>grid.last=i
const preference={setText(s){calls.push(s)}}
const tab=profile=>({profile,apps:[{title:'New pair',desk:'pair'}]})
root.ships=[tab('a'),tab('b')]
setShip(2)
assert.equal(root.inLab,true)
assert.equal(root.apps.length,32)
assert.deepEqual(labJob.command.slice(-2),['menu','names'])
labJob.running=false
labStatus.running=false;finishStatus({ready:true});assert.equal(root.labReady,true)
select(26);assert.equal(grid.last,26)
setFilter('hello2');select(3);launch(3)
assert.equal(root.bench,'hello22')
assert.equal(labJob.running,false,'background status blocked actions')
labPeek.running=false;labSeen({name:'hello22',busy:false,interrupted:false})
assert.deepEqual(labStatus.command.slice(-2),['summary','hello22'])
const tools=()=>root.apps.map(a=>(a.off?'-':'')+a.desk).join(' ')
assert.equal(tools(),'agent edit review -push -preview -power status')
launch(0);assert.deepEqual(calls.pop().slice(-3),['menu','agent','hello22'])
launch(1);assert.deepEqual(calls.pop().slice(-3),['menu','edit','hello22'])
launch(2);assert.deepEqual(calls.pop().slice(-3),['menu','review','hello22'])
for(const i of [3,4,5])launch(i)
assert.deepEqual(calls,[],'an unavailable press was sent or queued')
labStatus.running=false;finishStatus({message:'Running',power:'stop'});assert.deepEqual(calls,[])
assert.equal(tools(),'agent edit review push preview power status')
launch(4);assert.equal(tools(),'preview-zod preview-nec');assert.equal(root.selectedIndex,0)
labUnask();assert.equal(root.apps[root.selectedIndex].desk,'preview');assert.deepEqual(calls,[])
launch(5);assert.equal(tools(),'keep halt');assert.equal(root.apps[root.selectedIndex].desk,'keep')
launch(1);assert.deepEqual(calls,[],'a double-click confirmed Stop');launch(0)
labRequest('summary');launch(3)
assert.deepEqual(calls.pop().slice(-4,-1),['menu','push','hello22'])
assert.equal(tools(),'agent edit review -push -preview -power -status')
labStatus.running=false;finishStatus({message:'old',power:'stop'});assert.notEqual(root.labMessage,'old')
launch(4);assert.deepEqual(calls,[])
labSeen({name:'hello22',id:'other',busy:false,interrupted:true})
assert.match(root.labMessage,/Checking/,'another job was taken for this press')
root.labPress.at=0;labSeen({name:'hello22',id:'other',busy:false,interrupted:true})
assert.equal(tools(),'agent edit review -push -preview -power recover')
labBack();assert.equal(root.filterText,'hello2');assert.equal(root.selectedIndex,3)
setFilter('new a')
load(JSON.stringify({ships:[tab('c')],fleet:true,desktop:false}))
assert.equal(root.inLab,true);assert.equal(root.apps.length,1)
launch(0);assert.equal(calls.pop().at(-1),'create')
setFilter('');launch(31)
assert.deepEqual(calls.pop(),['omarchy-shell','thelifeandtimes.omabit.monitor','setup'])
root.apps=[{desk:'open'}];launch(0);assert.equal(calls.length,0)
setShip(2);assert.deepEqual(root.apps.map(a=>a.desk),['sync','doctor','appearance','fleet'])
load(JSON.stringify({ships:[tab('b'),tab('c')]}))
assert.equal(root.shipIndex,3);assert.equal(root.inLab,false)
setShip(4);launch(0);assert.deepEqual(calls.pop().slice(-3),['open','b','pair'])
setShip(-1);assert.equal(root.shipIndex,3)
setShip(1);load(JSON.stringify({ships:[]}))
assert.equal(root.shipIndex,1);assert.equal(root.headerFocus,true)
launch(0);assert.equal(calls.length,0)
root.headerFocus=false;root.choosing=true;rebuild();launch(2)
assert.equal(calls.pop(),'manual\\n');assert.equal(root.layout,'manual')
assert.equal(root.inLab,false);assert.equal(root.shipIndex,1)
setShip(0);setFilter('hello1');assert.equal(root.apps.length,11)
assert.equal(bitmap('../../pretend'), 'other')
assert.equal(bitmap('app'),'lab-app');setShip(1);assert.equal(bitmap('runner'),'other')
"""], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lab_artwork(self):
        import struct
        art = Path(__file__).resolve().parents[1] / 'art'
        for action in ['agent','app','new','edit','review','open','push','power','omabit','plate']:
            name = 'plate-lab' if action == 'plate' else f'lab-{action}-32'
            with self.subTest(name=name):
                data = (art / (name + '.png')).read_bytes()
                self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
                self.assertEqual(struct.unpack('>II', data[16:24]), (184,216) if action == 'plate' else (32,32))
