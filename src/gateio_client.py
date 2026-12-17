import asyncio
import random
from typing import Iterable

import aiohttp


class GateIOClient:
    def __init__(
        self,
        base_url: str,
        concurrency: int = 20,
        max_retries: int = 3,
        timeout_seconds: float = 20,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.semaphore = asyncio.Semaphore(concurrency)
        self.max_retries = max_retries
        self.timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _get_json(self, session: aiohttp.ClientSession, path: str, params: dict) -> object:
        url = f"{self.base_url}{path}"
        for attempt in range(self.max_retries + 1):
            try:
                async with self.semaphore:
                    async with session.get(url, params=params) as response:
                        if response.status == 429 or response.status >= 500:
                            if attempt >= self.max_retries:
                                response.raise_for_status()
                            delay = (2**attempt) + random.uniform(0, 0.25)
                            await asyncio.sleep(delay)
                            continue
                        response.raise_for_status()
                        return await response.json()
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if attempt >= self.max_retries:
                    raise
                await asyncio.sleep((2**attempt) + random.uniform(0, 0.25))
        raise RuntimeError("request failed unexpectedly")

    async def fetch_tickers(self, session: aiohttp.ClientSession) -> list[dict]:
        data = await self._get_json(session, "/spot/tickers", {})
        return data if isinstance(data, list) else []

    async def fetch_candlesticks(
        self, session: aiohttp.ClientSession, currency_pair: str, interval: str, limit: int
    ) -> list[list]:
        data = await self._get_json(
            session,
            "/spot/candlesticks",
            {"currency_pair": currency_pair, "interval": interval, "limit": limit},
        )
        return data if isinstance(data, list) else []

    @staticmethod
    def filter_pairs(
        tickers: Iterable[dict],
        min_quote_volume_usdt: float,
    ) -> list[str]:
        stable_bases = {
            "USDC",
            "FDUSD",
            "DAI",
            "TUSD",
            "USDE",
            "USDT",
            "BUSD",
            "TUSD",
        }
        leveraged_suffixes = ("3L", "3S", "5L", "5S")
        pairs: list[str] = []
        for ticker in tickers:
            pair = str(ticker.get("currency_pair", "")).upper()
            if not pair.endswith("_USDT"):
                continue
            base = pair.rsplit("_", 1)[0]
            if base in stable_bases or base.endswith(leveraged_suffixes):
                continue
            if pair in {"USDC_USDT", "FDUSD_USDT", "DAI_USDT", "TUSD_USDT", "USDE_USDT"}:
                continue
            try:
                volume = float(ticker.get("quote_volume", 0))
            except (TypeError, ValueError):
                continue
            if volume >= min_quote_volume_usdt:
                pairs.append(pair)
        return sorted(set(pairs))

    @staticmethod
    def closed_candles(candles: Iterable[list]) -> list[list]:
        result = []
        for candle in candles:
            if len(candle) < 8:
                continue
            closed = str(candle[7]).lower()
            if closed in {"false", "0", "no"}:
                continue
            result.append(candle)
        return result
