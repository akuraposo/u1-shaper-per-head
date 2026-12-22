"""One test: the local end-to-end run (tools/e2e_local.py) completes with sane values."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import e2e_local  # noqa: E402


class EndToEndTests(unittest.TestCase):
    def test_full_local_workflow(self):
        out = e2e_local.run(verbose=False)
        self.assertEqual(out['tower_problems'], [])
        self.assertEqual(out['tower_outside'], 0)
        self.assertTrue(out['reliable'])
        # analyzer recovered each truth within 1.5 Hz (X and Y)
        for head in range(4):
            mx, my = out['measured'][head]
            self.assertAlmostEqual(mx, e2e_local.TRUTH_X[head], delta=1.5)
            self.assertAlmostEqual(my, e2e_local.TRUTH_Y[head], delta=1.5)
        self.assertEqual(out['stored_heads'], [0, 1, 2, 3])
        self.assertEqual(out['saved_files'], 0)          # no global writes
        self.assertEqual(len(out['trace']), 6)
        for head, (xt, xf), (yt, yf) in out['trace']:
            sx, sy = out['stored'][head]
            self.assertEqual((xt, xf), ('mzv', sx))
            self.assertEqual((yt, yf), ('mzv', sy))
        self.assertGreater(out['ffi_impulses'], 0)


if __name__ == '__main__':
    unittest.main()
