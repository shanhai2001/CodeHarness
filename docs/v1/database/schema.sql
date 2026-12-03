-- V0.1 应用库；由迁移器在单个事务中执行，框架 checkpoint 不在此库。
PRAGMA foreign_keys = ON;
CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE workspaces(
 id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, root_path TEXT NOT NULL UNIQUE,
 backend_type TEXT NOT NULL DEFAULT 'local', created_at TEXT NOT NULL, archived_at TEXT
);
CREATE TABLE agent_definitions(
 id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), name TEXT NOT NULL,
 config_json TEXT NOT NULL CHECK(json_valid(config_json)), created_at TEXT NOT NULL,
 PRIMARY KEY(id,revision)
);
CREATE TABLE sessions(
 id TEXT PRIMARY KEY NOT NULL, workspace_id TEXT NOT NULL REFERENCES workspaces(id),
 definition_id TEXT NOT NULL, definition_revision INTEGER NOT NULL, agent_id TEXT NOT NULL,
 thread_id TEXT NOT NULL UNIQUE, title TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 archived_at TEXT, FOREIGN KEY(definition_id,definition_revision) REFERENCES agent_definitions(id,revision)
);
CREATE INDEX ix_sessions_workspace ON sessions(workspace_id,updated_at DESC);
CREATE TABLE runs(
 id TEXT PRIMARY KEY NOT NULL, session_id TEXT NOT NULL REFERENCES sessions(id),
 parent_run_id TEXT REFERENCES runs(id), client_request_id TEXT NOT NULL, request_hash TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('CREATED','RUNNING','WAITING_USER','COMPLETED','FAILED','CANCELLED')),
 input_json TEXT NOT NULL CHECK(json_valid(input_json)), config_json TEXT NOT NULL CHECK(json_valid(config_json)),
 model_id TEXT NOT NULL, input_tokens INTEGER NOT NULL DEFAULT 0 CHECK(input_tokens>=0),
 output_tokens INTEGER NOT NULL DEFAULT 0 CHECK(output_tokens>=0),
 lease_owner TEXT, lease_until TEXT, lease_epoch INTEGER NOT NULL DEFAULT 0,
 next_sequence INTEGER NOT NULL DEFAULT 1 CHECK(next_sequence>0),
 error_code TEXT, error_message TEXT, created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT,
 UNIQUE(session_id,client_request_id),
 CHECK((lease_owner IS NULL)=(lease_until IS NULL)),
 CHECK((status IN ('COMPLETED','FAILED','CANCELLED'))=(completed_at IS NOT NULL))
);
CREATE UNIQUE INDEX ux_runs_active ON runs(session_id) WHERE status IN ('CREATED','RUNNING','WAITING_USER');
CREATE INDEX ix_runs_session ON runs(session_id,created_at DESC);
CREATE INDEX ix_runs_lease ON runs(status,lease_until);
CREATE TABLE messages(
 id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id), ordinal INTEGER NOT NULL CHECK(ordinal>=0),
 role TEXT NOT NULL CHECK(role IN ('system','user','assistant','tool')),
 content_json TEXT NOT NULL CHECK(json_valid(content_json)), created_at TEXT NOT NULL,
 UNIQUE(run_id,ordinal)
);
CREATE TABLE tool_executions(
 id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id), tool_call_id TEXT NOT NULL,
 tool_name TEXT NOT NULL, tool_version TEXT NOT NULL, arguments_hash TEXT NOT NULL,
 arguments_json TEXT NOT NULL CHECK(json_valid(arguments_json)),
 status TEXT NOT NULL CHECK(status IN ('PREPARED','RUNNING','SUCCEEDED','FAILED','UNKNOWN')),
 result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),
 created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT,
 UNIQUE(run_id,tool_call_id),
 CHECK(status!='SUCCEEDED' OR result_json IS NOT NULL)
);
CREATE INDEX ix_tools_status ON tool_executions(run_id,status);
CREATE TABLE interactions(
 id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id),
 tool_call_id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('single','multi','text','approval')),
 status TEXT NOT NULL CHECK(status IN ('PENDING','ANSWERED','CANCELLED')),
 question_json TEXT NOT NULL CHECK(json_valid(question_json)),
 answer_json TEXT CHECK(answer_json IS NULL OR json_valid(answer_json)),
 authorization_hash TEXT, client_request_id TEXT, answer_hash TEXT, created_at TEXT NOT NULL, answered_at TEXT,
 UNIQUE(run_id,client_request_id),
 CHECK(status!='ANSWERED' OR (answer_json IS NOT NULL AND answered_at IS NOT NULL AND client_request_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_interaction_pending ON interactions(run_id) WHERE status='PENDING';
CREATE INDEX ix_interaction_run ON interactions(run_id,created_at);
CREATE TABLE events(
 id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id), sequence INTEGER NOT NULL CHECK(sequence>0),
 version TEXT NOT NULL, type TEXT NOT NULL, payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
 created_at TEXT NOT NULL, UNIQUE(run_id,sequence)
);
CREATE UNIQUE INDEX ux_event_terminal ON events(run_id) WHERE type IN ('run.completed','run.failed','run.cancelled');
CREATE TABLE artifacts(
 id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id), relative_path TEXT NOT NULL UNIQUE,
 media_type TEXT NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes>=0), sha256 TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX ix_artifacts_run ON artifacts(run_id);
INSERT INTO schema_migrations VALUES(1,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
