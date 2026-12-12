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
    op.add_column("items", sa.Column("last_fetch_attempt_at", sa.DateTime(), nullable=True))
    # 지금까지는 등록할 때만 수집했고 실패하면 등록되지 않았으므로, 시도와 성공이 같다.
    op.execute(sa.text("UPDATE items SET last_fetch_attempt_at = last_fetch_success_at"))
    op.create_table(
        "app_state",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.String(length=200), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_state")
    with op.batch_alter_table("items") as batch:
        batch.drop_column("last_fetch_attempt_at")
