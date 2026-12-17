# Gate.io TTM Squeeze 自動掃描與 Telegram 推播機器人 - 開發藍圖計畫書

> **文件目標**：本藍圖提供完整、可直接落地的技術規格與施工步驟。將本文件放入 **`gateio-ttm-squeeze-scanner`** 專案的 GitHub Codespaces 後，開發者或 AI 輔助工具可嚴格按照本藍圖建立專案、完成開發、進行本地驗證，並透過 GitHub Actions 實現每 4 小時全自動掃描與 Telegram 推播。

---

## 1. 系統架構與核心目標

### 1.1 專案定位與互補性
* **策略核心**：John Carter 的 **TTM Squeeze（肯特納通道＋布林通道擠壓策略）**。
* **互補價值**：專抓盤整蓄力到極致後「剛結束壓縮、正式點火（Fire）」的第一根爆發標的，完美彌補維加斯通道（`gateio-vegas-scanner`）在橫盤震盪時容易被雙巴的缺點。
* **全自動排程**：利用免費的 **GitHub Actions** 每 4 小時（K 線收盤後）自動觸發執行。
* **即時推播**：共用既有 Telegram Bot（`TELEGRAM_BOT_TOKEN` 與 `TELEGRAM_CHAT_ID`），每次推播篩選出的 **「起漲點火（Top 10）」** 與 **「起跌點火（Top 10）」** 代幣。

### 1.2 技術棧（Tech Stack）
* **語言**：Python 3.11+
* **非同步網路請求**：`aiohttp` + `asyncio`（搭配 `Semaphore` 控制併發與速率限制）
* **資料處理與指標計算**：`pandas` + `numpy`（純 Python/NumPy 實作，不依賴 TA-Lib，確保 GitHub Actions 秒裝秒跑）
* **排程與部署**：GitHub Actions (`.github/workflows/ttm_scanner.yml`)
* **通知管道**：Telegram Bot API (`POST https://api.telegram.org/bot<TOKEN>/sendMessage`)

---

## 2. 專案目錄結構

請在專案根目錄建立以下結構：

```text
gateio-ttm-squeeze-scanner/
├── .github/
│   └── workflows/
│       └── ttm_scanner.yml        # GitHub Actions 每 4 小時排程設定
├── src/
│   ├── __init__.py
│   ├── config.py                  # 環境變數與 TTM Squeeze 參數設定
│   ├── gateio_client.py           # Gate.io API v4 非同步客戶端 (含限速與重試)
│   ├── indicators.py              # BB / KC / Squeeze / Momentum 與評分邏輯
│   └── notifier.py                # Telegram 訊息格式化與發送模組
├── main.py                        # 主程式入口 (串接抓取、分析、排序、推播)
├── requirements.txt               # Python 依賴套件清單
├── .env.example                   # 本地測試環境變數範本
└── .gitignore                     # 排除 .env, __pycache__ 等
```

---

## 3. Gate.io API v4 串接規格

### 3.1 Base URL 與公開端點（免 API Key）
本專案僅讀取公開行情，**不需要**申請 Gate.io API Key。
* **Base URL**：`https://api.gateio.ws/api/v4`

#### 步驟 A：取得所有交易對與 24h 成交額（流動性初篩）
* **端點**：`GET /spot/tickers`
* **關鍵欄位**：
  * `currency_pair`：例如 `"BTC_USDT"`
  * `last`：最新成交價
  * `quote_volume`：24h 成交額（USDT）
* **過濾規則**：
  1. 僅保留以 `_USDT` 結尾的現貨交易對。
  2. 排除穩定幣對（`USDC_USDT`, `FDUSD_USDT`, `DAI_USDT`, `TUSD_USDT`, `USDE_USDT` 等）及槓桿代幣（含 `3L`, `3S`, `5L`, `5S`）。
  3. 流動性門檻：`float(quote_volume) >= MIN_QUOTE_VOLUME_USDT`（預設 `100000`，排除無深度的死幣與易插針小幣）。

#### 步驟 B：批量抓取 K 線資料
* **端點**：`GET /spot/candlesticks`
* **查詢參數**：
  * `currency_pair`：例如 `BTC_USDT`
  * `interval`：預設 `4h`（配合每 4 小時排程；也可透過環境變數切換為 `1h`）
  * `limit`：`120`（TTM Squeeze 僅需 20 週期指標，抓 120 根已足夠 ATR 與線性回歸收斂，掃描速度極快）
* **回傳格式**：`[timestamp, quote_volume, close, high, low, open, base_volume, is_closed]`
* **防未來函數（CRITICAL）**：
  * 務必剔除尚未收盤的最後一根 K 線（`is_closed == "false"`），統一使用**最新一根已收盤的 K 線（`t`）**進行 Squeeze Fire 判斷。

