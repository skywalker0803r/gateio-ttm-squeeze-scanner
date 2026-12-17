import asyncio
from datetime import datetime, timedelta, timezone

import aiohttp


TELEGRAM_API = "https://api.telegram.org"


def format_price(value: float) -> str:
    if value >= 100:
        return f"{value:.2f}"
    if value >= 1:
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return f"{value:.6f}".rstrip("0").rstrip(".")


def format_report(
    bullish: list[dict],
    bearish: list[dict],
    interval: str,
    scanned_count: int,
    now: datetime | None = None,
) -> str:
    now = now or datetime.now(timezone.utc)
    local_time = now.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    lines = [
        "🔥 【Gate.io TTM Squeeze 點火報告】",
        f"🕒 掃描時間：{local_time} (UTC+8)",
        f"⏱ 週期：{interval.upper()} 收盤確認 | 掃描：{scanned_count} 檔 USDT 對",
        "",
        "🟢 起漲點火 Top 10 (蓄力結束向上突破)",
    ]
    if bullish:
        lines.extend(
            f"{position}. {item['pair']} | 現價: {format_price(item['price'])} | 蓄力: {item['squeeze_bars']}根 "
            f"| 量比: {item['volume_ratio']:.1f}x | 動能: 轉強▲"
            for position, item in enumerate(bullish, 1)
        )
    else:
        lines.append("無符合條件標的")

    lines.extend(["", "🔴 起跌點火 Top 10 (蓄力結束向下突破)"])
    if bearish:
        lines.extend(
            f"{position}. {item['pair']} | 現價: {format_price(item['price'])} | 蓄力: {item['squeeze_bars']}根 "
            f"| 量比: {item['volume_ratio']:.1f}x | 動能: 轉弱▼"
            for position, item in enumerate(bearish, 1)
        )
    else:
        lines.append("無符合條件標的")
    lines.extend(["", "⚠️ 免責聲明：本訊息為量化指標自動篩選結果，不構成任何投資建議。"])
    return "\n".join(lines)


def chunk_message(message: str, limit: int = 4096) -> list[str]:
    if len(message) <= limit:
        return [message]
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0
    for line in message.splitlines(keepends=True):
        if current_length + len(line) > limit:
            if current:
                chunks.append("".join(current))
                current = []
                current_length = 0
        if len(line) > limit:
            for start in range(0, len(line), limit):
                chunks.append(line[start:start + limit])
            continue
        current.append(line)
        current_length += len(line)
    if current:
        chunks.append("".join(current))
    return chunks


async def send_telegram(
    token: str,
    chat_id: str,
    message: str,
    session: aiohttp.ClientSession,
) -> None:
    if not token or not chat_id:
        raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
    for chunk in chunk_message(message):
        async with session.post(
            f"{TELEGRAM_API}/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as response:
            if response.status >= 400:
                detail = await response.text()
                raise RuntimeError(f"Telegram API error {response.status}: {detail}")
