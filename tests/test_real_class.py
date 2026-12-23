"""Run u1_head_shaper.py against the REAL InputShaper class from u1-klipper.

`firmware_refs/input_shaper.py` is imported as the package module
`u1klipper.input_shaper` with a stub `chelper` FFI, a fake printer/toolhead and
a fake stepper, so the module under test drives the actual firmware class
(its `connect()`, `_update_input_shaping()`, `_save_input_shaper_params()`,
`cmd_SET_INPUT_SHAPER()`) instead of the hand-written fake in
`test_head_shaper.py`.

What this proves:
  * the shaper objects the module mutates are the real ones;
  * the impulse responses that reach the FFI are the ones for the active head;
  * the stock `input_shaper.json` dict and `update_snapmaker_config_file()` are
    never touched by a tool change;
  * a failing FFI call (firmware would raise) makes the module revert to stock.
"""

import copy
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FWD = os.path.join(ROOT, 'firmware_refs')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(FWD))

import shaper_defs as sd_top  # noqa: E402  (for expected impulse responses)

import u1_head_shaper  # noqa: E402

SHAPER_BY_NAME = {s.name: s.init_func for s in sd_top.INPUT_SHAPERS}


class KlipperError(Exception):
    pass


class Cmd:
    """Minimal GCodeCommand stand-in for the module's command handlers."""

    def __init__(self, **params):
        self.p = params
        self.messages = []

    def get(self, name, default=None):
        return str(self.p[name]) if name in self.p else default

    def get_int(self, name, default=None, minval=None, maxval=None):
        return int(self.p[name]) if name in self.p else default

    def get_float(self, name, default=None, minval=None, maxval=None):
        return float(self.p[name]) if name in self.p else default

    def get_command_parameters(self):
        return dict(self.p)

    def respond_info(self, msg):
        self.messages.append(msg)

    def error(self, msg):
        raise KlipperError(msg)


class FakeFfiLib:
    def __init__(self):
        self.calls = []          # (axis, n, A, T) pushed to the steppers
        self.fail_if = None      # optional predicate(axis, A, T) -> bool

    def input_shaper_alloc(self):
        return 1

    def free(self, ptr):
        pass

    def input_shaper_set_sk(self, is_sk, sk):
        return 0

    def input_shaper_set_shaper_params(self, sk, axis, n, A, T):
        name = axis.decode() if isinstance(axis, bytes) else axis
        if self.fail_if is not None and self.fail_if(name, A, T):
            return -1
        self.calls.append((name, n, tuple(round(a, 6) for a in A), tuple(round(t, 6) for t in T)))
        return 0

    def input_shaper_get_step_generation_window(self, is_sk):
        return 0


class FakeFfiMain:
    def gc(self, ptr, free):
        return ptr


class FakeStepper:
    def __init__(self):
        self._trapq = object()
        self._sk = object()
        self.kinematics_set = []

    def get_trapq(self):
        return self._trapq

    def get_stepper_kinematics(self):
        return self._sk

    def set_stepper_kinematics(self, sk):
        self._sk = sk
        self.kinematics_set.append(sk)


class FakeKinematics:
    def __init__(self, steppers):
        self._steppers = steppers

    def get_steppers(self):
        return self._steppers


class FakeToolhead:
    def __init__(self, extruder_index=0):
        self.stepper = FakeStepper()
        self.kinematics = FakeKinematics([self.stepper])
        self.extruder = types.SimpleNamespace(extruder_index=extruder_index)
        self.flushed = 0
        self.scan_time_notes = []

    def flush_step_generation(self):
        self.flushed += 1

    def get_kinematics(self):
        return self.kinematics

    def note_step_generation_scan_time(self, new_delay, old_delay):
        self.scan_time_notes.append((new_delay, old_delay))

    def get_extruder(self):
        return self.extruder


class FakeGcode:
    def __init__(self):
        self.commands = {}

    def register_command(self, name, func, desc=None):
        self.commands[name] = func


class FakePrinter:
    def __init__(self):
        self.objects = {}
        self.handlers = {}
        self.config_error = KlipperError
        self.command_error = KlipperError
        self.saved_files = []     # update_snapmaker_config_file calls

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def send_event(self, event, *args):
        for cb in list(self.handlers.get(event, [])):
            cb(*args)

    def lookup_object(self, name, default=KlipperError):
        if name in self.objects:
            return self.objects[name]
        if default is KlipperError:
            raise KeyError(name)
        return default

    def get_snapmaker_config_dir(self, kind=None):
        return '/tmp/u1-shaper-test'

    def load_snapmaker_config_file(self, path, default, create_if_not_exist=True):
        return copy.deepcopy(default)

    def update_snapmaker_config_file(self, path, config, default):
        self.saved_files.append((path, copy.deepcopy(config)))
        return True


