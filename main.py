import asyncio
import logging
import time

import aiohttp

from src.config import SETTINGS
from src.gateio_client import GateIOClient
from src.indicators import analyze_pair, calculate_indicators, rank_signals
from src.notifier import format_report, send_telegram


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOGGER = logging.getLogger("ttm_squeeze")


async def fetch_and_analyze(
    client: GateIOClient,
    session: aiohttp.ClientSession,
    pair: str,
) -> tuple[bool, dict | None]:
    try:
        candles = await client.fetch_candlesticks(session, pair, SETTINGS.interval, SETTINGS.candle_limit)
        closed = client.closed_candles(candles)
        frame = calculate_indicators(
            closed,
            SETTINGS.bb_length,
            SETTINGS.bb_mult,
            SETTINGS.kc_length,
            SETTINGS.kc_mult,
            SETTINGS.atr_length,
        )
        signal = analyze_pair(
            pair,
            frame,
            SETTINGS.min_squeeze_bars,
            SETTINGS.top_n,
            (
                SETTINGS.score_squeeze_weight,
                SETTINGS.score_volume_weight,
                SETTINGS.score_momentum_weight,
            ),
        )
        return True, signal
    except Exception as exc:
        LOGGER.warning("failed %s: %s", pair, exc)
        return False, None


async def run() -> None:
    started = time.monotonic()
    client = GateIOClient(SETTINGS.gateio_base_url)
    timeout = aiohttp.ClientTimeout(total=60)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        tickers = await client.fetch_tickers(session)
        pairs = client.filter_pairs(tickers, SETTINGS.min_quote_volume_usdt)
        LOGGER.info("initial screening: %d pairs", len(pairs))

        results = await asyncio.gather(
            *(fetch_and_analyze(client, session, pair) for pair in pairs)
        )
        successful = sum(success for success, _ in results)
        failed = len(results) - successful
        signals = [signal for success, signal in results if success and signal is not None]
        bullish, bearish = rank_signals(signals, SETTINGS.top_n)
        LOGGER.info(
            "scan complete: success=%d failed=%d bullish=%d bearish=%d",
            successful,
            failed,
            len(bullish),
            len(bearish),
        )
        report = format_report(
            bullish,
            bearish,
            SETTINGS.interval,
            len(pairs),
        )
        LOGGER.info("sending Telegram report")
        await send_telegram(
            SETTINGS.telegram_bot_token,
            SETTINGS.telegram_chat_id,
            report,
            session,
        )
    LOGGER.info("total elapsed: %.2fs", time.monotonic() - started)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception:
        LOGGER.exception("scanner terminated with an error")
        raise
