import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import configs
import profiles
import native
from firmware import update


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.snap = ((4,) * 81, (5,) * 81)
        self.target = configs.unpack(configs.pack(self.snap))
        self.target["expected"] = self.snap

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"test.json"
            configs.write_config(p, "layout", configs.pack(self.snap))
            data = configs.unpack(configs.read_config(p,"layout"))
            self.assertEqual(configs.changes(self.snap,data), [])
            data["layers"][1][36] = 6
            self.assertEqual(len(configs.changes(self.snap,data)),1)
            with self.assertRaises(ValueError):
                configs.read_config(p,"shortcuts")

    def test_legacy_layout(self):
        layout = configs.pack(self.snap)
        self.assertEqual(set(layout), {"base", "fn"})
        legacy = dict(layout, knobs=[[170, 169], [170, 169]])
        self.assertEqual(configs.unpack(legacy), configs.unpack(layout))
        self.assertEqual(set(configs.unpack(legacy)), {"layers"})

    def test_reject(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"test.json"
            for item in ['{"a":1,"a":2}', 'NaN','1e9999','[0]'*30000,'['*2000+']'*2000,r'"\ud800"']:
                p.write_text(item)
                with self.assertRaises(ValueError):
                    profiles.read_json(p,65536)
            with self.assertRaises(ValueError):
                configs.write_config(profiles.PROFILE.parent/"test.json","layout",{})

    def test_shortcuts(self):
        combo = Mock()
        combo.findData.return_value = 0
        keys = Mock(rows=[(None,combo)]*8)
        row = ["Ctrl+A", "X"]
        empty = ["", "X"]
        self.assertEqual(len(configs.shortcuts([row]+[empty]*7,keys)),8)
        for bad in [row,["A","X"],["Ctrl+Z, Ctrl+B","X"],["Meta+F","X"]]:
            with self.assertRaises(ValueError):
                configs.shortcuts([row,bad]+[empty]*6,keys)

    def test_no_partial_write(self):
        with patch.object(native,"mapping",side_effect=lambda d,i:self.snap[1-i]), patch.object(native,"command") as send, patch.object(native,"write_key") as write:
            for index, value in [(80,True),(80,65536),(76,6)]:
                self.target["layers"][1][index] = value
                with self.assertRaises(ValueError):
                    native.execute(None,"restore_keys",self.target,False)
                self.target["layers"][1][index] = 4
            self.target["expected"] = None
            with self.assertRaises(native.LinkError):
                native.execute(None,"restore_keys",self.target,False)
            send.assert_not_called()
            write.assert_not_called()

    def test_short_usb(self):
        device = Mock()
        device.write.return_value = 5
        with self.assertRaises(OSError):
            update.query(device)
        device.read.assert_not_called()
