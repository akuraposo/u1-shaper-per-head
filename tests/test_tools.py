"""Tests for tools/: residual table, ringing tower generator/validator, analyzer."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'firmware_refs'))

import make_synthetic_ringing  # noqa: E402
import residual_table  # noqa: E402
import ringing_analyzer  # noqa: E402
import ringing_tower  # noqa: E402


class ResidualTests(unittest.TestCase):
    def test_stock_shaper_cancels_its_own_frequency(self):
        self.assertLess(residual_table.response_for('mzv', 54.0, 0.1, 54.0), 1e-6)
        self.assertLess(residual_table.response_for('mzv', 47.5, 0.1, 47.5), 1e-6)

    def test_detuned_head_keeps_vibration(self):
        # numbers quoted in the README
        r46 = residual_table.response_for('mzv', 54.0, 0.1, 46.0)
        r60 = residual_table.response_for('mzv', 54.0, 0.1, 60.0)
        r44 = residual_table.response_for('mzv', 54.0, 0.1, 44.0)
        self.assertAlmostEqual(r46, 0.135, delta=0.005)
        self.assertAlmostEqual(r60, 0.071, delta=0.005)
        self.assertAlmostEqual(r44, 0.174, delta=0.005)

    def test_table_rows_are_consistent(self):
        rows = residual_table.build([44.0, 54.0, 64.0])
        self.assertEqual(len(rows), 3)
        self.assertLess(rows[1]['stock_mzv'], 20.0)   # percent, at 54 Hz on the X shaper
        self.assertLess(rows[1]['tuned_mzv'], 0.01)
        worst = max(rows, key=lambda r: r['stock_mzv'])
        self.assertEqual(worst['true_freq'], 44.0)


class RingingTowerTests(unittest.TestCase):
    def test_generated_file_is_valid(self):
        text = ringing_tower.generate()
        self.assertEqual(ringing_tower.validate(text), [])
        self.assertEqual(text.count('; tower T'), 4)
        for t in range(4):
            self.assertIn('\nT%d\n' % t, text)
            self.assertIn('M104 S0 T%d' % t, text)
        self.assertIn('M140 S0', text)

    def test_validator_catches_out_of_bounds_move(self):
        text = ringing_tower.generate().replace('X30.000 Y40.000', 'X300.000 Y40.000', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('outside 0..270' in p for p in problems), problems)

    def test_validator_catches_missing_toolhead(self):
        text = ringing_tower.generate().replace('\nT3\n', '\nT4\n', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('T4' in p for p in problems), problems)

    def test_validator_catches_missing_heater_off(self):
        text = ringing_tower.generate().replace('M104 S0 T2\n', '', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('heater-off for T2' in p for p in problems), problems)

    def test_validator_catches_cold_extrusion(self):
        text = ringing_tower.generate().replace('M109 S210 T1\n', '', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('before M109' in p for p in problems), problems)

    def test_validator_catches_hot_nozzle(self):
        text = ringing_tower.generate(nozzle_c=210).replace('M109 S210 T0', 'M109 S320 T0', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('above 300' in p for p in problems), problems)

    def test_rejects_absurd_height(self):
        with self.assertRaises(ValueError):
            ringing_tower.generate(height=300)


class AnalyzerTests(unittest.TestCase):
    def _roundtrip(self, freq, speed=120.0, mm_per_px=0.05, noise=6.0):
        rows = make_synthetic_ringing.make(freq, speed=speed, mm_per_px=mm_per_px, noise=noise)
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, len(rows[0]), len(rows), rows)
            w, h, gray = ringing_analyzer.read_image(tmp.name)
        finally:
            os.unlink(tmp.name)
        res = ringing_analyzer.analyze_roi(gray, [40, 60, 440, 180], speed, mm_per_px=mm_per_px)
        return res

    def test_recovers_54_hz(self):
        res = self._roundtrip(54.0)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=1.5, msg=res)
        self.assertGreater(res['confidence'], 0.5)

    def test_recovers_47_5_hz(self):
        res = self._roundtrip(47.5)
        self.assertAlmostEqual(res['freq_hz'], 47.5, delta=1.5, msg=res)

    def test_recovers_61_hz_with_more_noise(self):
        res = self._roundtrip(61.0, noise=10.0)
        self.assertAlmostEqual(res['freq_hz'], 61.0, delta=1.5, msg=res)

    def test_scale_from_roi_mm(self):
        rows = make_synthetic_ringing.make(58.0, mm_per_px=0.05)
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, len(rows[0]), len(rows), rows)
            _w, _h, gray = ringing_analyzer.read_image(tmp.name)
        finally:
            os.unlink(tmp.name)
        res = ringing_analyzer.analyze_roi(gray, [40, 60, 440, 180], 120.0, roi_mm=20.0)
        self.assertAlmostEqual(res['freq_hz'], 58.0, delta=1.5, msg=res)

    def test_recommendation_shape(self):
        rec = ringing_analyzer.recommend(57.84)
        self.assertEqual(rec['type'], 'mzv')
        self.assertEqual(rec['freq'], 57.8)


if __name__ == '__main__':
    unittest.main()