### 3.2 速率限制與並發控制
* 使用 `asyncio.Semaphore(20)` 控制同時並發數（因單次 `limit=120` 負載小，速度比維加斯掃描器更快）。
* 遇到 HTTP `429 Too Many Requests` 或 `5xx` 時實作指數退避重試（Exponential Backoff），最多重試 3 次。

---

## 4. TTM Squeeze 量化策略與評分邏輯

### 4.1 指標參數與數學定義
全部基於已收盤 K 線的 `high`, `low`, `close` 計算（預設週期 $N = 20$）：

1. **布林通道（Bollinger Bands, $20, 2.0$）**
   * 中軌：$\text{BB\_Mid} = \text{SMA}(\text{close}, 20)$
   * 標準差：$\sigma = \text{STD}(\text{close}, 20, \text{ddof}=0)$
   * 上軌：$\text{BB\_Upper} = \text{BB\_Mid} + 2.0 \cdot \sigma$
   * 下軌：$\text{BB\_Lower} = \text{BB\_Mid} - 2.0 \cdot \sigma$

2. **肯特納通道（Keltner Channels, $20, 1.5 \times \text{ATR}$）**
   * 真實波幅：$\text{TR} = \max(\text{high} - \text{low}, |\text{high} - \text{close}_{t-1}|, |\text{low} - \text{close}_{t-1}|)$
   * 平均真實波幅：$\text{ATR}_{20} = \text{TR.ewm}(\text{span}=20, \text{adjust}=\text{False}).\text{mean}()$（或 `SMA(TR, 20)`）
   * 中軌：$\text{KC\_Mid} = \text{EMA}(\text{close}, 20)$
   * 上軌：$\text{KC\_Upper} = \text{KC\_Mid} + 1.5 \cdot \text{ATR}_{20}$
   * 下軌：$\text{KC\_Lower} = \text{KC\_Mid} - 1.5 \cdot \text{ATR}_{20}$

3. **擠壓狀態定義（Squeeze On / Off）**
   * **蓄力中（Squeeze On）**：$\text{BB\_Lower} > \text{KC\_Lower}$ **且** $\text{BB\_Upper} < \text{KC\_Upper}$（布林通道完全縮進肯特納通道內）
   * **已釋放（Squeeze Off）**：不滿足上述條件（布林通道開始向外撐開）

4. **動能柱狀圖（Momentum Histogram - John Carter 線性回歸法）**
   * 基準價格偏移量：
     $$\Delta = \text{close} - \frac{\frac{\text{Highest}(\text{high}, 20) + \text{Lowest}(\text{low}, 20)}{2} + \text{SMA}(\text{close}, 20)}{2}$$
   * 動能值：$\text{Mom} = \text{LinReg}(\Delta, 20)$（取長度 20 的滾動線性回歸在終點處的預測值）

---

### 4.2 訊號定義（「起漲點火」與「起跌點火」）
定義 `t` 為最新已收盤 K 線索引，`t-1` 為前一根已收盤 K 線索引。

#### 🟢 起漲點火（Bullish Squeeze Fire）
1. **剛結束壓縮（Fire）**：
   * `Squeeze_On[t] == False`（當根已釋放、布林通道向外張開）
   * `Squeeze_On[t-1] == True`（前一根仍在壓縮蓄力中）
2. **足夠蓄力時間**：
   * 從 `t-1` 往回數，連續處於 `Squeeze_On == True` 的 K 線根數 `squeeze_bars >= MIN_SQUEEZE_BARS`（預設建議 `3` 根）。
3. **多頭動能確認**：
   * `Mom[t] > 0` 且 `Mom[t] > Mom[t-1]`（動能柱在零軸上方且正在放大／加速轉強）。

#### 🔴 起跌點火（Bearish Squeeze Fire）
1. **剛結束壓縮（Fire）**：
   * `Squeeze_On[t] == False`
   * `Squeeze_On[t-1] == True`
2. **足夠蓄力時間**：
   * 從 `t-1` 往回數，連續處於 `Squeeze_On == True` 的 K 線根數 `squeeze_bars >= MIN_SQUEEZE_BARS`（預設建議 `3` 根）。
3. **空頭動能確認**：
   * `Mom[t] < 0` 且 `Mom[t] < Mom[t-1]`（動能柱在零軸下方且負值擴大／加速轉弱）。

---

### 4.3 Top 10 排序評分公式（Score）
當符合條件的幣種超過 10 檔時，依據綜合爆發力分數由高至低取前 10 名：

