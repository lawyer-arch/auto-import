import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
STATIC = ROOT / "static"
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "data" / "site.db"))
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")


def load(name):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))
