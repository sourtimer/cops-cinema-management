"""Add rating, certificate and tagline to the movie catalogue.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-07
"""
from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "movies",
        sa.Column("tagline", sa.String(length=200), nullable=False, server_default=""),
    )
    op.add_column(
        "movies",
        sa.Column("rating", sa.Numeric(precision=3, scale=1), nullable=True),
    )
    op.add_column(
        "movies",
        sa.Column(
            "certificate",
            sa.String(length=12),
            nullable=False,
            server_default="PG",
        ),
    )


def downgrade():
    op.drop_column("movies", "certificate")
    op.drop_column("movies", "rating")
    op.drop_column("movies", "tagline")
