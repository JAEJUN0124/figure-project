"""수량과 여러 건의 결제 기록

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0002와 같이, 올리는 도중에 프로그램이 꺼져도 다음에 이어서 올릴 수 있게 이미 있는 것은
    # 건너뛴다.
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("items")}
    if "quantity" not in columns:
        op.add_column(
            "items", sa.Column("quantity", sa.Integer(), nullable=False, server_default="1")
        )
    if "purchases" not in inspector.get_table_names():
        op.create_table(
            "purchases",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "item_id",
                sa.Integer(),
                sa.ForeignKey("items.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column("paid_on", sa.Date(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        inspector = sa.inspect(op.get_bind())
    # 표만 생기고 색인은 아직인 때에 꺼졌을 수 있으므로 표와 따로 확인한다.
    if "ix_purchases_item" not in {index["name"] for index in inspector.get_indexes("purchases")}:
        op.create_index("ix_purchases_item", "purchases", ["item_id"])

    if "purchase_price" in columns:
        # 상품에 하나씩 두던 구매금액과 구매일을 결제 한 건으로 옮긴다. 구매일을 적지 않은
        # 것은 등록한 날로 둔다. 등록 시각은 UTC로 저장돼 있고 낸 날은 PC의 현지 날짜이므로
        # 현지 시각으로 바꿔 날짜를 뽑는다. 금액 없이 날짜만 적은 것은 옮길 값이 없다.
        # 이미 결제 기록이 있는 상품은 앞서 옮기다 끊긴 것이므로 다시 옮기지 않는다.
        op.execute(
            sa.text(
                "INSERT INTO purchases (item_id, amount, paid_on, created_at) "
                "SELECT id, purchase_price, "
                "COALESCE(purchase_date, date(created_at, 'localtime')), created_at "
                "FROM items "
                "WHERE purchase_price IS NOT NULL "
                "AND NOT EXISTS (SELECT 1 FROM purchases WHERE purchases.item_id = items.id)"
            )
        )
        # 표를 새로 만들어 옮기는 방식(batch)을 쓰지 않는다. 옛 표를 지울 때 그 상품들의
        # 가격 기록까지 함께 지워진다(ON DELETE CASCADE).
        op.drop_column("items", "purchase_price")
    if "purchase_date" in columns:
        op.drop_column("items", "purchase_date")


def downgrade() -> None:
    # 여러 건을 한 쌍으로 되돌리므로 금액은 더한 값, 날짜는 가장 늦은 날이 된다.
    op.add_column("items", sa.Column("purchase_price", sa.Integer(), nullable=True))
    op.add_column("items", sa.Column("purchase_date", sa.Date(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE items SET "
            "purchase_price = (SELECT SUM(amount) FROM purchases WHERE item_id = items.id), "
            "purchase_date = (SELECT MAX(paid_on) FROM purchases WHERE item_id = items.id)"
        )
    )
    op.drop_index("ix_purchases_item", table_name="purchases")
    op.drop_table("purchases")
    op.drop_column("items", "quantity")
