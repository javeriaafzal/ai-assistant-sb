import os
from functools import lru_cache

from sqlalchemy import create_engine, text


@lru_cache
def engine():
    return create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)


def execute(connection, statement, **values):
    return connection.execute(text(statement), values)


def set_tenant(connection, tenant):
    execute(connection, "SELECT set_config('assistant.tenant', :tenant, true)", tenant=tenant)
