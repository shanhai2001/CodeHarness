# CodeHarness

An AI-powered coding agent with tool execution, checkpoint recovery, and workspace safety.

## Features

- **Multi-turn Agent Loop** - Execute complex coding tasks with LLM-driven tool calls
- **Safe Workspace** - Path validation, version checking, and permission control
- **Checkpoint Recovery** - Resume interrupted tasks from exact state
- **Rich CLI** - Stream model responses and interactive prompts

## Installation

```bash
pip install -e ".[dev]"
```

## Quick Start

```bash
# Start a new coding session
codeharness start "refactor the auth module"

# Resume an interrupted session
codeharness resume <run_id>

# List sessions
codeharness list
```

## Architecture

CodeHarness follows a five-layer architecture:

```
Interaction Layer (CLI/API)      - User interaction
Agent Layer (Runtime)            - Execution loop
Context Layer (Builder)          - Context construction
Workspace Layer (Tools/Files)    - Tool execution
Infrastructure (DB/Events)       - Persistence
```

## Development

```bash
# Run tests
pytest

# Type checking
mypy src

# Code formatting
black src tests
ruff check src tests
```

## Documentation

See `docs/V2/` for detailed architecture and design documentation.

## License

TBD
