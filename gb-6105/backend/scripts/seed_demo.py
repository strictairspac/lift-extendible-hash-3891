import json
from time import time

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from migrations.v001_workbench import upgrade as upgrade_v1
from migrations.v002_correction_snapshots import upgrade as upgrade_v2
from src.config.resources import engine
from src.config.settings import DEMO_PASSWORD
from src.constants.roles import Role
from src.domain.corrections import order_fingerprint, parse_order
from src.domain.scenario import FIXTURES
from src.models.cases import cases
from src.models.corrections import correction_orders
from src.models.users import users
from src.utils.passwords import hash_password


def insert_new(db, table, key, values):
    if db.dialect.name == "postgresql":
        stmt = pg_insert(table).values(**values).on_conflict_do_nothing(index_elements=[key])
    elif db.dialect.name == "sqlite":
        stmt = sqlite_insert(table).values(**values).on_conflict_do_nothing(index_elements=[key])
    else:
        stmt = mysql_insert(table).values(**values).on_duplicate_key_update(**{key: table.c[key]})
    db.execute(stmt)


def setup_schema():
    with engine.begin() as db:
        upgrade_v1(db)
        upgrade_v2(db)


def seed():
    with engine.begin() as db:
        existing = set(db.execute(select(users.c.username)).scalars())
        for role in Role:
            if role.value not in existing:
                insert_new(db, users, "username", {
                    "username": role.value, "role": role.value, "password_hash": hash_password(DEMO_PASSWORD),
                })
        for fixture in FIXTURES:
            insert_new(db, cases, "code", {**fixture, "created_by": "seed"})
        now = int(time())
        for fixture in FIXTURES:
            for raw_order in fixture.get("payload", {}).get("correction_orders", []):
                order = parse_order(raw_order, received_at=now)
                insert_new(db, correction_orders, "order_no", {
                    "order_no": order["order_no"],
                    "signed_on": order["signed_on"],
                    "content_hash": order_fingerprint(order),
                    "payload": {**order, "raw": raw_order},
                    "actor": "seed",
                    "created_at": now,
                })
        return {table.name: db.scalar(select(func.count()).select_from(table)) for table in (users, cases, correction_orders)}


if __name__ == "__main__":
    setup_schema()
    print(json.dumps(seed(), sort_keys=True))
