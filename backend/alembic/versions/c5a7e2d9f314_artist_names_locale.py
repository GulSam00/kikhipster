"""artist_names locale

아티스트 현지 이름을 locale 별로 저장한다(이슈 20261113-1630-i18n-artist-names-ja-en).
한국어 한 칸(`name_ko`)이던 표를 (artist_id, locale) 행으로 바꾼다.

기존 행은 지우지 않고 그대로 옮긴다 - 전부 한국어 이름이므로 locale 'ko' 를 채우고
`name_ko` 를 `name` 으로 이름만 바꾼다. 표를 지우고 다시 만들지 않는다(DROP 후 재생성 금지).

downgrade 는 'ko' 가 아닌 행(ja)을 지운 뒤 거꾸로 되돌린다. 예전 스키마에는 그 행을 둘 자리가 없다.

Revision ID: c5a7e2d9f314
Revises: 8c3d5e7f9a12
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa

revision = "c5a7e2d9f314"
down_revision = "8c3d5e7f9a12"
branch_labels = None
depends_on = None

# 8c3d5e7f9a12 가 create_table 의 primary_key=True 로 만든 PK - 이름 규칙(naming_convention)을
# 안 쓰므로 PostgreSQL 기본 이름이다.
PK_NAME = "artist_names_pkey"


def upgrade() -> None:
    # server_default 로 기존 행을 'ko' 로 채운 뒤 기본값은 걷어낸다 - 새 행은 앱이 locale 을 꼭 넣는다.
    op.add_column(
        "artist_names",
        sa.Column("locale", sa.String(), nullable=False, server_default="ko"),
    )
    op.alter_column("artist_names", "locale", server_default=None)
    op.alter_column("artist_names", "name_ko", new_column_name="name")
    op.drop_constraint(PK_NAME, "artist_names", type_="primary")
    op.create_primary_key(PK_NAME, "artist_names", ["artist_id", "locale"])


def downgrade() -> None:
    op.execute("DELETE FROM artist_names WHERE locale <> 'ko'")
    op.drop_constraint(PK_NAME, "artist_names", type_="primary")
    op.create_primary_key(PK_NAME, "artist_names", ["artist_id"])
    op.alter_column("artist_names", "name", new_column_name="name_ko")
    op.drop_column("artist_names", "locale")
