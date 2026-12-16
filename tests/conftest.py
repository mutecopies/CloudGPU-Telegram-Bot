"""Integration tests use a fresh, uniquely named PostgreSQL database."""
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row


@pytest.fixture
def database_url():
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    name = f"cloudgpu_{uuid4().hex}_test"
    url = make_conninfo(server, dbname=name)
    schema = Path(__file__).resolve().parents[1] / "sql/schema.sql"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute(schema.read_text(encoding="utf-8"))
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def conn(database_url):
    with psycopg.connect(database_url, autocommit=True, row_factory=dict_row) as connection:
        yield connection
