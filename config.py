import os
from pathlib import Path
from dotenv import load_dotenv

# Project root directory
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")

# AI configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
AI_MODEL = os.getenv("ZENITH_MODEL") or os.getenv("JARVIS_MODEL", "openai/gpt-oss-20b")
WHISPER_MODEL = "whisper-large-v3-turbo"
MAX_TOOL_ITERATIONS = 5

AVAILABLE_MODELS = [
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]

# Application configuration
APP_NAME = "Z.E.N.I.T.H"
APP_TAGLINE = "Zero-Friction Engine for Neural Intelligence & Task Handling"
APP_VERSION = "0.2.0"

# Paths & database configuration
DATABASE_PATH = BASE_DIR / "zenith.db"
LEGACY_DATABASE_PATH = BASE_DIR / "jarvis.db"
DOWNLOADED_IMAGES_DIR = BASE_DIR / "downloaded_images"
GENERATED_PROJECTS_DIR = BASE_DIR / "generated_projects"

# Validate configuration unless explicitly running in test mode
_is_test = os.getenv("ZENITH_TEST_MODE") == "1" or os.getenv("JARVIS_TEST_MODE") == "1"
if not GROQ_API_KEY and not _is_test:
    raise ValueError(
        "GROQ_API_KEY is missing. Check your .env file."
    )