class FakeConfig:
    def __init__(self, printer, values=None):
        self.printer = printer
        self.values = dict(values or {})

    def get_printer(self):
        return self.printer

    def get(self, name, default=None):
        return self.values.get(name, default)

    def getfloat(self, name, default=0.0, minval=None, maxval=None):
        return float(self.values.get(name, default))

    def getboolean(self, name, default=False):
        return bool(self.values.get(name, default))

    def error(self, msg):
        raise KlipperError(msg)


def load_real_input_shaper_module():
    """Import firmware_refs/input_shaper.py as u1klipper.input_shaper (once)."""
    if 'u1klipper.input_shaper' in sys.modules:
        return sys.modules['u1klipper.input_shaper']
    # stub chelper before the firmware module imports it
    fake_chelper = types.ModuleType('chelper')
    ffi_main, ffi_lib = FakeFfiMain(), FakeFfiLib()
    fake_chelper.get_ffi = lambda: (ffi_main, ffi_lib)
    fake_chelper._ffi_lib = ffi_lib
    sys.modules['chelper'] = fake_chelper
    pkg = types.ModuleType('u1klipper')
    pkg.__path__ = [FWD]
    sys.modules['u1klipper'] = pkg
    for name in ('shaper_defs', 'input_shaper'):
        spec = importlib.util.spec_from_file_location(
            'u1klipper.' + name, os.path.join(FWD, name + '.py'))
        mod = importlib.util.module_from_spec(spec)
        sys.modules['u1klipper.' + name] = mod
        spec.loader.exec_module(mod)
    return sys.modules['u1klipper.input_shaper']


class RealClassHarness:
    def __init__(self, heads_path):
        self.ish_mod = load_real_input_shaper_module()
        self.ffi_lib = sys.modules['chelper']._ffi_lib
        self.printer = FakePrinter()
        self.gcode = FakeGcode()
        self.toolhead = FakeToolhead(0)
        self.printer.objects.update({'gcode': self.gcode, 'toolhead': self.toolhead})
        # 1) the firmware class: [input_shaper] section + klippy:connect.
        #    Values mirror the U1 printer.cfg [input_shaper] block (the stock
        #    defaults in DEFAULT_SHAPER_CONFIG are only used when the section
        #    is missing; InputShaperParams reads printer.cfg first).
        self.fw_config = FakeConfig(self.printer, {
            'shaper_type_x': 'mzv', 'shaper_freq_x': 54.0, 'damping_ratio_x': 0.1,
            'shaper_type_y': 'mzv', 'shaper_freq_y': 47.5, 'damping_ratio_y': 0.1,
        })
        self.ish = self.ish_mod.InputShaper(self.fw_config)
        self.printer.objects['input_shaper'] = self.ish
        self.printer.send_event('klippy:connect')
        # 2) our module: [u1_head_shaper] section + klippy:ready
        self.cfg = FakeConfig(self.printer, {'json_path': heads_path})
        self.module = u1_head_shaper.load_config(self.cfg)
        self.printer.send_event('klippy:ready')

    def activate(self, index):
        self.toolhead.extruder = types.SimpleNamespace(extruder_index=index)
        self.printer.send_event('extruder:activate_extruder')

    def live(self):
        return {s.axis: (s.params.shaper_type, s.params.shaper_freq) for s in self.ish.shapers}


def expected_impulse(shaper_type, freq, damping=0.1):
    A, T = SHAPER_BY_NAME[shaper_type](freq, damping)
    return tuple(round(a, 6) for a in A), tuple(round(t, 6) for t in T)


HEADS = {
    '0': {'x': {'type': 'mzv', 'freq': 54.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 47.5, 'damping_ratio': 0.1}},
    '2': {'x': {'type': 'mzv', 'freq': 60.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 52.0, 'damping_ratio': 0.1}},
    '3': {'x': {'type': 'ei', 'freq': 61.0, 'damping_ratio': 0.1},
          'y': {'type': 'mzv', 'freq': 53.0, 'damping_ratio': 0.1}},
}


class RealClassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'shaper_per_head.json')
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump({'format': 1, 'heads': HEADS}, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def test_connect_loads_the_stock_shaper_from_firmware_defaults(self):
        h = RealClassHarness(self.path)
        self.assertEqual(h.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        # connect() pushed the stock shaper to the stepper once (x and y)
        axes = [c[0] for c in h.ffi_lib.calls]
        self.assertEqual(axes[:2], ['x', 'y'])

    def test_tool_change_pushes_that_heads_impulse_to_the_ffi(self):
        h = RealClassHarness(self.path)
        h.ffi_lib.calls.clear()
        h.activate(2)
        self.assertEqual(h.live(), {'x': ('mzv', 60.0), 'y': ('mzv', 52.0)})
        self.assertEqual(h.ffi_lib.calls[-2], ('x', 3) + expected_impulse('mzv', 60.0))
        self.assertEqual(h.ffi_lib.calls[-1], ('y', 3) + expected_impulse('mzv', 52.0))
        self.assertGreater(h.toolhead.flushed, 1)  # flush_step_generation was called

    def test_ei_head_reaches_the_ffi_with_ei_impulse(self):
        h = RealClassHarness(self.path)
        h.ffi_lib.calls.clear()
        h.activate(3)
        self.assertEqual(h.ffi_lib.calls[-2], ('x', 3) + expected_impulse('ei', 61.0))

    def test_non_default_damping_ratio_reaches_the_ffi(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump({'format': 1, 'heads': {'2': {
                'x': {'type': 'mzv', 'freq': 60.0, 'damping_ratio': 0.2},
                'y': {'type': 'mzv', 'freq': 52.0, 'damping_ratio': 0.2}}}}, fh)
        h = RealClassHarness(self.path)
        h.ffi_lib.calls.clear()
        h.activate(2)
        ax, n, A, T = h.ffi_lib.calls[-2]
        A2, T2 = SHAPER_BY_NAME['mzv'](60.0, 0.2)
        for got, want in zip(A, A2):
            self.assertAlmostEqual(got, want, places=5)
        for got, want in zip(T, T2):
            self.assertAlmostEqual(got, want, places=6)
        self.assertEqual(h.ish.shapers[0].params.damping_ratio, 0.2)
        A01 = list(SHAPER_BY_NAME['mzv'](60.0, 0.1)[0])
        # damping 0.2 vs 0.1 differs in the later amplitudes (A[0] is the same)
        self.assertNotAlmostEqual(A[1], A01[1], places=4)

    def test_stock_input_shaper_json_is_never_written(self):
        h = RealClassHarness(self.path)
        for head in (1, 2, 3, 0, 2):
            h.activate(head)
        self.assertEqual(h.printer.saved_files, [],
                         'update_snapmaker_config_file() must never be called by a tool change')
        # the firmware's in-memory global config is still the stock one
        self.assertEqual(h.ish._config['axis_x']['freq'], 54.0)
        self.assertEqual(h.ish._config['axis_y']['freq'], 47.5)

    def test_uncalibrated_head_restores_stock_on_the_ffi(self):
        h = RealClassHarness(self.path)
        h.activate(2)
        h.ffi_lib.calls.clear()
        h.activate(1)  # no entry for T1
        self.assertEqual(h.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        self.assertEqual(h.ffi_lib.calls[-2], ('x', 3) + expected_impulse('mzv', 54.0))

    def test_failing_ffi_reverts_to_stock(self):
        h = RealClassHarness(self.path)
        h.activate(2)
        stock_x_A = SHAPER_BY_NAME['mzv'](54.0, 0.1)[0]
        # firmware set_shaper_kinematics() returns False only for the ei/61 impulse
        h.ffi_lib.fail_if = lambda axis, A, T: axis == 'x' and list(A) != list(stock_x_A)
        h.activate(3)                  # module must catch the firmware error and revert
        h.ffi_lib.fail_if = None
        self.assertEqual(h.live(), {'x': ('mzv', 54.0), 'y': ('mzv', 47.5)})
        self.assertIsNone(h.module.applied)

    def test_set_head_shaper_command_applies_through_real_class(self):
        h = RealClassHarness(self.path)
        h.activate(1)                  # T1 has no entry -> stock
        # build a gcmd that satisfies the real module's getters
        h.gcode.commands['SET_HEAD_SHAPER'](Cmd(HEAD='1', SHAPER_TYPE='mzv', SHAPER_FREQ='58.4'))
        self.assertEqual(h.live(), {'x': ('mzv', 58.4), 'y': ('mzv', 58.4)})
        self.assertEqual(h.printer.saved_files, [])


if __name__ == '__main__':
    unittest.main()
