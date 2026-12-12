from pathlib import Path

from app.config import settings
from app.database import BASE_DIR

# Wspólny katalog nagrań: worker głosowy (app/voice/agent.py) zapisuje tu pliki, API (app/core/calls.py) je odtwarza.
RECORDINGS_DIR = Path(settings.recordings_dir)
if not RECORDINGS_DIR.is_absolute():
    RECORDINGS_DIR = BASE_DIR / RECORDINGS_DIR
