import numpy as np
import pandas as pd


def rolling_linreg(values: pd.Series, length: int) -> pd.Series:
    x = np.arange(length, dtype=float)
    x_mean = x.mean()
    denominator = ((x - x_mean) ** 2).sum()

    def endpoint(window: np.ndarray) -> float:
        y = np.asarray(window, dtype=float)
        if not np.isfinite(y).all():
            return np.nan
        y_mean = y.mean()
        slope = ((x - x_mean) * (y - y_mean)).sum() / denominator
        intercept = y_mean - slope * x_mean
        return intercept + slope * x[-1]

    return values.rolling(length).apply(endpoint, raw=True)


def calculate_indicators(
    candles: list[list],
    bb_length: int = 20,
    bb_mult: float = 2.0,
    kc_length: int = 20,
    kc_mult: float = 1.5,
    atr_length: int = 20,
) -> pd.DataFrame:
    if not candles:
        return pd.DataFrame()
    frame = pd.DataFrame(
        candles,
        columns=["timestamp", "quote_volume", "close", "high", "low", "open", "base_volume", "is_closed"],
    )
    for column in ("close", "high", "low", "quote_volume", "base_volume", "open"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    close = frame["close"]
    high = frame["high"]
    low = frame["low"]

    bb_mid = close.rolling(bb_length).mean()
    bb_std = close.rolling(bb_length).std(ddof=0)
    bb_upper = bb_mid + bb_mult * bb_std
    bb_lower = bb_mid - bb_mult * bb_std

    previous_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(span=atr_length, adjust=False).mean()
    kc_mid = close.ewm(span=kc_length, adjust=False).mean()
    kc_upper = kc_mid + kc_mult * atr
    kc_lower = kc_mid - kc_mult * atr

    squeeze_on = (bb_lower > kc_lower) & (bb_upper < kc_upper)

    highest = high.rolling(kc_length).max()
    lowest = low.rolling(kc_length).min()
    sma_close = close.rolling(kc_length).mean()
    delta = close - ((highest + lowest) / 2 + sma_close) / 2
    momentum = rolling_linreg(delta, kc_length)

    frame["bb_upper"] = bb_upper
    frame["bb_lower"] = bb_lower
    frame["kc_upper"] = kc_upper
    frame["kc_lower"] = kc_lower
    frame["squeeze_on"] = squeeze_on
    frame["momentum"] = momentum
    frame["atr"] = atr
    return frame


def squeeze_bars(frame: pd.DataFrame, index: int) -> int:
    previous = frame.iloc[index - 1]["squeeze_on"]
    if index < 1 or pd.isna(previous) or bool(previous) is not True:
        return 0
    bars = 0
    for pos in range(index - 1, -1, -1):
        value = frame.iloc[pos]["squeeze_on"]
        if pd.isna(value) or bool(value) is not True:
            break
        bars += 1
    return bars


def analyze_pair(
    pair: str,
    frame: pd.DataFrame,
    min_squeeze_bars: int,
    top_n: int,
    score_weights: tuple[float, float, float],
) -> dict | None:
    del top_n
    if frame.empty or len(frame) < 2:
        return None
    latest = len(frame) - 1
    squeeze_on = frame["squeeze_on"]
    momentum = frame["momentum"]
    if (
        pd.isna(squeeze_on.iloc[latest])
        or pd.isna(squeeze_on.iloc[latest - 1])
        or pd.isna(momentum.iloc[latest])
        or pd.isna(momentum.iloc[latest - 1])
    ):
        return None
    if bool(squeeze_on.iloc[latest]) or not bool(squeeze_on.iloc[latest - 1]):
        return None

    bars = squeeze_bars(frame, latest)
    if bars < min_squeeze_bars:
        return None

    mom_now = float(momentum.iloc[latest])
    mom_previous = float(momentum.iloc[latest - 1])
    direction = None
    if mom_now > 0 and mom_now > mom_previous:
        direction = "bullish"
    elif mom_now < 0 and mom_now < mom_previous:
        direction = "bearish"
    if direction is None:
        return None

    volume = frame["quote_volume"] if "quote_volume" in frame else frame["base_volume"]
    prior_volume = volume.iloc[max(0, latest - 20):latest]
    average_volume = float(prior_volume.mean()) if len(prior_volume) else float("nan")
    fire_volume = float(volume.iloc[latest])
    volume_ratio = fire_volume / average_volume if average_volume > 0 else 0.0
    close = float(frame["close"].iloc[latest])
    mom_accel = abs(mom_now - mom_previous) / close if close != 0 else 0.0
    squeeze_score = min(bars, 20)
    score = (
        score_weights[0] * squeeze_score
        + score_weights[1] * volume_ratio
        + score_weights[2] * mom_accel
    )
    return {
        "pair": pair,
        "direction": direction,
        "price": close,
        "squeeze_bars": bars,
        "volume_ratio": volume_ratio,
        "mom_accel": mom_accel,
        "momentum": mom_now,
        "score": score,
    }


def rank_signals(signals: list[dict], top_n: int) -> tuple[list[dict], list[dict]]:
    bullish = sorted(
        (signal for signal in signals if signal["direction"] == "bullish"),
        key=lambda signal: signal["score"],
        reverse=True,
    )[:top_n]
    bearish = sorted(
        (signal for signal in signals if signal["direction"] == "bearish"),
        key=lambda signal: signal["score"],
        reverse=True,
    )[:top_n]
    return bullish, bearish
