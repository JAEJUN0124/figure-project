"""수집 시도 시각과 도구 상태 값

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite는 표를 바꾸는 문장을 곧바로 반영한다. 올리는 도중에 프로그램이 꺼지면 버전은
    # 그대로인데 열만 생겨 있을 수 있으므로, 이미 있는 것은 건너뛰어 다음에 이어서 올린다.
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("items")}
    if "last_fetch_attempt_at" not in columns:
        op.add_column("items", sa.Column("last_fetch_attempt_at", sa.DateTime(), nullable=True))
    # 지금까지는 등록할 때만 수집했고 실패하면 등록되지 않았으므로, 시도와 성공이 같다.
    op.execute(
        sa.text(
            "UPDATE items SET last_fetch_attempt_at = last_fetch_success_at "
            "WHERE last_fetch_attempt_at IS NULL"
        )
    )
    if "app_state" not in inspector.get_table_names():
        op.create_table(
            "app_state",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("value", sa.String(length=200), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("app_state")
    # 표를 새로 만들어 옮기는 방식(batch)을 쓰지 않는다. 옛 표를 지울 때 그 상품들의
    # 가격 기록까지 함께 지워진다(ON DELETE CASCADE).
    op.drop_column("items", "last_fetch_attempt_at")
