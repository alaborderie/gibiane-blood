#!/usr/bin/env python3
"""TRI7, QUA9 and CU27 written by SORT 'VTK', read back by meshio when it is there.

Each node must stand where VTK puts it in its cell: corners, mid-side nodes, then
faces x-, x+, y-, y+, z-, z+ and the middle. GIBIANE_BLOOD_BIN names another engine
than build/gibiane-blood. usage: python3 -B tests/test_vtk_complete.py
"""
import itertools
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import meshio
except ImportError:
    meshio = None

ROOT = Path(__file__).resolve().parent.parent
BINARY = Path(os.environ.get("GIBIANE_BLOOD_BIN", ROOT / "build" / "gibiane-blood")).resolve()
SQUARE = [(0, 0), (2, 0), (2, 2), (0, 2), (1, 0), (2, 1), (1, 2), (0, 1), (1, 1)]
RING = SQUARE[4:8]
CELLS = {
    34: [(0, 0, 0), (2, 0, 0), (0, 2, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2 / 3, 2 / 3, 0)],
    28: [(x, y, 0) for x, y in SQUARE],
    29: [(x, y, z) for z in (0, 2) for x, y in SQUARE[:4]] + [(x, y, z) for z in (0, 2) for x, y in RING]
    + [(x, y, 1) for x, y in SQUARE[:4]]
    + [(0, 1, 1), (2, 1, 1), (1, 0, 1), (1, 2, 1), (1, 1, 0), (1, 1, 2), (1, 1, 1)],
}
SCRIPT = """OPTI DIME 3 ;
A = 1. 2. 3. ; B = 5. 2. 3. ; C = 5. 8. 3. ; D = 1. 8. 3. ; V = 0. 0. 10. ;
T = CHAN 'QUAF' (MANU 'TRI3' A B D) ;
Q = CHAN 'QUAF' (MANU 'QUA4' A B C D) ;
H = CHAN 'QUAF' ((MANU 'QUA4' A B C D) VOLU 2 'TRAN' V) ;
SORT 'VTK' (T ET Q ET H) 'all' ;
SORT 'VTK' (Q ET H) 'known' ;
FIN ;
"""


def by_hand(path: Path):
    words = path.read_text().split()
    at = words.index("POINTS")
    count = int(words[at + 1])
    values = [float(w) for w in words[at + 3:at + 3 + 3 * count]]
    points = [values[3 * i:3 * i + 3] for i in range(count)]
    at = words.index("CELLS")
    numbers = iter(int(w) for w in words[at + 3:at + 3 + int(words[at + 2])])
    cells = [list(itertools.islice(numbers, size)) for size in numbers]
    codes = [int(w) for w in words[words.index("CELL_TYPES") + 2:]]
    return points, list(zip(codes, cells, strict=True))


@unittest.skipUnless(BINARY.is_file(), "no engine: blood build -o build/gibiane-blood")
class CompleteCellTests(unittest.TestCase):
    def test_nodes_stand_where_vtk_reads_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "all.dgibi"
            script.write_text(SCRIPT)
            done = subprocess.run([BINARY, "--out-dir", tmp, script], capture_output=True, text=True, timeout=20)
            self.assertEqual(done.returncode, 0, done.stdout)
            points, cells = by_hand(Path(tmp) / "all.vtk")
            self.assertEqual([code for code, _ in cells], [34, 28, 29, 29])
            if meshio is not None:
                # meshio 5.3 knows the number of triangle7, then fails to build one.
                read = meshio.read(Path(tmp) / "known.vtk")
                _, known = by_hand(Path(tmp) / "known.vtk")
                self.assertEqual([(b.type, len(b.data)) for b in read.cells], [("quad9", 1), ("hexahedron27", 2)])
                self.assertEqual([list(c) for b in read.cells for c in b.data], [nodes for _, nodes in known])
        for code, nodes in cells:
            places = CELLS[code]
            self.assertEqual(len(nodes), len(places))
            low = points[nodes[0]]
            for node, place in zip(nodes, places):
                for axis, half in enumerate((2, 3, 2.5)):
                    self.assertAlmostEqual(points[node][axis], low[axis] + half * place[axis], places=12)


if __name__ == "__main__":
    unittest.main()
