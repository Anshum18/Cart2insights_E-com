from pathlib import Path
import os
from dotenv import load_dotenv # type: ignore
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1] 
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "cleaned"
FEATURE_DIR = DATA_DIR / "features"
REPORT_DIR = ROOT / "reports"
FIGURE_DIR = REPORT_DIR / "figures"
SQL_RESULT_DIR = REPORT_DIR / "sql_results"

for folder in (RAW_DIR, CLEAN_DIR, FEATURE_DIR, FIGURE_DIR, SQL_RESULT_DIR):
    folder.mkdir(parents=True, exist_ok=True)

load_dotenv(ROOT / ".env")


def get_database_name() -> str:
    return os.getenv("MYSQL_DATABASE", "cart2insights")


def get_engine(with_database: bool = True):
    """Create a MySQL SQLAlchemy engine using .env settings."""
    user = os.getenv("MYSQL_USER")
    password = os.getenv("MYSQL_PASSWORD")
    host = os.getenv("MYSQL_HOST", "localhost")
    port = int(os.getenv("MYSQL_PORT", "3306"))
    if not user or password is None:
        raise RuntimeError("Set MYSQL_USER and MYSQL_PASSWORD in the project .env file.")
    url = URL.create(
        "mysql+pymysql",
        username=user,
        password=password,
        host=host,
        port=port,
        database=get_database_name() if with_database else None,
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, pool_pre_ping=True, pool_recycle=3600)
