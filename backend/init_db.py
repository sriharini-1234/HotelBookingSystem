"""Initialize a local or remote PostgreSQL database (optional outside Docker)."""
from pathlib import Path
from app.database import engine

sql = (Path(__file__).resolve().parents[1] / "database" / "init.sql").read_text()
with engine.begin() as conn:
    conn.exec_driver_sql(sql)
print("Database initialized. For an existing schema, use a reviewed migration.")
