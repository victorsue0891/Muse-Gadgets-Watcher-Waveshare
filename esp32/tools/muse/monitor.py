#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Reset a board and print its serial log: tools/muse/monitor.py <port> [secs]"""
import sys
import time

import serial

s = serial.Serial(port=None, baudrate=115200, timeout=0.02)
s.dtr = False
s.rts = False
s.port = sys.argv[1]
s.open()
# Windows usbser.sys needs DTR re-applied after RTS to send the control-line
# request. This also works with UART bridges such as the Watcher's CH342.
s.rts = True
s.dtr = False
time.sleep(0.2)
s.rts = False
s.dtr = False
end = time.time() + (float(sys.argv[2]) if len(sys.argv) > 2 else 8)
out = b''
while time.time() < end:
    out += s.read(max(1, min(s.in_waiting, 4096)))
s.close()
sys.stdout.write(out.decode('utf-8', 'replace'))
