"""Bootstrap idempotente para ambientes com banco PostgreSQL vazio.

- Se o banco já possui `auth_user` (produção ou backup restaurado), não faz nada.
- Se o banco está vazio (ex.: ambiente local recém-criado), cria as tabelas pelos
  models SQLAlchemy, semeia permissões/papéis RBAC padrão e marca `alembic_version`
  em `0010_add_volunteers` para que `alembic upgrade head` aplique a migração seguinte.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text

import app.core.models  # noqa: F401
import app.finance.models  # noqa: F401
import app.inventory.models  # noqa: F401
import app.lodging.models  # noqa: F401
import app.pos.models  # noqa: F401
import app.volunteers.models  # noqa: F401
from app.db.base import Base
from app.db.session import engine

logger = logging.getLogger("maanaim.bootstrap")

_PERMISSIONS_SEED = """
INSERT INTO permission (scope, nome, descricao, categoria, ativo) VALUES
('core:read',  'Core - Ler',       'Visualizar eventos e dados básicos', 'core', true),
('core:write', 'Core - Editar',    'Criar/editar eventos', 'core', true),
('finance:read',  'Financeiro - Ler',    'Visualizar lançamentos e relatórios', 'finance', true),
('finance:write', 'Financeiro - Editar', 'Criar/editar lançamentos financeiros', 'finance', true),
('inventory:read',  'Estoque - Ler',    'Visualizar produtos e estoque', 'inventory', true),
('inventory:write', 'Estoque - Editar', 'Criar/editar produtos, entradas, requisições', 'inventory', true),
('lodging:read',  'Hospedagem - Ler',    'Visualizar chalés e reservas', 'lodging', true),
('lodging:write', 'Hospedagem - Editar', 'Criar/editar chalés, reservas e ações', 'lodging', true),
('pos:read',  'PDV - Ler',    'Visualizar vendas e dashboard PDV', 'pos', true),
('pos:write', 'PDV - Editar', 'Realizar vendas, abrir caixa, editar estoque local', 'pos', true),
('admin:read',  'Admin - Ler',    'Visualizar configurações administrativas', 'admin', true),
('admin:write', 'Admin - Editar', 'Gerenciar usuários, permissões e configurações do sistema', 'admin', true),
('reports:read',  'Relatórios - Ler',    'Visualizar relatórios', 'reports', true),
('reports:write', 'Relatórios - Editar', 'Exportar e gerar relatórios', 'reports', true)
ON CONFLICT (scope) DO NOTHING
"""

_ROLES_SEED = """
INSERT INTO role (nome, descricao, ativo) VALUES
('Operador', 'Acesso básico de leitura e operações do dia-a-dia', true),
('Gerente',  'Acesso completo a todos os módulos operacionais', true),
('Administrador', 'Acesso total ao sistema incluindo configurações e usuários', true)
ON CONFLICT (nome) DO NOTHING
"""

_ROLE_PERMS_SEED = [
    """
    INSERT INTO role_permission (role_id, permission_id)
    SELECT r.id, p.id FROM role r, permission p
    WHERE r.nome = 'Operador' AND p.scope IN (
        'core:read', 'pos:read', 'pos:write', 'finance:read',
        'inventory:read', 'lodging:read', 'reports:read'
    )
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO role_permission (role_id, permission_id)
    SELECT r.id, p.id FROM role r, permission p
    WHERE r.nome = 'Gerente' AND p.scope IN (
        'core:read', 'core:write', 'finance:read', 'finance:write',
        'inventory:read', 'inventory:write', 'lodging:read', 'lodging:write',
        'pos:read', 'pos:write', 'reports:read', 'reports:write'
    )
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO role_permission (role_id, permission_id)
    SELECT r.id, p.id FROM role r, permission p
    WHERE r.nome = 'Administrador' AND p.ativo = true
    ON CONFLICT DO NOTHING
    """,
]


async def bootstrap() -> None:
    async with engine.begin() as conn:
        exists = (await conn.execute(text("SELECT to_regclass('public.auth_user')"))).scalar()
        if exists is not None:
            print("[bootstrap] Banco existente detectado — seguindo para alembic upgrade head.")
            return

        print("[bootstrap] Banco vazio detectado — criando schema inicial v2...")
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(_PERMISSIONS_SEED))
        await conn.execute(text(_ROLES_SEED))
        for sql in _ROLE_PERMS_SEED:
            await conn.execute(text(sql))

        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS alembic_version "
                "(version_num VARCHAR(32) NOT NULL, CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
            )
        )
        await conn.execute(text("DELETE FROM alembic_version"))
        await conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0010_add_volunteers')"))
        print("[bootstrap] Schema inicial e RBAC criados com sucesso.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(bootstrap())
