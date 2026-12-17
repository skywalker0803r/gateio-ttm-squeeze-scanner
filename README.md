# gateio-ttm-squeeze-scanner

Gate.io 現貨市場 TTM Squeeze 自動掃描器。依照已收盤的 4 小時（或其他設定週期）K 線計算布林通道、肯特納通道、Squeeze 與動能訊號，並透過 Telegram 推播起漲／起跌點火 Top 10。

## 功能

- 掃描 Gate.io 所有 `_USDT` 現貨交易對並套用流動性與槓桿/穩定幣排除規則
- 計算布林通道、肯特納通道、Squeeze 狀態與動能柱
- 僅使用已收盤 K 線判斷起漲／起跌點火
- 依蓄力根數、成交量比與動能加速度排序 Top 10
- 支援 Telegram 訊息分段，避免超過單則訊息字數上限
- 支援本機執行與 GitHub Actions 排程

## 專案結構

- `main.py`：掃描流程入口
- `src/gateio_client.py`：Gate.io 公開 API、交易對篩選與重試
- `src/indicators.py`：TTM Squeeze 指標、訊號與評分
- `src/notifier.py`：Telegram 報告格式化與發送
- `src/config.py`：環境變數與策略參數
- `.github/workflows/ttm_scanner.yml`：排程與手動觸發

## 本機執行

1. 建立環境檔：

   ```bash
   cp .env.example .env
   ```

2. 在 `.env` 填入 `TELEGRAM_BOT_TOKEN` 與 `TELEGRAM_CHAT_ID`，再安裝並執行：

   ```bash
   python -m pip install -r requirements.txt
   python main.py
   ```

本專案只讀取 Gate.io 公開行情，不需要 API Key。預設掃描 `4h` K 線、成交額門檻 100,000 USDT、至少 3 根連續壓縮；可在 `.env` 說明中調整參數。

可用參數包括週期、最小成交額、最小壓縮根數、Top N、布林／肯特納長度及倍數；完整清單請參考 `.env.example`。

## GitHub Actions

工作流程 [.github/workflows/ttm_scanner.yml](.github/workflows/ttm_scanner.yml) 每 4 小時整點後第 3 分鐘執行，且支援手動觸發。

在 GitHub repository 的 **Settings → Secrets and variables → Actions → Repository secrets** 新增：

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

接著可在 **Actions → Gate.io TTM Squeeze Scanner** 選擇手動執行。

## 驗證

```bash
python -m compileall -q .
python - <<'PY'
from src.gateio_client import GateIOClient
print(GateIOClient.filter_pairs([
    {"currency_pair": "BTC_USDT", "quote_volume": "1000000"},
    {"currency_pair": "USDC_USDT", "quote_volume": "999999999"},
], 100000))
PY
```

## 免責聲明

本專案為量化研究與通知工具，不構成投資建議。交易決策與風險控管仍由使用者自行負責。