import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()


class Settings:
    base_url = os.getenv("VXNQR_BASE_URL", "https://fapi.binance.com").rstrip("/")
    symbols = tuple(os.getenv("VXNQR_SYMBOLS", "BTCUSDT ETHUSDT").upper().split())
    timeframes = tuple(os.getenv("VXNQR_TIMEFRAMES", "1m 5m 15m 1h 4h").split())
    poll_seconds = max(5, int(os.getenv("VXNQR_POLL_SECONDS", "60")))
    history_refresh_seconds = max(300, int(os.getenv("VXNQR_HISTORY_REFRESH_SECONDS", "1800")))
    db_path = Path(os.getenv("VXNQR_DB_PATH", "data/vxnqr_market.db"))
    http_timeout = max(5, int(os.getenv("VXNQR_HTTP_TIMEOUT", "15")))
    kline_limit = min(1500, max(50, int(os.getenv("VXNQR_KLINE_LIMIT", "300"))))
    max_symbols = min(100, max(2, int(os.getenv("VXNQR_MAX_SYMBOLS", "20"))))
    min_quote_volume = max(0.0, float(os.getenv("VXNQR_MIN_QUOTE_VOLUME", "10000000")))


SETTINGS = Settings()
