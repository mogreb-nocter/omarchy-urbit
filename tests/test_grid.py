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
