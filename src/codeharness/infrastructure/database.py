"""Database connection and engine management."""
from pathlib import Path
from typing import AsyncIterator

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
