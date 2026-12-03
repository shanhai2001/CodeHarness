# CodeHarness

An AI-powered coding agent framework with security-first design.

## Status

**Version**: 0.1.0-alpha  
**Branch**: `feat/P1-01-bootstrap`  
**Tests**: 82 passing, 83% coverage  
**Lines of Code**: 2651

## Features

### ✅ Implemented (MVP)

- **Infrastructure Layer**
  - SQLite database with SQLAlchemy 2.x (async)
  - 8 tables: workspaces, sessions, runs, messages, tool_executions, interactions, events, checkpoints
  - 4 repositories: Workspace, Session, Run, ToolExecution
  - Configuration management with Pydantic Settings

- **Workspace & Tools Layer**
  - FileSystem with security checks (path validation, symlink detection)
  - Version checking via SHA256 hashes
  - 5 built-in tools:
    - `read_file` - Read files with line numbers and pagination
    - `write_file` - Create/overwrite files with version checking
    - `edit_file` - Precise text replacement
    - `list_files` - Directory listing
    - `grep` - Recursive text search
  - Tool registry system

- **Model Adapter Layer**
  - ModelProvider protocol for LLM abstraction
  - OpenAI provider implementation (AsyncOpenAI)
  - Tool call parsing and validation
  - Streaming support

- **Agent Runtime Layer (Simplified)**
  - ToolExecutor with authorization
  - Event system (EventBus)
  - AgentService for execution coordination
  - Basic model-tool execution loop

### 🔄 Planned (Future Versions)

- Full LangGraph StateGraph integration
- Multi-turn conversations
- User interaction (Interrupt nodes)
- Context management and token budgets
- Rich CLI with progress display
- Permission-based authorization
- Shell command execution (trusted mode)

## Architecture

Five-layer architecture:

```
┌─────────────────────────────────────┐
│   Interaction Layer (CLI)           │  ← User interface
├─────────────────────────────────────┤
│   Agent Layer (Runtime)             │  ← Execution loop
├─────────────────────────────────────┤
│   Context Layer                     │  ← Prompt building
├─────────────────────────────────────┤
│   Workspace Layer (Tools)           │  ← File operations
├─────────────────────────────────────┤
│   Infrastructure Layer (Database)   │  ← Persistence
└─────────────────────────────────────┘
```

## Project Structure

```
src/codeharness/
├── infrastructure/      # Database, models, repositories, config
├── workspace/          # FileSystem, tools, registry
├── agent/              # Model provider, executor, events, service
├── context/            # (Future) Context building
├── interaction/        # (Future) CLI rendering
└── cli/                # Basic CLI entry point

tests/
├── unit/              # Unit tests (79 tests)
└── e2e/               # Integration tests (3 tests)
```

## Installation

```bash
# Clone repository
git clone <repo-url>
cd CodeHarness

# Install in development mode
pip install -e ".[dev]"
```

## Usage

### Basic CLI

```bash
# Start a new session
codeharness start "Read the README file"

# Resume a session
codeharness resume <run_id>

# List sessions
codeharness list

# Configuration
codeharness config
```

### Programmatic API

```python
from pathlib import Path
from codeharness.agent.service import AgentService, RunRequest
from codeharness.agent.openai_provider import OpenAIProvider
from codeharness.workspace.filesystem import FileSystem
from codeharness.workspace.builtin_tools import create_builtin_tools
from codeharness.workspace.tools import ToolRegistry

# Setup
workspace_path = Path("./my_project")
fs = FileSystem(workspace_path)

tool_registry = ToolRegistry()
for tool in create_builtin_tools(fs):
    tool_registry.register(tool)

model_provider = OpenAIProvider(
    api_key="your-api-key",
    model="gpt-4o"
)

# Create service (simplified example)
service = AgentService(
    model_provider=model_provider,
    tool_registry=tool_registry,
    # ... other dependencies
)

# Execute
request = RunRequest(
    workspace_path=workspace_path,
    user_message="Read and summarize the main.py file"
)

result = await service.execute(request)
print(result.assistant_message)
```

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=html

# Run specific test suite
pytest tests/unit/test_filesystem.py -v
pytest tests/e2e/test_integration.py -v

# Run with markers
pytest -m "not slow"
```

## Development

### Code Quality

```bash
# Format code
black src tests

# Lint
ruff check src tests

# Type check
mypy src
```

### Database

The system uses SQLite with async support:

- `app.db` - Application data (sessions, runs, messages, tools)
- `checkpoints.db` - LangGraph state (future)

Location: `~/.codeharness/workspaces/<workspace_id>/`

## Security Features

- **Path Validation**: All file operations validated within workspace root
- **Symlink Protection**: External symlinks rejected
- **Version Checking**: Hash-based conflict detection prevents data loss
- **Permission Modes**: read-only, workspace-write, trusted (future)
- **Tool Authorization**: Authorization checks before execution

## Configuration

Configuration via environment variables (`.env` file):

```bash
# Model Configuration
CODEHARNESS_MODEL__API_KEY=your-api-key
CODEHARNESS_MODEL__BASE_URL=https://api.openai.com/v1
CODEHARNESS_MODEL__MODEL=gpt-4o
CODEHARNESS_MODEL__TEMPERATURE=0.7

# Agent Configuration
CODEHARNESS_AGENT__MAX_ITERATIONS=50
CODEHARNESS_AGENT__MAX_TOOL_CONCURRENCY=1

# Logging
CODEHARNESS_LOGGING__LEVEL=INFO
```

## Documentation

See `docs/V2/` for detailed architecture and design documentation.

## Contributing

This is a personal project in active development. Feedback and suggestions welcome!

## License

MIT License

## Credits

Developed with assistance from Claude (Anthropic).

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
