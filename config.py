import os

from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Environment variable {name} is required. Copy .env.example to .env and fill it in."
        )
    return value


def require_int(name: str) -> int:
    value = require(name)
    try:
        return int(value)
    except ValueError:
        raise RuntimeError(f"Environment variable {name} must be an integer.") from None


BOT_TOKEN = require("BOT_TOKEN")
ADMIN_ID = require_int("ADMIN_ID")
GEMINI_API_KEY = require("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL

DATABASE_URL = URL.create(
    "postgresql+asyncpg",
    username=require("POSTGRES_USER"),
    password=require("POSTGRES_PASSWORD"),
    host=require("POSTGRES_HOST"),
    port=require_int("POSTGRES_PORT"),
    database=require("POSTGRES_DB"),
)
