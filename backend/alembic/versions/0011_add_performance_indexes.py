"""Adiciona índices de performance nas tabelas operacionais (100% aditivo).

Revision ID: 0011_add_performance_indexes
Revises: 0010_add_volunteers
Create Date: 2026-12-10
"""

from __future__ import annotations

from alembic import op

revision = "0011_add_performance_indexes"
down_revision = "0010_add_volunteers"
branch_labels = None
depends_on = None

_INDEXES: list[tuple[str, str, str]] = [
    ("ix_core_auditlog_created_at", "core_auditlog", "created_at DESC"),
    ("ix_core_auditlog_user_id", "core_auditlog", "user_id"),
    ("ix_finance_lancamento_evento_data", "finance_lancamentofinanceiro", "evento_id, data"),
    ("ix_finance_lancamento_categoria_id", "finance_lancamentofinanceiro", "categoria_id"),
    ("ix_finance_anexo_lancamento_id", "finance_anexolancamento", "lancamento_id"),
    ("ix_pos_venda_evento_local_data", "pos_vendamobile", "evento_id, local_id, data_hora DESC"),
    ("ix_pos_venda_turno_id", "pos_vendamobile", "turno_id"),
    ("ix_pos_turnocaixa_evento_fechado", "pos_turnocaixa", "evento_id, fechado"),
    ("ix_pos_produtolocal_local_id", "pos_produtolocal", "local_id"),
    ("ix_lodging_reserva_chale_datas", "lodging_reservachale", "chale_id, data_entrada, data_saida"),
    ("ix_lodging_acao_chale_datas", "lodging_acaochale", "chale_id, data_inicio, data_fim"),
    ("ix_inventory_requisicao_evento_status", "inventory_requisicaosaida", "evento_id, status"),
]


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})")


def downgrade() -> None:
    for name, _, _ in reversed(_INDEXES):
        op.execute(f"DROP INDEX IF EXISTS {name}")
