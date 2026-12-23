"""Tests for tools/: residual table, ringing tower generator/validator, analyzer."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'firmware_refs'))

import gcode_stats  # noqa: E402
import make_synthetic_ringing  # noqa: E402
import mass_sensitivity  # noqa: E402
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

    def test_cli_rejects_an_empty_frequency_list(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = residual_table.main(['--freqs', ''])
        self.assertEqual(rc, 2)
        self.assertIn('--freqs', buf.getvalue())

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
        text = ringing_tower.generate().replace('M104 S0 T2\n', '')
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

    def test_rejects_non_positive_speed_accel_and_height(self):
        for kw in ({'speed': 0}, {'speed': -10}, {'accel': 0}, {'height': 0}, {'height': 0.1}):
            with self.assertRaises(ValueError, msg=kw):
                ringing_tower.generate(**kw)

    def test_validator_catches_zero_feedrate(self):
        text = ringing_tower.generate().replace('F7200', 'F0', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('feedrate' in p for p in problems), problems)

    def test_validator_catches_zero_accel(self):
        text = ringing_tower.generate().replace('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000',
                                                'SET_VELOCITY_LIMIT ACCEL=0 ACCEL_TO_DECEL=0')
        problems = ringing_tower.validate(text)
        self.assertTrue(any('ACCEL=0' in p for p in problems), problems)

    def test_validator_catches_a_file_with_nothing_to_print(self):
        lines = [l for l in ringing_tower.generate().splitlines() if ' E' not in l]
        problems = ringing_tower.validate('\n'.join(lines) + '\n')
        self.assertTrue(any('no extrusion' in p for p in problems), problems)

    def test_emits_the_acceleration_it_claims(self):
        text = ringing_tower.generate(accel=8000)
        self.assertIn('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000', text)

    def test_validator_requires_the_acceleration_command(self):
        text = ringing_tower.generate().replace('SET_VELOCITY_LIMIT ACCEL=8000 ACCEL_TO_DECEL=8000\n', '')
        self.assertTrue(any('SET_VELOCITY_LIMIT' in p for p in ringing_tower.validate(text)))

    def test_lifts_z_before_travelling_to_the_next_tower(self):
        text = ringing_tower.generate()
        lines = text.splitlines()
        idx = next(i for i, l in enumerate(lines) if l.startswith('; tower T1'))
        block = lines[idx:idx + 8]
        self.assertTrue(any(l.startswith('G0 Z50.000') for l in block), block)
        # the XY travel to T1 comes after the lift, not before it
        zi = next(i for i, l in enumerate(block) if l.startswith('G0 Z50.000'))
        xi = next(i for i, l in enumerate(block) if l.startswith('G0 X80.000'))
        self.assertLess(zi, xi)

    def test_validator_catches_a_low_travel_across_a_printed_tower(self):
        # remove the safe-Z lift before tower T1: travel at Z0.2 crosses nothing
        # of T0 (T0 is at Y40..52, T1 at X80), so build a real collision: send
        # the head from T1's footprint straight back across T0 at Z0.2.
        text = ringing_tower.generate()
        collision = ('\nG0 Z0.200 F600\nG0 X36.000 Y46.000 F6000\n')
        text = text.replace('; tower T3', collision + '; tower T3', 1)
        problems = ringing_tower.validate(text)
        self.assertTrue(any('crosses tower T0' in p for p in problems), problems)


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

    def test_noise_only_photo_is_flagged_unreliable(self):
        import random
        rng = random.Random(3)
        rows = [[max(0, min(255, int(150 + rng.gauss(0, 4)))) for _ in range(480)] for _ in range(240)]
        res = ringing_analyzer.analyze_roi(rows, [40, 60, 440, 180], 120.0, mm_per_px=0.05)
        self.assertFalse(res['reliable'], res)

    def test_good_photo_is_reliable(self):
        res = self._roundtrip(54.0)
        self.assertTrue(res['reliable'], res)

    def test_rejects_non_positive_scale(self):
        rows = make_synthetic_ringing.make(54.0)
        with self.assertRaises(ValueError):
            ringing_analyzer.analyze_roi(rows, [40, 60, 440, 180], 120.0, mm_per_px=-0.05)

    def test_survives_a_5px_blur(self):
        rows = make_synthetic_ringing.make(54.0, seed=5)
        blurred = []
        for row in rows:
            n = len(row)
            blurred.append([sum(row[max(0, i - 2):min(n, i + 3)]) // (min(n, i + 3) - max(0, i - 2))
                            for i in range(n)])
        res = ringing_analyzer.analyze_roi(blurred, [40, 60, 440, 180], 120.0, mm_per_px=0.05)
        self.assertAlmostEqual(res['freq_hz'], 54.0, delta=1.0, msg=res)
        self.assertTrue(res['reliable'])

    def test_cli_reports_a_bad_roi_without_a_traceback(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = ringing_analyzer.main([os.path.join(ROOT, 'docs', 'synth_54hz.png'),
                                        '--mm-per-px', '0.05', '--roi', '0,0,8,8'])
        self.assertEqual(rc, 2)
        self.assertIn('error:', buf.getvalue())

    def test_recommendation_flags_the_stock_frequency(self):
        rec = ringing_analyzer.recommend(54.1)
        self.assertIn('within 2% of the stock shaper', rec['note'])
        self.assertNotIn('within 2%', ringing_analyzer.recommend(58.0)['note'])

    def test_cli_unreliable_photo_gets_no_recommendation(self):
        import contextlib
        import io
        import json as _json
        import random
        rng = random.Random(3)
        rows = [[max(0, min(255, int(150 + rng.gauss(0, 4)))) for _ in range(480)] for _ in range(240)]
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        try:
            make_synthetic_ringing.write_png_gray(tmp.name, 480, 240, rows)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ringing_analyzer.main([tmp.name, '--speed', '120', '--mm-per-px', '0.05',
                                            '--roi', '40,60,440,180', '--json'])
            self.assertEqual(rc, 2)
            self.assertIsNone(_json.loads(buf.getvalue())['recommend'])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ringing_analyzer.main([tmp.name, '--speed', '120', '--mm-per-px', '0.05',
                                            '--roi', '40,60,440,180'])
            self.assertEqual(rc, 2)
            self.assertIn('no recommendation', buf.getvalue())
            self.assertNotIn('-> mzv', buf.getvalue())
        finally:
            os.unlink(tmp.name)

    def test_recommendation_shape(self):
        rec = ringing_analyzer.recommend(57.84)
        self.assertEqual(rec['type'], 'mzv')
        self.assertEqual(rec['freq'], 57.8)


class GcodeStatsTests(unittest.TestCase):
    def test_tower_stats(self):
        stats = gcode_stats.simulate(ringing_tower.generate())
        self.assertEqual(stats['extrusions_outside_footprint'], 0)
        self.assertEqual(len(stats['heads']), 4)
        for h in stats['heads']:
            self.assertEqual(h['layers'], 200)
            self.assertAlmostEqual(h['z_max'], 40.0, delta=1e-6)
            self.assertAlmostEqual(h['grams'], 1.071, delta=0.005)
        self.assertAlmostEqual(stats['total_grams'], 4.285, delta=0.02)
        self.assertGreater(stats['motion_time_s'], 300)

    def test_absolute_extrusion_mode_is_handled(self):
        text = ('M82\nT0\nG1 X10 Y10 F1200\n'
                'G1 X30 Y10 E5 F1200\nG1 X50 Y10 E10 F1200\n')
        stats = gcode_stats.simulate(text)
        self.assertEqual(stats['extruding_moves'], 2)
        self.assertAlmostEqual(stats['heads'][0]['filament_mm'], 10.0, delta=1e-6)

    def test_flags_extrusion_outside_footprint(self):
        bad = ringing_tower.generate().replace('G1 X42.000 Y40.000 E0.44901 F7200',
                                               'G1 X60.000 Y40.000 E0.44901 F7200', 1)
        self.assertEqual(gcode_stats.simulate(bad)['extrusions_outside_footprint'], 1)


class MassSensitivityTests(unittest.TestCase):
    def test_frequency_after_removing_mass(self):
        self.assertAlmostEqual(mass_sensitivity.freq_after_removing(54.0, 0.25), 62.354, delta=0.01)
        self.assertAlmostEqual(mass_sensitivity.freq_after_removing(54.0, 0.0), 54.0, delta=1e-9)

    def test_share_out_of_range(self):
        with self.assertRaises(ValueError):
            mass_sensitivity.freq_after_removing(54.0, 1.0)

    def test_table_is_monotonic_and_bounded(self):
        rows = mass_sensitivity.build()
        self.assertEqual(len(rows), 7)
        shifts = [r['shift_pct_x'] for r in rows]
        self.assertEqual(shifts, sorted(shifts))
        self.assertTrue(all(0.0 <= r['stock_residual_pct_worse'] < 25.0 for r in rows))
        self.assertGreater(rows[3]['stock_residual_pct_worse'], rows[0]['stock_residual_pct_worse'])


if __name__ == '__main__':
    unittest.main()
