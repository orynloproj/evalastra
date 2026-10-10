"""Initial schema and row-level security."""

from alembic import op

from app.core.rls import policy_sql, split_sql
from app.models import Base

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind)
    for statement in split_sql(policy_sql()):
        op.execute(statement)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind)
