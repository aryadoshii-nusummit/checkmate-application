"""Add review failure details.

Revision ID: f011a2f174fc
Revises: a6c78401d592
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f011a2f174fc"
down_revision: Union[str, None] = "a6c78401d592"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "review_runs",
        sa.Column(
            "failure_details",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("review_runs", "failure_details")
