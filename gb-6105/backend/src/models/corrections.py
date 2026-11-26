from sqlalchemy import JSON, BigInteger, Column, ForeignKey, Integer, String, Table

from .base import metadata


correction_orders = Table(
    "correction_orders", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("case_id", ForeignKey("cases.id"), nullable=True, index=True),
    Column("order_no", String(120), unique=True, nullable=False, index=True),
    Column("signed_on", String(32), nullable=False, index=True),
    Column("content_hash", String(64), nullable=False),
    Column("payload", JSON(none_as_null=True), nullable=False),
    Column("actor", String(48), nullable=False),
    Column("created_at", BigInteger, nullable=False, index=True),
)

# Vocabulary alias for callers that name the table after the document class.
corrections = correction_orders
