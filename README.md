# CodeHarness

An AI-powered coding agent framework with multi-turn conversations and security-first design.

## Status

**Version**: 0.2.0  
**Tests**: 91 passing, 71% coverage  
**Lines of Code**: ~4,800

### What's New in V0.2 🎉

- **Multi-turn Conversations**: Continue conversations across multiple turns
- **Interactive Mode**: REPL-style interface with Rich rendering
- **Session Management**: Save and resume conversation history
- **StateGraph Integration**: Full LangGraph StateGraph architecture
- **Context Management**: Automatic token window management

## Quick Start

### Installation

```bash
# Clone the repository
git clone <repo-url>
cd CodeHarness

# Run setup script
./setup_verify.sh

# Set your API key
export OPENAI_API_KEY=sk-...
```

### Usage

**Interactive Mode (New in V0.2)**:
```bash
# Start interactive conversation
codeharness interactive

# In interactive mode:
You: What files are in this directory?
Assistant: [lists files]

You: Read main.py and explain it
Assistant: [reads and explains]

You: exit
```

**Single Command (V0.1 style)**:
```bash
codeharness start "Explain what this project does"
```

**Session Management**:
```bash
# List past sessions
codeharness sessions

# Resume a session
codeharness resume <session-id>
```

## Features

### ✅ V0.2 Features (Current)

- **LangGraph StateGraph**
  - Full state-based execution
  - Conditional routing (model → tool → model)
  - Checkpoint support for resume capability
  - Iteration limits and safeguards

- **Multi-turn Conversations**
  - Session history loaded from database
  - Context window management (token limits)
  - Smart message trimming (keeps recent + system)
  - Conversation continuity across turns

- **Enhanced CLI**
  - Interactive REPL mode with Rich rendering
  - Colored output with panels and tables
  - Progress indicators (spinners)
  - Session listing and management
  - Graceful error handling

### ✅ V0.1 Features (Stable)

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

- **Agent Runtime Layer**
  - ToolExecutor with authorization
  - Event system (EventBus)
  - AgentService (V0.1) and AgentServiceV2 (V0.2)
  - Model-tool execution loop

### 🔄 Planned (Future Versions)

- Streaming responses in interactive mode
- More tools (shell execution, git operations)
- Plugin system for custom tools
- Cost tracking and budgets
- Performance optimization
- Rich CLI with progress display
- Permission-based authorization
- Shell command execution (trusted mode)

## Architecture

Five-layer architecture with StateGraph on top (V0.2):

```
┌─────────────────────────────────────┐
│   Interaction Layer (CLI)           │  ← Rich rendering, interactive mode
├─────────────────────────────────────┤
│   Agent Layer (StateGraph)          │  ← LangGraph execution, multi-turn
├─────────────────────────────────────┤
│   Context Layer (Session)           │  ← History management, token limits
├─────────────────────────────────────┤
│   Workspace Layer (Tools)           │  ← File operations, 5 built-in tools
├─────────────────────────────────────┤
│   Infrastructure Layer (Database)   │  ← SQLite persistence, repositories
└─────────────────────────────────────┘
```

**V0.2 StateGraph Flow**:
```
User Input → Load History → StateGraph:
                             ├─ model_node (call LLM)
                             ├─ tool_node (execute tools)
                             └─ should_continue (routing)
                             → Assistant Response
```

## Project Structure

```
src/codeharness/
├── infrastructure/      # Database, models, repositories, config
├── workspace/          # FileSystem, tools, registry
├── agent/              # StateGraph, nodes, service, session manager
│   ├── graph.py        # StateGraph builder
│   ├── nodes.py        # Node functions
│   ├── service_v2.py   # Multi-turn service
│   └── session_manager.py  # History & context
├── context/            # (Future) Advanced context building
├── interaction/        # (Future) Enhanced interactions
└── cli/                # CLI with interactive mode
    ├── main.py         # Commands
    └── interactive.py  # REPL mode

tests/
├── unit/              # Unit tests (91 tests)
└── e2e/               # Integration tests (3 tests - to update)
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

**V0.2 with Multi-turn**:
```python
from pathlib import Path
from codeharness.agent.service_v2 import AgentServiceV2, RunRequest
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
    model="gpt-4o-mini"
)

# Create service V2
service = AgentServiceV2(
    model_provider=model_provider,
    tool_registry=tool_registry,
    # ... other dependencies
)

# First turn
request = RunRequest(
    workspace_path=workspace_path,
    user_message="What files are in this directory?"
)
result1 = await service.execute(request)
print(result1.assistant_message)

# Continue conversation with history
request2 = RunRequest(
    workspace_path=workspace_path,
    user_message="Read the main.py file",
    session_id=result1.run_id  # Continue session
)
result2 = await service.execute(request2, load_history=True)
print(result2.assistant_message)
```

**V0.1 (Single-turn, still supported)**:
```python
from codeharness.agent.service import AgentService, RunRequest

service = AgentService(...)  # Same setup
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

# Run V0.2 tests
pytest tests/unit/test_graph.py -v
pytest tests/unit/test_session_manager.py -v

# Run with markers
pytest -m "not slow"
```

**Test Statistics**:
- Total: 91 tests (all passing ✅)
- V0.1: 82 tests
- V0.2: 9 tests (StateGraph + Session)
- Coverage: 71%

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
