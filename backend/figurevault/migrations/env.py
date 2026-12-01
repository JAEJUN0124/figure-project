"""Alembic 실행 환경.

도구를 실행할 때는 db.run_migrations가 연결을 넘겨 준다. 개발 중에 alembic 명령을
직접 쓸 때는 설정의 DB 주소로 연결한다.
"""

from __future__ import annotations

from alembic import context

import figurevault.models  # noqa: F401  (테이블 정의를 Base에 등록)
from figurevault.config import load_settings
from figurevault.db import Base, create_db_engine

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return

    settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = create_db_engine(settings.db_url)
    with engine.connect() as new_connection:
        _run(new_connection)
        new_connection.commit()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("오프라인 모드는 지원하지 않는다")

run_migrations_online()
