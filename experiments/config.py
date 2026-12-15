from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_DB = ROOT_DIR / "dashboard" / "data" / "fall_monitor.db"
