# U1 Head Shaper - per-toolhead input shaper switching for the Snapmaker U1
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Klipper extra for the Snapmaker U1 (Snapmaker/u1-klipper).
#
# Why this exists
# ---------------
# The stock U1 firmware keeps ONE input shaper for all four toolheads:
#   klippy/extras/input_shaper.py:12   SHAPER_CONFIG_FILE = "input_shaper.json"
#   klippy/extras/input_shaper.py:13   DEFAULT_SHAPER_CONFIG = {axis_x: mzv 54 Hz,
#                                                             axis_y: mzv 47.5 Hz}
# The file has no notion of a toolhead.  Each toolhead is a separate assembly
# (nozzle, heater, thermistor, fan, screws, tolerances), so its resonance is
# its own.  This module stores one shaper per toolhead in its own JSON file and
# switches the active shaper when the firmware announces a tool change:
#   klippy/kinematics/extruder.py:1317 and :1817
#       self.printer.send_event("extruder:activate_extruder")
#
# Why not just call SET_INPUT_SHAPER from the T0..T3 macros
# ---------------------------------------------------------
# cmd_SET_INPUT_SHAPER() ends with self._save_input_shaper_params()
# (klippy/extras/input_shaper.py:223), which rewrites the global
# input_shaper.json on every call.  A macro that switched per toolhead would
# therefore overwrite the printer's stock calibration on every tool change.
# This module updates the shaper objects and calls _update_input_shaping()
# directly, and never calls _save_input_shaper_params().
#
# Config (printer.cfg):
#   [u1_head_shaper]
#   json_path: /home/lava/printer_data/config/shaper_per_head.json
#   fallback: global        # global (stock shaper for heads without an entry) | none
#   dry_run: False          # True: log what would be applied, change nothing
#
# G-code commands:
#   GET_HEAD_SHAPER                       report active head, live and stored values
#   SET_HEAD_SHAPER HEAD=1 SHAPER_TYPE=mzv SHAPER_FREQ=58.4 [DAMPING_RATIO=0.1]
#   SET_HEAD_SHAPER HEAD=1 SHAPER_FREQ_X=58.4 SHAPER_FREQ_Y=51.0
#   RELOAD_HEAD_SHAPER                    re-read the JSON file

import json
import logging
import os
import tempfile

AXES = ('x', 'y')
SHAPER_TYPES = ('zv', 'mzv', 'zvd', 'ei', '2hump_ei', '3hump_ei')
FREQ_MAX = 400.0
HEAD_MAX_INDEX = 3  # the U1 has four toolheads, T0..T3
# U1 extended firmware path (docs/data_persistence.md in the paxx12 repo);
# override with `json_path` in [u1_head_shaper] when the tree is elsewhere.
DEFAULT_JSON_PATH = '/home/lava/printer_data/config/shaper_per_head.json'


def _as_float(value, axis, what):
    """float() that refuses bools and non-numbers with a readable message."""
    if isinstance(value, bool):
        raise ValueError('axis %s: %s %r is a bool, not a number' % (axis, what, value))
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError('axis %s: %s %r is not a number' % (axis, what, value))


def validate_axis_entry(axis, entry):
    """Validate one axis entry and return a clean dict."""
    if not isinstance(entry, dict):
        raise ValueError('axis %s: entry must be an object' % axis)
    shaper_type = str(entry.get('type', '')).lower()
    if shaper_type not in SHAPER_TYPES:
        raise ValueError('axis %s: unknown shaper type %r' % (axis, entry.get('type')))
    freq = _as_float(entry.get('freq', 0.0), axis, 'freq')
    # freq 0 is not a shaper: InputShaperParams.get_shaper() returns the "none"
    # shaper for it (input_shaper.py:53-54), which silently disables shaping on
    # that axis.  A stored entry must carry a real frequency.
    if not (0.0 < freq <= FREQ_MAX):
        raise ValueError('axis %s: freq %r must be > 0 and <= %g (0 would disable '
                         'shaping on that axis)' % (axis, freq, FREQ_MAX))
    damping = _as_float(entry.get('damping_ratio', 0.1), axis, 'damping_ratio')
    if not (0.0 <= damping < 1.0):
        raise ValueError('axis %s: damping_ratio %r outside 0..1' % (axis, damping))
    return {'type': shaper_type, 'freq': freq, 'damping_ratio': damping}


