"""add_ocr_debug_data

Revision ID: 002
Revises: 001
Create Date: 2026-03-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '002'
down_revision: Union[str, None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create ocr_debug_data table
    op.create_table('ocr_debug_data',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('job_id', sa.Integer(), nullable=False),
        # OCR stage outputs
        sa.Column('raw_ocr_result', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('text_blocks', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('layout_result', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('anchor_results', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('table_results', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('preprocessing_metadata', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('image_quality_metrics', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('structure_quality_score', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('validation_results', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('structured_text', sa.Text(), nullable=True),
        # LLM stage outputs
        sa.Column('llm_prompt', sa.Text(), nullable=True),
        sa.Column('llm_raw_response', sa.Text(), nullable=True),
        sa.Column('llm_parsed_result', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('llm_merged_result', postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ocr_debug_data_id'), 'ocr_debug_data', ['id'], unique=False)
    op.create_index(op.f('ix_ocr_debug_data_job_id'), 'ocr_debug_data', ['job_id'], unique=False)
    op.create_index(op.f('ix_ocr_debug_data_created_at'), 'ocr_debug_data', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ocr_debug_data_created_at'), table_name='ocr_debug_data')
    op.drop_index(op.f('ix_ocr_debug_data_job_id'), table_name='ocr_debug_data')
    op.drop_index(op.f('ix_ocr_debug_data_id'), table_name='ocr_debug_data')
    op.drop_table('ocr_debug_data')
