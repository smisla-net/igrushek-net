"""Disposable PostgreSQL schemas. Never read the application DSN."""

import os
from secrets import token_hex

import asyncpg
import pytest
import pytest_asyncio
from dotenv import dotenv_values

from app import db


@pytest_asyncio.fixture
async def sql():
    dsn = os.getenv("TEST_DATABASE_URL") or dotenv_values(".env").get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to run the SQL tests")
    schema = "audit_" + token_hex(12)
    master = await asyncpg.connect(dsn)
    try:
        await master.execute(f'CREATE SCHEMA "{schema}"')
        try:
            async with asyncpg.create_pool(
                dsn,
                min_size=1,
                max_size=5,
                init=db.connect,
                server_settings={"search_path": schema, "statement_timeout": "5000"},
            ) as pool:
                async with pool.acquire() as conn:
                    assert await conn.fetchval("SELECT current_schema()") == schema
                    await db.setup(conn)
                yield pool
        finally:
            await master.execute(f'DROP SCHEMA "{schema}" CASCADE')
    finally:
        await master.close()
