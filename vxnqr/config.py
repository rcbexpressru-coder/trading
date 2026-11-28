import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

class Settings:
    base_url = os.getenv("VXNQR_BASE_URL", "https://fapi.binance.com").rstrip("/")
    symbols = tuple(os.getenv("VXNQR_SYMBOLS", "BTCUSDT ETHUSDT").upper().split())
    timeframes = tuple(os.getenv("VXNQR_TIMEFRAMES", "1m 5m 15m 1h 4h").split())
    poll_seconds = max(5, int(os.getenv("VXNQR_POLL_SECONDS", "60")))
    db_path = Path(os.getenv("VXNQR_DB_PATH", "data/vxnqr_market.db"))
    http_timeout = max(5, int(os.getenv("VXNQR_HTTP_TIMEOUT", "15")))
    kline_limit = min(1500, max(50, int(os.getenv("VXNQR_KLINE_LIMIT", "300"))))

SETTINGS = Settings()
