#!/usr/bin/env python3
"""SAUV and REST refuse a FIFO without opening it (Blood tests cannot make one).

usage: python3 -B tests/test_persist_fifo.py
GIBIANE_BLOOD_BIN names another engine than build/gibiane-blood.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = Path(os.environ.get("GIBIANE_BLOOD_BIN", ROOT / "build" / "gibiane-blood")).resolve()


@unittest.skipUnless(BINARY.is_file(), "no engine: blood build -o build/gibiane-blood")
class FifoTests(unittest.TestCase):
    def test_sauv_and_rest_refuse_a_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.mkfifo(root / "pipe")
            cases = [
                ("save.dgibi", "X = 1 ; OPTI 'SAUV' 'pipe' ; SAUV X ;", "SAUV : la cible n'est pas un fichier ordinaire"),
                ("load.dgibi", "OPTI 'REST' 'pipe' ; REST ;", "REST : ce n'est pas un fichier ordinaire"),
            ]
            for name, script, want in cases:
                with self.subTest(name):
                    (root / name).write_text(script + "\nFIN ;\n")
                    # Opening the FIFO would block: the timeout turns that into a failure.
                    done = subprocess.run(
                        [BINARY, "--data-dir", root, "--out-dir", root, root / name],
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(done.returncode, 1, done.stderr)
                    self.assertIn(want, done.stdout)
            self.assertTrue((root / "pipe").is_fifo())


if __name__ == "__main__":
    unittest.main()
