# SPDX-License-Identifier: Apache-2.0
"""A Windows COM selection must still match the board's USB device."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

spec = importlib.util.spec_from_file_location('muse_ports', Path(__file__).resolve().parents[1] / 'tools/muse/ports.py')
ports = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ports)


def device(name, usb, serial):
    return SimpleNamespace(device=name, vid=usb[0], pid=usb[1], serial_number=serial)


class WindowsPorts(unittest.TestCase):
    def test_explicit_com_port_selects_one_of_multiple_native_usb_boards(self):
        attached = [device('COM4', ports.USJ, 'waveshare'), device('COM5', ports.USJ, 'other')]
        self.assertEqual(ports.find('s3', 'com4', attached), 'COM4')
        self.assertEqual(ports.find('s3', 'WAVESHARE', attached), 'COM4')
        with self.assertRaises(ports.NotFound):
            ports.find('s3', None, attached)

    def test_port_name_cannot_bypass_usb_type_or_pick_himax_channel(self):
        attached = [device('COM4', ports.USJ, 'waveshare'),
                    device('COM10', ports.CH342, 'watcher'), device('COM11', ports.CH342, 'watcher')]
        self.assertEqual(ports.find('watcher', 'COM11', attached), 'COM11')
        for board, port in [('watcher', 'COM4'), ('s3', 'COM11'), ('watcher', 'COM10')]:
            with self.subTest(board=board, port=port), self.assertRaises(ports.NotFound):
                ports.find(board, port, attached)
