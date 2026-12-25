import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
STATIC = ROOT / "static"
# по умолчанию — экземпляр из scripts/pg_local.sh
DATABASE_URL = os.getenv("DATABASE_URL", f"postgresql://app@/auto_import?host={Path.home()}/.local/share/auto-import/sock")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")


def load(name):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))
