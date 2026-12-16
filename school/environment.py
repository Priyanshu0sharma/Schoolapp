"""Load Neon CLI environment files for Flask and maintenance commands."""

from pathlib import Path

from dotenv import load_dotenv


def load_environment():
    root = Path(__file__).resolve().parent.parent
    for filename in (".env.local", ".env"):
        load_dotenv(root / filename, override=False, interpolate=False)