$$\text{Score} = w_1 \cdot \text{Squeeze\_Bars} + w_2 \cdot \text{Volume\_Ratio} + w_3 \cdot \text{Mom\_Accel}$$

* `Squeeze_Bars`：連續壓縮蓄力的 K 線根數（壓越久，爆發力越強，例如上限截斷於 `20` 根）。
* `Volume_Ratio`：點火當根成交量 / 近 20 根平均成交量（放量突破優先）。
* `Mom_Accel`：動能變化幅度 `abs(Mom[t] - Mom[t-1]) / close[t]`（標準化避免高低價幣種偏差）。

---

## 5. Telegram 通知格式設計

### 5.1 Secrets 共用說明
不需重新建立 Telegram Bot！直接將上一套維加斯掃描器的 `TELEGRAM_BOT_TOKEN` 與 `TELEGRAM_CHAT_ID` 填入本新 Repo（`gateio-ttm-squeeze-scanner`）的：
**Settings → Secrets and variables → Actions → Repository secrets → New repository secret**。

### 5.2 推播訊息範本
```text
🔥 【Gate.io TTM Squeeze 點火報告】
🕒 掃描時間：2026-12-17 12:00 (UTC+8)
⏱ 週期：4H 收盤確認 | 掃描：618 檔 USDT 對

🟢 起漲點火 Top 10 (蓄力結束向上突破)
1. SOL_USDT | 現價: 215.4 | 蓄力: 8根 | 量比: 2.3x | 動能: 轉強▲
2. SUI_USDT | 現價: 4.12 | 蓄力: 5根 | 量比: 1.9x | 動能: 轉強▲
...

🔴 起跌點火 Top 10 (蓄力結束向下突破)
1. XYZ_USDT | 現價: 0.452 | 蓄力: 7根 | 量比: 2.5x | 動能: 轉弱▼
...

⚠️ 免責聲明：本訊息為量化指標自動篩選結果，不構成任何投資建議。
```

---

## 6. GitHub Actions 自動化排程設定

檔案路徑：`.github/workflows/ttm_scanner.yml`

```yaml
name: Gate.io TTM Squeeze Scanner

on:
  schedule:
    # 每 4 小時整點後第 3 分鐘執行 (確保 4H K 線已完全收盤，並與維加斯掃描器錯開 1 分鐘)
    - cron: '3 */4 * * *'
  workflow_dispatch: # 支援手動點擊立即測試

jobs:
  scan-and-notify:
    runs-on: ubuntu-latest
    timeout-minutes: 10

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
          cache: 'pip'

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt

      - name: Run TTM Squeeze Scanner
        env:
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
          INTERVAL: "4h"
          MIN_QUOTE_VOLUME_USDT: "100000"
          MIN_SQUEEZE_BARS: "3"
          TOP_N: "10"
        run: python main.py
```

---

## 7. `requirements.txt` 清單

```text
aiohttp>=3.9.0
pandas>=2.1.0
numpy>=1.26.0
python-dotenv>=1.0.0
```

---

## 8. Codespaces 按圖施工步驟（Checklist）

1. **建立檔案**：依照第 2 節目錄結構建立所有檔案與 `requirements.txt`。
2. **實作 `src/config.py`**：讀取環境變數與策略預設參數（`BB_LENGTH=20`, `BB_MULT=2.0`, `KC_LENGTH=20`, `KC_MULT=1.5`, `MIN_SQUEEZE_BARS=3`, `INTERVAL="4h"`, `TOP_N=10`）。
3. **實作 `src/gateio_client.py`**：使用 `aiohttp` 抓取 `/spot/tickers` 與 `/spot/candlesticks`（`limit=120`），內建 `Semaphore(20)` 與 `429` 指數退避重試。
4. **實作 `src/indicators.py`**：實作 BB、KC、Squeeze On/Off、線性回歸 Momentum 計算、連續蓄力根數統計與 Top 10 評分排序。
5. **實作 `src/notifier.py`**：格式化訊息並發送至 Telegram Bot API（注意單則訊息 4096 字元上限，必要時分段發送）。
6. **實作 `main.py`**：串接完整流程並加上清晰的 `logging`（印出初篩檔數、成功/失敗數、起漲/起跌點火數與總耗時）。
7. **本地驗證**：在 Codespaces 設定 `.env` 後執行 `python main.py`，確認手機順利收到推播。
8. **上線部署**：Push 至 GitHub，於 **Repository secrets** 填入 `TELEGRAM_BOT_TOKEN` 與 `TELEGRAM_CHAT_ID`，至 **Actions** 頁面手動觸發 **Run workflow** 完成首次雲端驗證。