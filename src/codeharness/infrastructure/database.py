"""Database connection and engine management."""
from pathlib import Path
from typing import AsyncIterator
import re
import sqlite3

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from codeharness.infrastructure.tables import Base


class Database:
    """Database connection manager."""

    def __init__(self, db_path: Path) -> None:
        """
        Initialize database connection.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.engine: AsyncEngine | None = None
        self.session_factory: sessionmaker | None = None

    async def initialize(self) -> None:
        """Initialize database engine and create tables."""
        # Ensure parent directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Existing SQLite databases need the session workspace constraint relaxed.
        if self.db_path.exists():
            with sqlite3.connect(self.db_path) as db:
                agent_columns = db.execute("PRAGMA table_info(agent_runs)").fetchall()
                wanted = {
                    "resume_tool_call_id": "VARCHAR",
                    "model_id": "VARCHAR",
                    "provider_config_id": "VARCHAR",
                    "reasoning_effort": "VARCHAR",
                    "omit_temperature": "BOOLEAN NOT NULL DEFAULT 0",
                }
                if agent_columns and any(name not in {c[1] for c in agent_columns} for name in wanted):
                    db.execute("BEGIN IMMEDIATE")
                    agent_columns = db.execute("PRAGMA table_info(agent_runs)").fetchall()
                    existing = {c[1] for c in agent_columns}
                    for name, column_type in wanted.items():
                        if name not in existing:
                            db.execute(f"ALTER TABLE agent_runs ADD COLUMN {name} {column_type}")
                    db.commit()
                columns = db.execute("PRAGMA table_info(sessions)").fetchall()
                if any(c[1] == "workspace_id" and c[3] for c in columns):
                    db.execute("PRAGMA foreign_keys=OFF")
                    db.execute("BEGIN IMMEDIATE")
                    try:
                        sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone()[0]
                        updated, count = re.subn(r'(workspace_id\s+\w+)\s+NOT NULL', r'\1', sql, count=1, flags=re.I)
                        if count != 1:
                            raise RuntimeError("Cannot safely migrate sessions schema")
                        objects = db.execute("SELECT sql FROM sqlite_master WHERE tbl_name='sessions' AND type IN ('index', 'trigger') AND sql IS NOT NULL").fetchall()
                        updated = re.sub(r'CREATE TABLE\s+[^\s(]+', 'CREATE TABLE sessions_new', updated, count=1, flags=re.I)
                        db.execute(updated)
                        db.execute("INSERT INTO sessions_new SELECT * FROM sessions")
                        db.execute("DROP TABLE sessions")
                        db.execute("ALTER TABLE sessions_new RENAME TO sessions")
                        for (statement,) in objects:
                            db.execute(statement)
                        if db.execute("PRAGMA foreign_key_check").fetchone():
                            raise RuntimeError("Foreign key check failed during session migration")
                        db.commit()
                    except Exception:
                        db.rollback()
                        raise

        # Create async engine
        database_url = f"sqlite+aiosqlite:///{self.db_path}"
        self.engine = create_async_engine(
            database_url,
            echo=False,
            future=True,
        )

        # Enable foreign keys and WAL mode for SQLite
        @event.listens_for(self.engine.sync_engine, "connect")
        def set_sqlite_pragma(dbapi_conn, connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        # Create tables
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        # Create session factory
        self.session_factory = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def close(self) -> None:
        """Close database connections."""
        if self.engine:
            await self.engine.dispose()

    def get_session(self) -> AsyncIterator[AsyncSession]:
        """
        Get database session context manager.

        Usage:
            async with db.get_session() as session:
                await session.execute(...)
        """
        if not self.session_factory:
            raise RuntimeError("Database not initialized")

        return self.session_factory()

    async def __aenter__(self) -> "Database":
        """Async context manager entry."""
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.close()
