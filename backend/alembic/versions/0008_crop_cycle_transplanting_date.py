"""Add transplanting_date to crop_cycle

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16 15:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("crop_cycle", sa.Column("transplanting_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("crop_cycle", "transplanting_date")
