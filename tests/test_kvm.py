import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/dual_input"))
import kvm
import usb_probe as usb


class Routing(unittest.TestCase):
    def setUp(self):
        self.router = kvm.Router()
        self.event = self.router.event

    def test_single_requires_confirmation_and_releases_first(self):
        self.assertEqual(self.event("single").target, "off")
        self.assertEqual(self.event("source", confirmed_source=29).target, "A")
        self.assertEqual(self.event("source", confirmed_source=29).actions, ())
        self.assertEqual(self.event("source", confirmed_source=23).actions,
                         ("release-all:A", "select:B", "osd:B"))
        self.assertEqual(self.event("source", confirmed_source=34).target, "local")
        self.assertEqual(self.event("source", confirmed_source=24).target, "off")

    def test_custom_mapping_and_single_ignores_gestures(self):
        route = kvm.Router({24: "B"})
        self.assertEqual(route.event("source", confirmed_source=24).target, "B")
        self.assertEqual(route.event("ctrl-alt-1").target, "B")
        self.assertEqual(route.event("source", confirmed_source=29).target, "off")
        with self.assertRaises(ValueError):
            kvm.Router({29: "both"})

    def test_dual_ignores_auto_source_and_repeated_mode(self):
        self.assertEqual(self.event("dual").target, "A")
        self.assertEqual(self.event("ctrl-alt-2").target, "B")
        self.assertEqual(self.event("source", confirmed_source=29).target, "B")
        self.assertEqual(self.event("dual").target, "B")
        self.assertEqual(self.event("single").target, "off")
        self.assertEqual(self.event("source", confirmed_source=23).target, "B")

    def test_hold_and_manual_override(self):
        self.event("dual")
        self.assertEqual(self.event("side-down").target, "B")
        self.assertEqual(self.event("side-down").actions, ())
        self.assertEqual(self.event("side-up").target, "A")
        self.event("side-down")
        self.event("ctrl-alt-2")
        self.assertEqual(self.event("side-up").target, "B")
        self.event("side-down")
        self.assertEqual(self.event("side-up").target, "B")
        self.assertEqual(self.event("ctrl-alt-0").target, "local")
        self.assertEqual(self.event("ctrl-alt-1").target, "A")

    def test_double_scroll_requires_release_and_deadline(self):
        self.event("dual")
        self.event("scroll-down", now_ms=0)
        self.assertEqual(self.event("scroll-down", now_ms=10).target, "A")
        self.event("scroll-up")
        self.assertEqual(self.event("scroll-down", now_ms=351).target, "A")
        self.event("scroll-up")
        self.assertEqual(self.event("scroll-down", now_ms=701).target, "B")
        self.event("scroll-up")
        self.event("scroll-down", now_ms=800)
        self.event("scroll-up")
        self.assertEqual(self.event("scroll-down", now_ms=890).target, "A")

    def test_no_gesture_carries_across_modes(self):
        self.event("dual")
        self.event("scroll-down", now_ms=0)
        self.event("scroll-up")
        self.event("single")
        self.event("dual")
        self.assertEqual(self.event("scroll-down", now_ms=100).target, "A")

    def test_loss_blocks_stale_events(self):
        self.event("dual")
        self.event("side-down")
        self.assertEqual(self.event("lost").actions[0], "release-all:B")
        for name in ("side-up", "ctrl-alt-1", "source"):
            self.assertEqual(self.event(name, confirmed_source=29).target, "off")
        self.assertEqual(self.event("single").target, "off")
        self.assertEqual(self.event("dual").target, "A")


INTERNAL = """I: Bus=0019 Vendor=0001 Product=0002 Version=0001
H: Handlers=kbd event0"""
USB = INTERNAL + """
I: Bus=0003 Vendor=1234 Product=ABcd Version=0100
H: Handlers=sysrq kbd event4
I: Bus=0003 Vendor=1234 Product=abcd Version=0100
H: Handlers=mouse2 event5"""


class Inventory(unittest.TestCase):
    def test_only_usb_nodes_and_no_raw_fields(self):
        adb = Mock()
        adb.shell.side_effect = ["29", USB, "09\n03\n03\nff", "29"]
        result = usb.snapshot(adb)
        self.assertEqual(result["source_hint"], 29)
        self.assertEqual(result["interfaces"], {"hid": 2, "hub": 1, "total": 4})
        self.assertEqual(result["usb_inputs"], [
            {"vid_pid": "1234:abcd", "kbd": False, "mouse": True},
            {"vid_pid": "1234:abcd", "kbd": True, "mouse": False}])
        self.assertNotIn("event4", json.dumps(result))
        self.assertEqual([call.args[0] for call in adb.shell.call_args_list],
                         [usb.SOURCE, usb.INPUTS, usb.CLASSES, usb.SOURCE])

    def test_changed_source_discarded(self):
        adb = Mock()
        adb.shell.side_effect = ["29", INTERNAL, "09", "23"]
        result = usb.snapshot(adb)
        self.assertIsNone(result["source_hint"])
        self.assertIn("source", result["errors"])
        self.assertEqual(result["usb_inputs"], [])
        self.assertEqual(result["interfaces"]["hid"], 0)

    def test_denied_or_malformed_is_unknown(self):
        adb = Mock()
        adb.shell.side_effect = ["null", RuntimeError("permission denied"),
                                 subprocess.TimeoutExpired("PRIVATE", 1), "null"]
        result = usb.snapshot(adb)
        self.assertIsNone(result["usb_inputs"])
        self.assertIsNone(result["interfaces"])
        self.assertIsNone(result["source_hint"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        with self.assertRaises(ValueError):
            usb.usb_inputs("I: Bus=0003")
        with self.assertRaises(ValueError):
            usb.interfaces("03\nerror")


if __name__ == "__main__":
    unittest.main()
