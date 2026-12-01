"""상품, 가격 기록, 요청 기록 테이블

Revision ID: 0001
Revises:
Create Date: 2026-11-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_no", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("image_url", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("tracking", sa.Boolean(), nullable=False),
        sa.Column("purchase_price", sa.Integer(), nullable=True),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("last_fetch_success_at", sa.DateTime(), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("product_no", name="uq_items_product_no"),
    )
    op.create_table(
        "price_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "item_id",
            sa.Integer(),
            sa.ForeignKey("items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("sold_out", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_price_snapshots_item_fetched", "price_snapshots", ["item_id", "fetched_at"])
    op.create_table(
        "fetch_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
    )
    op.create_index("ix_fetch_log_requested_at", "fetch_log", ["requested_at"])


def downgrade() -> None:
    op.drop_index("ix_fetch_log_requested_at", table_name="fetch_log")
    op.drop_table("fetch_log")
    op.drop_index("ix_price_snapshots_item_fetched", table_name="price_snapshots")
    op.drop_table("price_snapshots")
    op.drop_table("items")
