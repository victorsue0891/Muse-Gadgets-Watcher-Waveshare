<!--
Copyright (c) Meta Platforms, Inc. and affiliates.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# Muse Gadgets：SenseCAP Watcher 與 Waveshare 1.75C

本專案以 [facebookincubator/muse-gadget-sdk](https://github.com/facebookincubator/muse-gadget-sdk)
為基礎，保留原始專案歷史、來源與授權，加入繁體中文顯示、OpenAI 自動朗讀及 Windows 雙板型建置支援。

| 裝置 | 建置代號 | 說話按鍵 |
| --- | --- | --- |
| Seeed SenseCAP Watcher | `watcher` | 按住滾輪說話，放開傳送 |
| Waveshare ESP32-S3-Touch-AMOLED-1.75C | `s3` | 按住右上 PWR 說話，10 秒內放開傳送 |

兩種裝置都能同時顯示中文字與語音朗讀，在 **Settings → Sound → TTS** 切換。
TTS 開關、Wi-Fi 與配對設定會保存到下次開機；各裝置分別配對、儲存設定。
Waveshare 使用 **1.75C** 的硬體設定，並保留 Watcher 的 CH342 分段燒錄支援。

Windows 請先啟用 **ESP-IDF 6.0.1**，在專案根目錄執行：

```powershell
.\esp32\tools\muse\board.ps1 build s3 -Bench
.\esp32\tools\muse\board.ps1 flash s3 -Port COM4 -Bench
.\esp32\tools\muse\board.ps1 build watcher -Bench
.\esp32\tools\muse\board.ps1 flash watcher -Port COM11 -Bench
```

COM 埠請依實際裝置調整。每種板型的來源快照、套件、設定與韌體分別保存在
`build/windows/<代號>/`，切換板型不會覆蓋另一台的建置內容。
請使用自己的 Muse SDK token 與 OpenAI API 金鑰；本機金鑰、裝置備份與編譯產物均已排除於 Git。
詳細設定、金鑰配置與測試方式請見 [ESP32 說明](esp32/README.md)。

以下保留原始 Muse Gadgets 專案介紹。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/muse-gadgets-dark.png">
    <img src=".github/images/muse-gadgets-light.png" width="900" alt="Muse gadgets: a Waveshare round AMOLED, an M5Stack StickS3, Muse Home Link, a Raspberry Pi and a Seeed reTerminal e-ink display">
  </picture>
</p>

Muse gadgets are open source devices you build yourself. Program an
off-the-shelf ESP32 board or set up a Raspberry Pi with our device SDKs, then
connect Muse to your displays, buttons, sensors, actuators, and whatever else
you've got lying on your workbench.

We open sourced the SDKs and firmware here. It's built by hackers, for hackers,
just for fun. Side effects of tinkering may include bricked boards, voided
warranties, brownouts, or bankruptcies. Proceed at your own risk!

| | |
|---|---|
| [**ESP32 Device SDK**](esp32) | Connect your ESP32 board to Muse through our open source SDK. Throw in a screen to show images, add audio in and out, or wire up other sensors. |
| [**Linux Device SDK**](linux) | Turn that spare Raspberry Pi or Linux box into a Muse gadget. Hack in your own commands to let Muse handle sysadmin chores or your Home Assistant setup. |

Before you flash or pair a gadget, get an
[SDK token](https://gadgets.muse.ai/settings/sdk-tokens) and review the
[Gadget SDK Terms](https://gadgets.muse.ai/sdk-terms). Every gadget needs a
token to pair.

ESP32 and Linux gadgets pair with the Muse app on iOS and Android, via
Settings > Devices. Turn on Developer mode there first, then look for devices
prefixed with "MuseGadget".
Each directory has a `README.md` to get started and an `AGENTS.md` for coding
agents like [Muse Code](https://developer.meta.com/ai/lp/muse-code/).

## Community

Meet other hackers who are building and customizing Muse gadgets in our
community [Discord](https://discord.gg/3bhjCkZdd6). Get inspired, support each
other, and share what you make.

## License

Muse Gadgets is licensed under the Apache License, Version 2.0, found in
[`LICENSE`](LICENSE), except for these third-party files, which keep their
upstream licenses:

| Path | Upstream | License |
|---|---|---|
| [`esp32/components/minimp3/include/minimp3.h`](esp32/components/minimp3) | [lieff/minimp3](https://github.com/lieff/minimp3) | CC0-1.0, see [`LICENSE`](esp32/components/minimp3/LICENSE) |
| [`esp32/main/pixel_font.c`](esp32/main/pixel_font.c) | Adafruit GFX `glcdfont.c` | BSD-2-Clause, in the file header |

Dependencies fetched at build time are under their own licenses: ESP-IDF
components (into `esp32/managed_components/`), and the simulator's LVGL and
SDL (listed in [`esp32/simulator/THIRD_PARTY.md`](esp32/simulator/THIRD_PARTY.md)).

The Apache License does not cover the [Jollybot avatar](esp32/avatar).
