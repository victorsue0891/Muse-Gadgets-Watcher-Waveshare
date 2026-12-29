# Watcher 與 Waveshare 1.75C 移植紀錄

驗證日期：Waveshare 為 2026-12-28，Watcher 為 2026-12-29。工作分支：`feature/avatar-tc-live-call`。

以官方 SDK `1e804162e9c2118d4eb6356e1ab81fd637773605` 為整合基礎，保留本專案的
OpenAI TTS、TTS 開關、中文備援字庫、Windows 建置及兩款板型支援。
研究的 `jinyaolin/muse-gadget-sdk` 當時位於 `e09d853cb949c707c443a98f8463cd83226885dc`，
其功能來自同一官方 SDK。

| 功能 | 使用方式 | 實測結果 |
| --- | --- | --- |
| My Muse 頭像同步 | Settings → Avatar → My Muse；Refresh now 手動更新 | 466×466 個人頭像、透明邊緣與黑底正常；重啟後讀取快取，並向 Muse 檢查更新 |
| 繁體中文字 | 自動套用 Noto Sans TC，罕用字使用原 Unifont 備援 | 實際中文回覆截圖正常；涵蓋常用 Big5、注音及原字庫漢字的測試通過 |
| 原生 Muse 通話 | Settings → Live call；Waveshare 也可在清醒後短按通話鍵 | 呼叫與掛斷流程已實機執行，但伺服器回傳 HTTP 404，尚未能進行音訊通話 |
| 原有 OpenAI 朗讀 | 長按錄音、放開送出；Settings → Sound → TTS | ON：Muse 中文回覆與音訊同時呈現；OFF：保留文字且沒有 TTS 請求 |

清醒且在線時，頭像約每 15 分鐘檢查更新；離線使用快取。原生通話與 TTS 開關互相獨立。
Waveshare 休眠後第一次按鍵只喚醒裝置，之後再短按通話鍵才開始通話。
Watcher 的短按滾輪是休眠／喚醒；要啟動原生通話請使用 Settings → Live call。
Watcher 保留長按滾輪錄音、放開送出並朗讀回覆的原操作。

## 實機與建置

- Waveshare ESP32-S3-Touch-AMOLED-1.75C（COM4）：已燒錄、重啟，並測試原配對、Wi-Fi、中文字、頭像與 TTS。
- Seeed SenseCAP Watcher W1-A（COM11）：已燒錄，並保留原配對、Wi-Fi 與 TTS 設定。COM10 是 Himax 相機晶片，本次未燒錄。
- ESP-IDF：6.0.3；兩款均保留 4 MB 應用程式分割區。
- Waveshare 韌體：4,067,328 bytes；Watcher 韌體：4,132,864 bytes。
- 194 項相關主機測試通過，0 跳過；包含 TTS 協定與設定、字型分派、頭像快取／遮罩、通話生命週期與 Watcher 藍牙啟動策略。
- 新增與既有的遷移測試改用共用 sanitizer 設定；另通過 2 項 sanitizer 規則測試。
- Windows 建置 helper 已驗證語法，並確認「來源修改時間早於上一輪 object」仍會重編譯，內容未改則不重複複製。
- 此 Windows 環境尚未執行上游完整 Linux 驗證流程；這份紀錄不代表整個 SDK 的全部平台或 CI 都通過。

## 升級與記憶體

舊韌體使用 `homelink-XXXXXX`，但沒有將裝置 ID 存入 NVS。新版 SDK 會拒絕這類缺少 ID 的配對。
本專案對兩款 Wi-Fi 設定加入一次性補存原 ID 的流程：僅處理已完成、無重設或配對交易進行中的舊配對，
不修改 token 或驗證金鑰。儲存失敗時先離線重試，不因遷移失敗清除配對。

原有 NVS 在升級前已備份，實機已確認配對、Wi-Fi、TTS 金鑰與開關、喇叭和音量均保留。
備份與所有金鑰維持在被 Git 排除的本機位置。

完整 CJK 字庫與新功能同時載入時，將唯讀資料複製到 8 MB PSRAM 會造成不足。
兩款改為讓唯讀資料留在 Flash，仍保留指令從 PSRAM 執行；需要寫入 Flash 的設定及頭像工作使用內部堆疊。
此配置已完成 NVS 設定切換、頭像寫入快取、語音播放及重啟測試。

Watcher 的 Wi-Fi 配對完成後，藍牙改為在明確啟用 Phone Setup 時才啟動，
避免閒置的藍牙控制器與 host 占用網路、音訊需要的內部記憶體；未配對啟動與 BLE audio 設定仍保留原流程。
一般配置把 1 KiB 以上的配置導向 PSRAM，並保留兩個軟體繪圖執行緒，每個堆疊調為 4 KiB。
此調整保留 CPU 休眠省電與頭像同步原有的 48 KiB 內部記憶體安全門檻。

Watcher 新增的 `files` 分割區位於 `0xA30000`、大小 4 MiB。
這台裝置該區域有非空白舊資料，安全掛載流程因此拒絕自動格式化。
本次先讀回完整區域並驗證，確認與升級前所有分割區均不重疊後，僅清除這個新增區域，
再由韌體建立 LittleFS。已實測下載 466×466、含透明度的個人頭像並寫入快取。
原有「非空白且無法掛載時不自動格式化」的保護仍保留；其他裝置升級時也應先備份再處理。

Watcher 最終配置已測試中文語音訊息：TTS ON 完成 60,000 個 16 kHz PCM 樣本
（3.75 秒），同時顯示正常繁體中文；TTS OFF 保留中文字且沒有雲端語音請求。
OFF 首輪在傳送序列埠截圖期間曾中斷 Muse 連線；重試完成且回到 Online，未發生韌體重啟。
最後重開機後，頭像從快取載入（`cache_loads=1`），配對與 Wi-Fi 保留、Muse Online、TTS ON。
經設定頁、中文回覆與通話啟動測試後，兩個繪圖堆疊仍各剩 2,328／2,112 bytes；
當時內部記憶體空閒 53,067 bytes、最大連續區塊 38,912 bytes；重開機無 panic 或重啟迴圈。
此為有限次實機驗證，尚未完成長時間穩定性測試。

## 原生通話的外部限制

兩款裝置均已實際測試正式 SDK 的 `POST /voice/realtime`：HTTP 404；掛斷確認成功，未播放音訊。
另外依官方草稿 [PR #882](https://github.com/facebookincubator/muse-gadget-sdk/pull/882) 檢查新版
`POST /api/gadget/voice/calls`，同樣收到 HTTP 404，掛斷亦確認完成。
草稿試驗未保留在正式韌體，正式版沿用 SDK 已發布的通話協定。

相似情況已記錄於上游 [Issue #310](https://github.com/facebookincubator/muse-gadget-sdk/issues/310)。
HTTP 404 本身無法區分伺服器尚未提供入口、帳號功能條件或其他伺服器端限制；
這次不能宣稱原生通話已可使用，也沒有藉此清除或重新配對裝置。
目前可正常使用長按語音訊息與 OpenAI TTS，待 Muse 端通話條件確認後再驗證原生通話。