KNOWN_TOP = ('format', 'note', 'heads', 'stock')


def load_document(path):
    """Read shaper_per_head.json -> (heads, stock, extra, raw_heads).

    heads      validated {head_index: {'x': .., 'y': ..}}
    stock      validated optional stock block, or None
    extra      unknown top-level keys (example, notes, ...) - kept so a save
               does not throw away somebody's metadata
    raw_heads  the heads mapping as it was on disk, invalid entries included, so
               a save does not silently delete a head it could not parse

    One bad head is logged and skipped; it never takes the whole table down.
    """
    # utf-8-sig: a file re-saved by Notepad/other Windows editors carries a BOM,
    # which plain utf-8 json.load rejects (the whole table would be dropped).
    with open(path, 'r', encoding='utf-8-sig') as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError('top level must be an object')
    src = raw.get('heads', raw)
    if not isinstance(src, dict):
        raise ValueError('"heads" must be an object')
    heads = {}
    for key, value in src.items():
        if key == 'stock':
            continue
        try:
            idx = int(key)
            if idx < 0:
                raise ValueError('negative head index')
            if idx > HEAD_MAX_INDEX:
                raise ValueError('head index %d is outside 0..%d' % (idx, HEAD_MAX_INDEX))
        except (TypeError, ValueError):
            logging.warning('u1_head_shaper: ignoring head key %r', key)
            continue
        try:
            if not isinstance(value, dict):
                raise ValueError('head entry must be an object')
            heads[idx] = {axis: validate_axis_entry(axis, value[axis]) for axis in AXES}
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            logging.warning('u1_head_shaper: ignoring head %s: %s', key, exc)
    stock = None
    if isinstance(raw.get('stock'), dict):
        try:
            stock = {axis: validate_axis_entry(axis, raw['stock'][axis]) for axis in AXES}
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            logging.warning('u1_head_shaper: ignoring stock block: %s', exc)
    if 'heads' in raw:
        extra = {k: v for k, v in raw.items() if k not in KNOWN_TOP}
    else:
        extra = {}
    raw_heads = {str(k): v for k, v in src.items() if k != 'stock'}
    return heads, stock, extra, raw_heads


def load_file(path):
    """Read shaper_per_head.json -> ({head_index: {'x': .., 'y': ..}}, stock or None).

    `stock` is an optional {"x": {...}, "y": {...}} block: the shaper the module
    falls back to for heads without an entry.  Without it the module uses the
    live shaper it sees at klippy:ready (the printer's stock calibration).
    Pin it when SHAPER_CALIBRATE has overwritten input_shaper.json, because the
    firmware's SHAPER_CALIBRATE calls SET_INPUT_SHAPER and that persists the
    measured head into the global file (input_shaper.py:223).

    Malformed heads are logged and skipped, never fatal.
    """
    heads, stock, _extra, _raw = load_document(path)
    return heads, stock


def load_heads(path):
    """Backwards-compatible helper: just the heads dict."""
    return load_file(path)[0]


def _copy_entry(entry):
    """Deep copy of one {'x': .., 'y': ..} shaper entry."""
    return {axis: dict(entry[axis]) for axis in AXES if axis in entry}


def _params_match(live, entry):
    """True when a live snapshot ({'x': {'type','freq','damping_ratio'}, ...})
    matches an entry on every axis the entry has."""
    for axis in AXES:
        want = entry.get(axis)
        if not want:
            continue
        have = live.get(axis, {})
        if (have.get('type'), round(float(have.get('freq', 0.0)), 2),
                round(float(have.get('damping_ratio', 0.0)), 4)) != (
                want['type'], round(float(want['freq']), 2),
                round(float(want.get('damping_ratio', 0.1)), 4)):
            return False
    return True


