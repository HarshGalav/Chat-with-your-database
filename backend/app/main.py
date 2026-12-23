import psycopg
from fastapi import FastAPI

from app.config import settings

app = FastAPI(title="Chat with your database")


@app.get("/health")
def health() -> dict[str, str]:
    status = {}
    for name, dsn in [("app_db", settings.app_dsn), ("demo_db", settings.demo_reader_dsn)]:
        try:
            with psycopg.connect(dsn, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            status[name] = "ok"
        except psycopg.Error:
            status[name] = "unavailable"
    return status
