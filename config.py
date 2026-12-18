import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from a .env file without extra dependencies."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


class Config:
    APP_NAME = "EXPENSE TRACKER"
    APP_TAGLINE = "Track Smarter. Spend Better. Live Financially Free."
    APP_DESCRIPTION = "AGENTIC AI POWERED INTELLIGENT EXPENSE MANAGEMENT AND FINANCIAL PLANNING SYSTEM."

    SECRET_KEY = os.environ.get("NEXORA_SECRET_KEY") or "expense-tracker-dev-secret-key-change-in-production"
    DB_PATH = str((BASE_DIR / os.environ.get("NEXORA_DB_PATH", "data/nexora.db")).resolve())
    ENV = os.environ.get("NEXORA_ENV", "development")
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB max upload (receipts)

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("NEXORA_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    NEXORA_AI_MODEL = os.environ.get("NEXORA_AI_MODEL", "gemini-2.5-flash").strip()

    DEFAULT_CURRENCY = "INR"

    EXPENSE_CATEGORIES = [
        "Food",
        "Shopping",
        "Travel",
        "Education",
        "Entertainment",
        "Healthcare",
        "Rent",
        "Bills",
        "Transportation",
        "Subscriptions",
        "Other",
    ]

    INCOME_CATEGORIES = [
        "Salary",
        "Freelance",
        "Investments",
        "Allowance",
        "Business",
        "Refund",
        "Other",
    ]

    PAYMENT_METHODS = [
        "UPI",
        "Cash",
        "Debit Card",
        "Credit Card",
        "Net Banking",
        "Other",
    ]

    SUPPORTED_CURRENCIES = {
        "INR": {"name": "Indian Rupee", "symbol": "₹", "locale": "en-IN"},
        "USD": {"name": "US Dollar", "symbol": "$", "locale": "en-US"},
        "EUR": {"name": "Euro", "symbol": "€", "locale": "de-DE"},
        "GBP": {"name": "British Pound", "symbol": "£", "locale": "en-GB"},
        "JPY": {"name": "Japanese Yen", "symbol": "¥", "locale": "ja-JP"},
        "AED": {"name": "UAE Dirham", "symbol": "AED ", "locale": "en-AE"},
        "AUD": {"name": "Australian Dollar", "symbol": "A$", "locale": "en-AU"},
        "CAD": {"name": "Canadian Dollar", "symbol": "C$", "locale": "en-CA"},
        "SGD": {"name": "Singapore Dollar", "symbol": "S$", "locale": "en-SG"},
        "CHF": {"name": "Swiss Franc", "symbol": "CHF ", "locale": "de-CH"},
        "CNY": {"name": "Chinese Yuan", "symbol": "¥", "locale": "zh-CN"},
        "SAR": {"name": "Saudi Riyal", "symbol": "SAR ", "locale": "en-SA"},
        "KRW": {"name": "South Korean Won", "symbol": "₩", "locale": "ko-KR"},
        "NZD": {"name": "New Zealand Dollar", "symbol": "NZ$", "locale": "en-NZ"},
        "ZAR": {"name": "South African Rand", "symbol": "R", "locale": "en-ZA"},
        "HKD": {"name": "Hong Kong Dollar", "symbol": "HK$", "locale": "en-HK"},
        "THB": {"name": "Thai Baht", "symbol": "฿", "locale": "th-TH"},
        "MYR": {"name": "Malaysian Ringgit", "symbol": "RM", "locale": "ms-MY"},
        "BRL": {"name": "Brazilian Real", "symbol": "R$", "locale": "pt-BR"},
        "SEK": {"name": "Swedish Krona", "symbol": "kr ", "locale": "sv-SE"},
    }
