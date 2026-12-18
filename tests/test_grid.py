from pathlib import Path
import unittest

class Layout(unittest.TestCase):
    def test_compact(self):
        q=(Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        self.assertIn('maxColumns: 5',q.splitlines()[next(i for i,l in enumerate(q.splitlines()) if 'maxColumns:' in l)])
        self.assertIn('Lab (WIP)',q)
        self.assertIn('Qt.Key_1',q)
        self.assertIn('headerFocus',q)