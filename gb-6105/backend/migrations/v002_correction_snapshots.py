from sqlalchemy import inspect, text

from migrations.v001_workbench import upgrade as upgrade_v1


def upgrade(connection):
    # Ensure all SQLAlchemy tables are registered before the additive ALTER.
    upgrade_v1(connection)
    columns = {column["name"] for column in inspect(connection).get_columns("runs")}
    if "snapshot" not in columns:
        connection.execute(text("ALTER TABLE runs ADD COLUMN snapshot JSON"))
