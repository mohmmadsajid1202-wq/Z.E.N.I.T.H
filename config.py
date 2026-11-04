
import os
from pathlib import Path
from dotenv import load_dotenv

# Project root directory
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")

# AI configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
AI_MODEL = "openai/gpt-oss-20b"

# Application configuration
APP_NAME = "JARVIS"
APP_VERSION = "0.1.0"

# Database configuration
DATABASE_PATH = BASE_DIR / "jarvis.db"

# Validate configuration
if not GROQ_API_KEY:
    raise ValueError(
        "GROQ_API_KEY is missing. Check your .env file."
    )