class HeadShaper:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        # paxx12 extended firmware: printer_data is /home/lava/printer_data
        default_path = DEFAULT_JSON_PATH
        self.json_path = os.path.expanduser(config.get('json_path', default_path))
        self.fallback = str(config.get('fallback', 'global')).lower()
        if self.fallback not in ('global', 'none'):
            raise config.error('fallback must be "global" or "none"')
        self.dry_run = config.getboolean('dry_run', False)
        self.heads = {}
        self.stock_override = None  # optional "stock" block from the JSON
        self.extra = {}             # unknown top-level keys, written back on save
        self.raw_heads = {}         # heads as read from disk (invalid ones kept)
        self.load_failed = False    # True while the JSON cannot be read
        self.boot_global_params = None  # snapshot of the stock shaper at ready
        self.global_params = None   # active fallback stock shaper, per axis
        self.active = None          # active head index (int) or None
        self.applied = None         # head index whose shaper is applied, None = stock
        self.applied_entry = None   # the values we applied, to tell our shaper from a macro's
        self._load_heads()
        self.printer.register_event_handler('klippy:ready', self._on_ready)
        self.printer.register_event_handler('extruder:activate_extruder', self._on_activate)
        self.gcode.register_command('GET_HEAD_SHAPER', self.cmd_GET_HEAD_SHAPER,
                                    desc=self.cmd_GET_HEAD_SHAPER_help)
        self.gcode.register_command('SET_HEAD_SHAPER', self.cmd_SET_HEAD_SHAPER,
                                    desc=self.cmd_SET_HEAD_SHAPER_help)
        self.gcode.register_command('RELOAD_HEAD_SHAPER', self.cmd_RELOAD_HEAD_SHAPER,
                                    desc=self.cmd_RELOAD_HEAD_SHAPER_help)

    # ---- state -----------------------------------------------------------
    def _input_shaper(self):
        return self.printer.lookup_object('input_shaper', None)

    def _load_heads(self):
        try:
            heads, stock, extra, raw_heads = load_document(self.json_path)
        except FileNotFoundError:
            self.heads, self.stock_override = {}, None
            self.extra, self.raw_heads = {}, {}
            self.load_failed = False
            logging.info('u1_head_shaper: %s not found, no per-head shaper yet', self.json_path)
            return
        except Exception as exc:
            # Keep whatever is already in memory.  Wiping self.heads here would let
            # the next SET_HEAD_SHAPER rewrite the file from an empty table and
            # silently delete every other head's calibration.
            self.load_failed = True
            logging.warning('u1_head_shaper: cannot read %s: %s - keeping %d head(s) from before; '
                            'SET_HEAD_SHAPER is refused until the file is fixed',
                            self.json_path, exc, len(self.heads))
            return
        self.heads, self.stock_override = heads, stock
        self.extra, self.raw_heads = extra, raw_heads
        self.load_failed = False

    def _snapshot_global(self):
        ish = self._input_shaper()
        if ish is None:
            return None
        snap = {}
        for shaper in ish.shapers:
            params = shaper.params
            snap[shaper.axis.lower()] = {
                'type': params.shaper_type,
                'freq': float(params.shaper_freq),
                'damping_ratio': float(params.damping_ratio),
            }
        return snap

    def _current_head(self):
        toolhead = self.printer.lookup_object('toolhead', None)
        if toolhead is None:
            return None
        extruder = toolhead.get_extruder()
        if extruder is None:
            return None
        idx = getattr(extruder, 'extruder_index', None)
        if idx is None:
            idx = getattr(extruder, 'extruder_num', None)
        if idx is None:
            name = getattr(extruder, 'name', None)
            if name == 'extruder':
                return 0
            tail = name[len('extruder'):] if isinstance(name, str) and name.startswith('extruder') else ''
            if not tail.isdigit():
                # Never guess: applying T0's shaper to an unknown head would be
                # reported as "applied" while it is the wrong one.
                logging.warning('u1_head_shaper: cannot tell which toolhead extruder %r is '
                                '(no extruder_index / extruder_num)', name)
                return None
            idx = tail
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            logging.warning('u1_head_shaper: extruder index %r is not an integer', idx)
            return None
        if idx < 0 or idx > HEAD_MAX_INDEX:
            logging.warning('u1_head_shaper: extruder index %d is outside 0..%d', idx, HEAD_MAX_INDEX)
            return None
        return idx

    def _live_params(self):
        ish = self._input_shaper()
        if ish is None:
            return None
        out = {}
        for shaper in ish.shapers:
            params = shaper.params
            out[shaper.axis.lower()] = {
                'type': params.shaper_type,
                'freq': round(float(params.shaper_freq), 3),
                'damping_ratio': round(float(params.damping_ratio), 4),
            }
        return out

    # ---- applying --------------------------------------------------------
    def _apply_target(self, target, reason, revert_on_error=True):
        """Push target ({'x': entry, 'y': entry}) into the live input_shaper.

        Updates the shaper objects and calls _update_input_shaping() only.
        _save_input_shaper_params() is intentionally never called.

        Everything that can raise (params.get_shaper() on a bad value, the FFI
        update) is inside the try, and the previous shaper state is restored on
        failure so a half-written pair is never left behind.
        """
        ish = self._input_shaper()
        if ish is None:
            logging.warning('u1_head_shaper: no [input_shaper] object, cannot apply (%s)', reason)
            return False
        if self.dry_run:
            logging.info('u1_head_shaper: dry_run, would apply %s (%s)', target, reason)
            return True
        snapshot = []
        for shaper in ish.shapers:
            p = shaper.params
            snapshot.append((shaper, p.shaper_type, p.shaper_freq, p.damping_ratio,
                             getattr(shaper, 'n', None), getattr(shaper, 'A', None),
                             getattr(shaper, 'T', None), getattr(shaper, 'saved', None)))
        try:
            for shaper in ish.shapers:
                entry = target.get(shaper.axis.lower())
                if entry is None:
                    continue
                params = shaper.params
                params.shaper_type = entry['type']
                params.shaper_freq = float(entry['freq'])
                params.damping_ratio = float(entry.get('damping_ratio', 0.1))
                shaper.n, shaper.A, shaper.T = params.get_shaper()
                # The firmware's failure path calls disable_shaping(), which stores
                # the previous impulse in shaper.saved; a later enable_shaping()
                # would restore that rejected impulse.  We just recomputed n/A/T.
                if hasattr(shaper, 'saved'):
                    shaper.saved = None
            ish._update_input_shaping()
        except Exception:
            logging.exception('u1_head_shaper: shaper update failed (%s)', reason)
            self._restore_snapshot(snapshot)
            if revert_on_error and self.global_params is not None:
                self._restore_global(reason + ': revert')
            return False
        logging.info('u1_head_shaper: applied %s (%s)', target, reason)
        return True

    @staticmethod
    def _restore_snapshot(snapshot):
        for shaper, stype, sfreq, sdamp, n, A, T, saved in snapshot:
            try:
                p = shaper.params
                p.shaper_type, p.shaper_freq, p.damping_ratio = stype, sfreq, sdamp
                shaper.n, shaper.A, shaper.T = n, A, T
                if hasattr(shaper, 'saved'):
                    shaper.saved = saved
            except Exception:
                logging.exception('u1_head_shaper: could not restore shaper %s',
                                  getattr(shaper, 'axis', '?'))

    def _restore_global(self, reason):
        if self.global_params is None:
            return False
        ok = self._apply_target(self.global_params, reason, revert_on_error=False)
        if ok:
            self.applied = None
            self.applied_entry = None
        return ok

    def _refresh_global(self):
        """Re-resolve the fallback (stock) shaper.

        With a pinned "stock" block that block is the fallback.  Without one the
        fallback is whatever the printer's input_shaper holds while no per-head
        shaper is applied - so a SHAPER_CALIBRATE or a macro SET_INPUT_SHAPER is
        picked up on RELOAD_HEAD_SHAPER instead of being silently undone the
        next time an uncalibrated head is selected.
        """
        if self.stock_override is not None:
            self.global_params = self.stock_override
            return
        live = self._snapshot_global()
        if live is None:
            return
        if self.applied is not None:
            # Compare with the values WE applied, not with the (just reloaded) table:
            # if the user edited that head's entry while it was live, the live
            # shaper is still our per-head shaper, not a new stock calibration.
            if self.applied_entry is None or not _params_match(live, self.applied_entry):
                # somebody else changed the live shaper (SHAPER_CALIBRATE, macro)
                self.applied = None
                self.applied_entry = None
        if self.applied is None:
            self.boot_global_params = live
            self.global_params = live

    # ---- events ----------------------------------------------------------
    def _on_ready(self):
        # InputShaper.connect() runs on klippy:connect, before klippy:ready.
        self.boot_global_params = self._snapshot_global()
        self.global_params = self.stock_override or self.boot_global_params
        self.active = self._current_head()
        if self.global_params is None:
            logging.warning('u1_head_shaper: [input_shaper] not found, module idle')
            return
        logging.info('u1_head_shaper: stock shaper %s (%s), %d head(s) stored in %s',
                     self.global_params,
                     'from json stock block' if self.stock_override else 'stock calibration at ready',
                     len(self.heads), self.json_path)
        # The firmware activates a toolhead before klippy:ready; honour it now.
        self._on_activate()

    def _on_activate(self, *args):
        head = self._current_head()
        self.active = head
        entry = self.heads.get(head) if head is not None else None
        if entry is not None:
            if self.applied == head and self._live_matches(entry):
                return  # same head again, shaper already in place: no extra update
            if self._apply_target(entry, 'activate T%s' % head):
                self.applied = None if self.dry_run else head
                self.applied_entry = None if self.dry_run else _copy_entry(entry)
            else:
                self.applied = None
                self.applied_entry = None
            return
        if self.fallback == 'global' and self.global_params is not None:
            if self.applied is not None or self._live_differs_from_global():
                self._restore_global('activate T%s: no entry, stock shaper' % head)
            return
        logging.info('u1_head_shaper: head %s has no entry (fallback=%s)', head, self.fallback)

    def _live_matches(self, entry):
        live = self._live_params()
        if live is None:
            return False
        return _params_match(live, entry)

    def _live_differs_from_global(self):
        live = self._live_params()
        if live is None or self.global_params is None:
            return False
        for axis in AXES:
            a, b = live.get(axis, {}), self.global_params.get(axis, {})
            if (a.get('type'), round(float(a.get('freq', 0.0)), 3),
                    round(float(a.get('damping_ratio', 0.1)), 4)) != (
                    b.get('type'), round(float(b.get('freq', 0.0)), 3),
                    round(float(b.get('damping_ratio', 0.1)), 4)):
                return True
        return False

    # ---- persistence -----------------------------------------------------
    def _save_heads(self):
        heads_out = {}
        # keep heads we could not parse (and any head we never loaded) so a save
        # does not throw away the user's file content
        for key, value in self.raw_heads.items():
            try:
                if int(key) in self.heads:
                    continue
            except (TypeError, ValueError):
                pass
            heads_out[key] = value
        for k, v in sorted(self.heads.items()):
            heads_out[str(k)] = {'x': v['x'], 'y': v['y']}
        data = dict(self.extra)
        data.setdefault('format', 1)
        data.setdefault('note', 'One input shaper per Snapmaker U1 toolhead. Written by u1_head_shaper.py')
        data['heads'] = heads_out
        if self.stock_override:
            data['stock'] = self.stock_override
        else:
            data.pop('stock', None)
        directory = os.path.dirname(os.path.abspath(self.json_path)) or '.'
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix='.shaper_per_head.', suffix='.json')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
                fh.write('\n')
            # mkstemp creates 0600; keep the file readable by the web UI / editors
            try:
                mode = os.stat(self.json_path).st_mode & 0o777
            except OSError:
                mode = 0o644
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
            os.replace(tmp, self.json_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ---- commands --------------------------------------------------------
    cmd_GET_HEAD_SHAPER_help = 'Report active head, live shaper and stored per-head shaper'
    def cmd_GET_HEAD_SHAPER(self, gcmd):
        lines = ['active head: %s' % ('T%s' % self.active if self.active is not None else 'unknown'),
                 'applied: %s' % ('T%s' % self.applied if self.applied is not None else 'stock (global)'),
                 'live: %s' % (self._live_params(),),
                 'stock: %s' % (self.global_params,),
                 'stored: %s' % (sorted(self.heads),)]
        if self.load_failed:
            lines.append('file: UNREADABLE (%s) - SET_HEAD_SHAPER refused until it is fixed' % self.json_path)
        for idx in sorted(self.heads):
            lines.append('  T%d: %s' % (idx, self.heads[idx]))
        gcmd.respond_info('\n'.join(lines))

    cmd_SET_HEAD_SHAPER_help = ('Store and apply a per-head shaper: '
                                'SET_HEAD_SHAPER HEAD=0 SHAPER_FREQ=58.4 [SHAPER_TYPE=mzv] '
                                '[DAMPING_RATIO=0.1] [SHAPER_FREQ_X=.. SHAPER_FREQ_Y=..]')
    def cmd_SET_HEAD_SHAPER(self, gcmd):
        head = gcmd.get_int('HEAD', None, minval=0, maxval=HEAD_MAX_INDEX)
        if head is None:
            raise gcmd.error('SET_HEAD_SHAPER needs HEAD=0..%d' % HEAD_MAX_INDEX)
        if self.load_failed:
            raise gcmd.error('SET_HEAD_SHAPER: %s could not be read - refusing to overwrite it. '
                             'Fix the JSON (or delete it) and run RELOAD_HEAD_SHAPER.' % self.json_path)
        base_type = gcmd.get('SHAPER_TYPE', None)
        base_freq = gcmd.get_float('SHAPER_FREQ', None, minval=0., maxval=FREQ_MAX)
        base_damp = gcmd.get_float('DAMPING_RATIO', None, minval=0., maxval=0.99)
        # A new head needs a frequency for BOTH axes: a missing axis would default
        # to 0 Hz, and freq 0 is the firmware's "no shaper" (input_shaper.py:53).
        if head not in self.heads and base_freq is None:
            params = gcmd.get_command_parameters()
            missing = [axis.upper() for axis in AXES
                       if ('SHAPER_FREQ_' + axis.upper()) not in params]
            if missing:
                raise gcmd.error('SET_HEAD_SHAPER: T%d has no entry yet - give SHAPER_FREQ '
                                 '(both axes) or both SHAPER_FREQ_X and SHAPER_FREQ_Y '
                                 '(missing %s)'
                                 % (head, ', '.join('SHAPER_FREQ_' + m for m in missing)))
        entry = {'x': dict(self.heads.get(head, {}).get('x', {})),
                 'y': dict(self.heads.get(head, {}).get('y', {}))}
        for axis in AXES:
            cur = entry[axis]
            shaper_type = gcmd.get('SHAPER_TYPE_' + axis.upper(), base_type) or cur.get('type') or 'mzv'
            default_freq = base_freq if base_freq is not None else cur.get('freq', 0.0)
            freq = gcmd.get_float('SHAPER_FREQ_' + axis.upper(), default_freq,
                                  minval=0., maxval=FREQ_MAX)
            damping = gcmd.get_float('DAMPING_RATIO_' + axis.upper(),
                                     base_damp if base_damp is not None else cur.get('damping_ratio', 0.1),
                                     minval=0., maxval=0.99)
            try:
                entry[axis] = validate_axis_entry(
                    axis, {'type': shaper_type, 'freq': freq, 'damping_ratio': damping})
            except ValueError as exc:
                raise gcmd.error(str(exc))
        if self.dry_run:
            gcmd.respond_info('u1_head_shaper: dry_run, would store T%d: %s' % (head, entry))
            return
        previous = self.heads.get(head)
        self.heads[head] = entry
        try:
            self._save_heads()
        except OSError as exc:
            # do not leave memory and disk disagreeing when the file cannot be written
            if previous is None:
                self.heads.pop(head, None)
            else:
                self.heads[head] = previous
            raise gcmd.error('SET_HEAD_SHAPER: cannot write %s: %s' % (self.json_path, exc))
        gcmd.respond_info('u1_head_shaper: stored T%d: %s' % (head, entry))
        if self.active == head:
            if self._apply_target(entry, 'SET_HEAD_SHAPER T%d' % head):
                self.applied = None if self.dry_run else head
                self.applied_entry = None if self.dry_run else _copy_entry(entry)
                gcmd.respond_info('u1_head_shaper: applied to live T%d' % head)
            else:
                self.applied = None
                self.applied_entry = None
                raise gcmd.error('SET_HEAD_SHAPER: T%d was stored, but applying it to the live '
                                 'shaper failed; the live shaper was reverted to the stock '
                                 'shaper (see the log)' % head)

    cmd_RELOAD_HEAD_SHAPER_help = 'Re-read the per-head shaper JSON file'
    def cmd_RELOAD_HEAD_SHAPER(self, gcmd):
        self._load_heads()
        if self.load_failed:
            raise gcmd.error('RELOAD_HEAD_SHAPER: %s could not be read - the previous table '
                             '(%d head(s)) is kept' % (self.json_path, len(self.heads)))
        self._refresh_global()
        gcmd.respond_info('u1_head_shaper: loaded %d head(s): %s' % (len(self.heads), sorted(self.heads)))
        if self.active is not None:
            self._on_activate()


def load_config(config):
    return HeadShaper(config)
