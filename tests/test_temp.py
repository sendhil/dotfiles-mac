import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

_plugin = Path(__file__).resolve().parents[1] / 'sketchybar/.config/sketchybar/plugins/temp.py'
_spec = importlib.util.spec_from_file_location('temp_plugin', _plugin)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)


class TempWidgetTests(unittest.TestCase):
    def test_summarizes_apple_silicon_smc_sensors(self):
        readings = [
            ('Tp01', 84.0),
            ('Tp05', 86.0),
            ('Te04', 76.0),
            ('Tpx0', 98.0),
            ('Tg04', 72.0),
            ('TH0a', 31.0),
            ('TB0T', 31.0),
        ]
        summary = _module.summarize_sensors(readings)
        self.assertAlmostEqual(summary['cpu_avg_c'], 82.0)
        self.assertAlmostEqual(summary['cpu_max_c'], 86.0)
        self.assertAlmostEqual(summary['gpu_c'], 72.0)
        self.assertAlmostEqual(summary['ssd_c'], 31.0)
        self.assertAlmostEqual(summary['battery_c'], 31.0)

        props = _module.properties(summary)
        self.assertIn('drawing=on', props)
        self.assertIn('label=180°F', props)
        self.assertIn('icon.color=0xfff9e2af', props)

    def test_decodes_flt_and_sp78_smc_values(self):
        flt_raw = struct.pack('<f', 62.5)
        self.assertAlmostEqual(_module.decode_smc_value(b'flt ', flt_raw), 62.5)
        sp78_raw = struct.pack('>h', int(55.5 * 256))
        self.assertAlmostEqual(_module.decode_smc_value(b'sp78', sp78_raw), 55.5)
        neg_sp78 = struct.pack('>h', int(-10.25 * 256))
        self.assertAlmostEqual(_module.decode_smc_value(b'sp78', neg_sp78), -10.25)
        self.assertIsNone(_module.decode_smc_value(b'flt ', b'\x00\x00'))
        self.assertIsNone(_module.decode_smc_value(b'sp78', b'\x00'))
        self.assertIsNone(_module.decode_smc_value(b'ui32', b'\x00\x00\x00\x01'))

    def test_summarize_sensors_branches_and_non_cpu_rejection(self):
        # Intel TC* keys
        intel = _module.summarize_sensors([('TC0P', 60.0), ('TC0D', 64.0), ('TG0P', 50.0)])
        self.assertAlmostEqual(intel['cpu_avg_c'], 62.0)
        self.assertAlmostEqual(intel['gpu_c'], 50.0)

        # HID PMU tdie* / PMU tdev* fallback
        hid = _module.summarize_sensors([
            ('PMU tdie1', 0.0),
            ('PMU tdie2', float('nan')),
            ('PMU tdie3', 55.0),
            ('PMU tdie4', 57.0),
            ('NAND CH0 temp', 35.0),
        ])
        self.assertAlmostEqual(hid['cpu_avg_c'], 56.0)
        self.assertAlmostEqual(hid['ssd_c'], 35.0)

        tdev = _module.summarize_sensors([('PMU tdev1', 41.0), ('PMU tdev2', 43.0)])
        self.assertAlmostEqual(tdev['cpu_avg_c'], 42.0)

        # Non-CPU secondary sensors alone must not be mislabeled as CPU
        self.assertIsNone(_module.summarize_sensors([('TB0T', 31.0), ('TH0a', 32.0), ('Tg04', 55.0)]))
        self.assertIsNone(_module.summarize_sensors([('Tp01', -127.0)]))
        self.assertEqual(_module.properties(None), ['drawing=off'])

    def test_read_summary_falls_back_to_hid_when_smc_fails_or_lacks_cpu(self):
        with patch.object(_module, 'read_smc_temperatures', return_value=[('TB0T', 31.0)]), \
             patch.object(_module, 'read_hid_temperatures', return_value=[('PMU tdie1', 55.0)]):
            summary = _module.read_summary()
            self.assertAlmostEqual(summary['cpu_avg_c'], 55.0)

        with patch.object(_module, 'read_smc_temperatures', side_effect=AttributeError('missing')), \
             patch.object(_module, 'read_hid_temperatures', side_effect=OSError('unavailable')):
            self.assertIsNone(_module.read_summary())

    def test_smc_key_cache_roundtrip_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            cache_file = cache_dir / 'smc-temp-keys.json'
            with patch.object(_module, 'CACHE_DIR', cache_dir), \
                 patch.object(_module, 'SMC_CACHE', cache_file):
                # Empty cache is neither written nor accepted
                _module._save_smc_key_cache(3514, {})
                self.assertFalse(cache_file.exists())

                _module._save_smc_key_cache(3514, {b'Tp01': (4, b'flt '), b'Te04': (2, b'sp78')})
                loaded = _module._load_smc_key_cache(3514)
                self.assertEqual(loaded, {b'Tp01': (4, b'flt '), b'Te04': (2, b'sp78')})

                # Total-keys mismatch or corrupt JSON invalidates cache
                self.assertIsNone(_module._load_smc_key_cache(9999))
                cache_file.write_text('{bad json')
                self.assertIsNone(_module._load_smc_key_cache(3514))

                # Empty keys dict in file is rejected
                cache_file.write_text(json.dumps({
                    'version': _module.SMC_CACHE_VERSION,
                    'total_keys': 3514,
                    'prefixes': _module._prefix_tag(),
                    'keys': {},
                }))
                self.assertIsNone(_module._load_smc_key_cache(3514))

    def test_smc_read_key_uses_key_info_cache_without_keyinfo_call(self):
        calls = []
        raw_flt = struct.pack('<f', 71.25)

        def fake_call(io, conn, inp, out=None, size=None):
            calls.append(inp[42])
            buf = bytearray(80)
            buf[48:52] = raw_flt
            return bytes(buf)

        with patch.object(_module, '_smc_call', side_effect=fake_call):
            dt, raw = _module._smc_read_key(None, None, b'Tp01', key_info_cache={b'Tp01': (4, b'flt ')})
        self.assertEqual(calls, [_module.SMC_CMD_READ_BYTES])
        self.assertEqual(dt, b'flt ')
        self.assertEqual(raw, raw_flt)

    def test_color_thresholds(self):
        self.assertEqual(_module.temp_color(74.9), '0xffa6e3a1')
        self.assertEqual(_module.temp_color(75.0), '0xfff9e2af')
        self.assertEqual(_module.temp_color(87.9), '0xfff9e2af')
        self.assertEqual(_module.temp_color(88.0), '0xfffab387')
        self.assertEqual(_module.temp_color(95.9), '0xfffab387')
        self.assertEqual(_module.temp_color(96.0), '0xfff38ba8')

    def test_popup_items_format_and_hide_missing_secondary_sensors(self):
        summary = {'cpu_avg_c': 84.0, 'cpu_max_c': 95.0, 'gpu_c': 73.0, 'ssd_c': 35.0, 'battery_c': None}
        args = _module.popup_items(summary, 'mocha.temp')
        self.assertIn('label=CPU: 183°F (peak 203°F)', args)
        self.assertIn('label=GPU: 163°F', args)
        self.assertIn('label=SSD: 95°F', args)
        bat_idx = args.index('mocha.temp.bat')
        self.assertEqual(args[bat_idx + 1], 'drawing=off')

    def test_main_handles_mouse_exit_and_empty_summary(self):
        with patch.dict('os.environ', {'NAME': 'mocha.temp', 'SENDER': 'mouse.exited.global'}), \
             patch.object(_module.subprocess, 'run') as mock_run:
            _module.main()
            mock_run.assert_called_once_with(
                [_module.SBAR, '--set', 'mocha.temp', 'popup.drawing=off'],
                check=False,
                timeout=5,
            )

        with patch.dict('os.environ', {'NAME': 'mocha.temp', 'SENDER': 'routine'}), \
             patch.object(_module, 'read_summary', return_value=None), \
             patch.object(_module.subprocess, 'run') as mock_run:
            _module.main()
            mock_run.assert_called_once_with(
                [_module.SBAR, '--set', 'mocha.temp', 'drawing=off'],
                check=False,
                timeout=5,
            )


if __name__ == '__main__':
    unittest.main()
