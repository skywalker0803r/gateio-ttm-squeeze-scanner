import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


@dataclass(frozen=True)
class Settings:
    gateio_base_url: str = os.getenv("GATEIO_BASE_URL", "https://api.gateio.ws/api/v4")
    interval: str = os.getenv("INTERVAL", "4h")
    candle_limit: int = env_int("CANDLE_LIMIT", 120)
    min_quote_volume_usdt: float = env_float("MIN_QUOTE_VOLUME_USDT", 100000)
    min_squeeze_bars: int = env_int("MIN_SQUEEZE_BARS", 3)
    top_n: int = env_int("TOP_N", 10)
    bb_length: int = env_int("BB_LENGTH", 20)
    bb_mult: float = env_float("BB_MULT", 2.0)
    kc_length: int = env_int("KC_LENGTH", 20)
    kc_mult: float = env_float("KC_MULT", 1.5)
    atr_length: int = env_int("ATR_LENGTH", 20)
    score_squeeze_weight: float = env_float("SCORE_SQUEEZE_WEIGHT", 1.0)
    score_volume_weight: float = env_float("SCORE_VOLUME_WEIGHT", 1.0)
    score_momentum_weight: float = env_float("SCORE_MOMENTUM_WEIGHT", 1.0)
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")


SETTINGS = Settings()
