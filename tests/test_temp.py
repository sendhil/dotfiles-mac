import importlib.util
from pathlib import Path
import struct
import unittest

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
        self.assertIsNone(_module.decode_smc_value(b'ui32', b'\x00\x00\x00\x01'))

    def test_falls_back_to_hid_when_smc_keys_absent(self):
        readings = [
            ('PMU tdie1', 0.0),
            ('PMU tdie2', float('nan')),
            ('PMU tdie3', 55.0),
            ('PMU tdie4', 57.0),
            ('NAND CH0 temp', 35.0),
        ]
        summary = _module.summarize_sensors(readings)
        self.assertAlmostEqual(summary['cpu_avg_c'], 56.0)
        self.assertIsNone(summary['gpu_c'])
        self.assertAlmostEqual(summary['ssd_c'], 35.0)
        self.assertIsNone(summary['battery_c'])

    def test_hides_item_when_no_valid_sensors(self):
        self.assertIsNone(_module.summarize_sensors([('Tp01', -127.0)]))
        self.assertEqual(_module.properties(None), ['drawing=off'])

    def test_color_thresholds(self):
        self.assertEqual(_module.temp_color(65.0), '0xffa6e3a1')
        self.assertEqual(_module.temp_color(80.0), '0xfff9e2af')
        self.assertEqual(_module.temp_color(90.0), '0xfffab387')
        self.assertEqual(_module.temp_color(98.0), '0xfff38ba8')

    def test_popup_items_format_and_hide_missing_secondary_sensors(self):
        summary = {'cpu_avg_c': 84.0, 'cpu_max_c': 95.0, 'gpu_c': 73.0, 'ssd_c': 35.0, 'battery_c': None}
        args = _module.popup_items(summary, 'mocha.temp')
        self.assertIn('label=CPU: 183°F (peak 203°F)', args)
        self.assertIn('label=GPU: 163°F', args)
        self.assertIn('label=SSD: 95°F', args)
        bat_idx = args.index('mocha.temp.bat')
        self.assertEqual(args[bat_idx + 1], 'drawing=off')


if __name__ == '__main__':
    unittest.main()
