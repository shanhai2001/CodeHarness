"""Database connection and engine management."""
import re
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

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
                    "skill_ids": "TEXT",
                }
                if agent_columns and any(name not in {c[1] for c in agent_columns} for name in wanted):
                    db.execute("BEGIN IMMEDIATE")
                    agent_columns = db.execute("PRAGMA table_info(agent_runs)").fetchall()
                    existing = {c[1] for c in agent_columns}
                    for name, column_type in wanted.items():
                        if name not in existing:
                            db.execute(f"ALTER TABLE agent_runs ADD COLUMN {name} {column_type}")
                    db.commit()
                run_columns = db.execute("PRAGMA table_info(runs)").fetchall()
                if run_columns:
                    existing = {column[1] for column in run_columns}
                    if "parent_run_id" not in existing:
                        db.execute("ALTER TABLE runs ADD COLUMN parent_run_id VARCHAR")
                    if "agent_type" not in existing:
                        db.execute(
                            "ALTER TABLE runs ADD COLUMN agent_type VARCHAR "
                            "NOT NULL DEFAULT 'main'"
                        )
                    run_additions = {
                        "isolation": "VARCHAR",
                        "worktree_path": "TEXT",
                        "worktree_branch": "VARCHAR",
                        "worktree_base_commit": "VARCHAR",
                        "worktree_changed_files": "TEXT NOT NULL DEFAULT '[]'",
                        "worktree_cleaned": (
                            "BOOLEAN NOT NULL DEFAULT 0"
                        ),
                        "worktree_warnings": "TEXT NOT NULL DEFAULT '[]'",
                    }
                    for name, column_type in run_additions.items():
                        if name not in existing:
                            db.execute(
                                f"ALTER TABLE runs ADD COLUMN {name} {column_type}"
                            )
                    db.execute(
                        "CREATE INDEX IF NOT EXISTS idx_runs_parent "
                        "ON runs(parent_run_id, created_at)"
                    )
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

                # Incremental additions for the memory subsystem. These defaulted
                # columns are safe to add to existing local databases.
                memory_columns = db.execute("PRAGMA table_info(memories)").fetchall()
                if memory_columns:
                    existing = {column[1] for column in memory_columns}
                    additions = {
                        "scope": "VARCHAR NOT NULL DEFAULT 'project'",
                        "scope_id": "VARCHAR",
                        "source_run_id": "VARCHAR",
                        "evidence_refs": "TEXT NOT NULL DEFAULT '[]'",
                        "backend_id": "VARCHAR",
                        "confidence": "FLOAT",
                        "applicable_conditions": "TEXT",
                        "embedding_fingerprint": "VARCHAR",
                        "version": "INTEGER NOT NULL DEFAULT 1",
                        "last_accessed_at": "DATETIME",
                        "expires_at": "DATETIME",
                    }
                    added_scope_id = "scope_id" not in existing
                    for name, column_type in additions.items():
                        if name not in existing:
                            db.execute(
                                f"ALTER TABLE memories ADD COLUMN {name} {column_type}"
                            )
                    db.execute(
                        "UPDATE memories SET scope_id = CASE "
                        "WHEN scope = 'user' THEN 'user:local' "
                        "ELSE 'project:' || workspace_id END "
                        "WHERE scope_id IS NULL OR scope_id = ''"
                    )
                    db.execute(
                        "CREATE INDEX IF NOT EXISTS idx_memories_scope_status "
                        "ON memories(workspace_id, scope, status)"
                    )
                    db.commit()
                    schema_sql = db.execute(
                        "SELECT sql FROM sqlite_master "
                        "WHERE type='table' AND name='memories'"
                    ).fetchone()
                    create_sql = schema_sql[0] if schema_sql else ""
                    needs_rebuild = added_scope_id or any(
                        marker not in create_sql
                        for marker in (
                            "deprecated",
                            "check_memory_scope",
                            "uq_memory_source_content",
                        )
                    )
                    if needs_rebuild:
                        # ALTER TABLE cannot replace older CHECK constraints or add
                        # a composite UNIQUE constraint. Rebuild the local metadata
                        # table atomically while retaining every known memory row.
                        db.execute("PRAGMA foreign_keys=OFF")
                        db.execute("BEGIN IMMEDIATE")
                        try:
                            old_columns = {
                                row[1]
                                for row in db.execute(
                                    "PRAGMA table_info(memories)"
                                ).fetchall()
                            }
                            db.execute("ALTER TABLE memories RENAME TO memories_legacy")
                            db.execute(
                                """
                                CREATE TABLE memories (
                                    id VARCHAR NOT NULL PRIMARY KEY,
                                    workspace_id VARCHAR NOT NULL,
                                    session_id VARCHAR,
                                    scope VARCHAR NOT NULL DEFAULT 'project',
                                    scope_id VARCHAR NOT NULL,
                                    type VARCHAR NOT NULL,
                                    content TEXT NOT NULL,
                                    source TEXT,
                                    source_run_id VARCHAR,
                                    evidence_refs TEXT NOT NULL DEFAULT '[]',
                                    status VARCHAR NOT NULL,
                                    backend_id VARCHAR,
                                    confidence FLOAT,
                                    applicable_conditions TEXT,
                                    embedding_fingerprint VARCHAR,
                                    version INTEGER NOT NULL DEFAULT 1,
                                    last_accessed_at DATETIME,
                                    expires_at DATETIME,
                                    embedding TEXT,
                                    created_at DATETIME NOT NULL,
                                    updated_at DATETIME NOT NULL,
                                    CONSTRAINT check_memory_scope
                                        CHECK (scope IN ('project', 'user')),
                                    CONSTRAINT check_memory_status
                                        CHECK (status IN (
                                            'candidate', 'verified', 'deprecated'
                                        )),
                                    CONSTRAINT uq_memory_source_content
                                        UNIQUE (source_run_id, content),
                                    FOREIGN KEY(workspace_id)
                                        REFERENCES workspaces (id)
                                        ON DELETE CASCADE,
                                    FOREIGN KEY(session_id)
                                        REFERENCES sessions (id)
                                        ON DELETE SET NULL
                                )
                                """
                            )
                            target_columns = [
                                "id",
                                "workspace_id",
                                "session_id",
                                "scope",
                                "scope_id",
                                "type",
                                "content",
                                "source",
                                "source_run_id",
                                "evidence_refs",
                                "status",
                                "backend_id",
                                "confidence",
                                "applicable_conditions",
                                "embedding_fingerprint",
                                "version",
                                "last_accessed_at",
                                "expires_at",
                                "embedding",
                                "created_at",
                                "updated_at",
                            ]
                            copied = [
                                column
                                for column in target_columns
                                if column in old_columns
                            ]
                            columns_sql = ", ".join(copied)
                            db.execute(
                                f"INSERT INTO memories ({columns_sql}) "
                                f"SELECT {columns_sql} FROM memories_legacy"
                            )
                            db.execute("DROP TABLE memories_legacy")
                            db.execute(
                                "CREATE INDEX idx_memories_workspace_status "
                                "ON memories(workspace_id, status, updated_at)"
                            )
                            db.execute(
                                "CREATE INDEX idx_memories_scope_status "
                                "ON memories(workspace_id, scope, status)"
                            )
                            db.execute(
                                "CREATE INDEX idx_memories_user_scope_status "
                                "ON memories(scope_id, status, updated_at)"
                            )
                            if db.execute("PRAGMA foreign_key_check").fetchone():
                                raise RuntimeError(
                                    "Foreign key check failed during memory migration"
                                )
                            db.commit()
                        except Exception:
                            db.rollback()
                            raise
                        finally:
                            db.execute("PRAGMA foreign_keys=ON")

                snapshot_columns = db.execute(
                    "PRAGMA table_info(context_snapshots)"
                ).fetchall()
                if snapshot_columns:
                    existing = {column[1] for column in snapshot_columns}
                    additions = {
                        "summary": "TEXT",
                        "source_message_count": "INTEGER NOT NULL DEFAULT 0",
                        "first_kept_message_index": "INTEGER",
                        "previous_snapshot_id": "VARCHAR",
                        "tokens_before": "INTEGER",
                        "tokens_after": "INTEGER",
                        "model_id": "VARCHAR",
                        "schema_version": "INTEGER NOT NULL DEFAULT 1",
                    }
                    for name, column_type in additions.items():
                        if name not in existing:
                            db.execute(
                                f"ALTER TABLE context_snapshots ADD COLUMN {name} {column_type}"
                            )
                    db.commit()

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
