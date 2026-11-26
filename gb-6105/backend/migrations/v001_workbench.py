from sqlalchemy import inspect, text

from src.models import audit, cases, corrections, reviews, runs, users  # Register the tables.
from src.models.base import metadata


def upgrade(connection):
    # Version 1 is additive and fully declarative. create_all also fills in
    # tables introduced by later additive slices for fresh databases.
    metadata.create_all(connection)
    # Tolerate a volume that already has the original runs table.
    run_columns = {column["name"] for column in inspect(connection).get_columns("runs")}
    if "snapshot" not in run_columns:
        connection.execute(text("ALTER TABLE runs ADD COLUMN snapshot JSON"))
