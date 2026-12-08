# Contributing to CodeHarness

Thank you for your interest in contributing to CodeHarness!

## Getting Started

### Setup Development Environment

```bash
# Clone the repository
git clone <repo-url>
cd CodeHarness

python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[api,dev]'
codeharness-api --host 127.0.0.1 --port 8888
```

### Project Structure

```
src/codeharness/
├── agent/              # Agent Runtime、模型与工具执行
├── api/                # FastAPI REST/SSE 服务
├── cli/                # 命令行入口
├── collaboration/      # 子 Agent 与 Worktree
├── context/            # 上下文与记忆
├── infrastructure/     # SQLite、配置与仓储
├── mcp/                # MCP 客户端与管理
├── observability/      # 本地 Trace 与监控
├── planner/            # DAG 规划
├── skills/             # Skill 发现与运行
└── workspace/          # 文件系统、路径验证与 Worktree

tests/
├── unit/
├── integration/
└── e2e/
```

## Development Workflow

### Running Tests

```bash
# Full test suite
CODEHARNESS_OBSERVABILITY__ENABLED=false pytest -q --no-cov

# With coverage
pytest --cov=src --cov-report=html

# Specific test file
pytest tests/unit/test_filesystem.py -v
```

### Code Quality

```bash
# Format code
black src tests

# Lint
ruff check src tests

# Type check
mypy src

# Run all checks
black src tests && ruff check src tests && mypy src
```

### Running the API

```bash
codeharness-api --host 127.0.0.1 --port 8888
curl http://127.0.0.1:8888/health
```

## Making Changes

### 1. Create a Branch

```bash
git switch -c feat/your-feature-name main
# or
git switch -c fix/bug-description main
```

### 2. Write Tests

We follow test-driven development:
- Write tests first
- Implement feature
- Ensure all tests pass

Target: >80% coverage

### 3. Implement Changes

Follow the existing code style:
- Type hints on all functions
- Docstrings for public APIs
- Clear variable names
- Single responsibility principle

### 4. Test Your Changes

```bash
# Run tests
CODEHARNESS_OBSERVABILITY__ENABLED=false pytest -q --no-cov

# Try the CLI
codeharness start "test your feature"
```

### 5. Commit

Use conventional commits:

```bash
git commit -m "feat(workspace): add new tool for X"
git commit -m "fix(agent): handle timeout errors"
git commit -m "docs: update README with examples"
git commit -m "test: add tests for Y"
```

Commit message format:
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation
- `test`: Tests
- `refactor`: Code refactoring
- `perf`: Performance improvement
- `chore`: Maintenance

### 6. Push and Create PR

推送和创建 PR 前必须获得仓库所有者授权。

```bash
git push origin feature/your-feature-name
# Then create a Pull Request on GitHub
```

## Areas for Contribution

### High Priority

1. **Agent Runtime Reliability**
   - Interrupt and recovery semantics
   - Durable tool execution
   - Cancellation and unknown-state handling

2. **CLI Improvements**
   - Event rendering
   - Approval UX
   - Session recovery

3. **Context Management**
   - System prompts
   - Token budgets
   - Message compression

### Medium Priority

4. **Permission System**
   - read-only mode
   - workspace-write mode
   - trusted mode with shell

5. **User Interaction**
   - ask_user tool
   - Interrupt handling
   - Approval workflows

6. **Tool Enhancements**
   - MCP interoperability
   - Skill lifecycle
   - Worktree isolation

### Good First Issues

7. **Documentation**
   - API and SSE examples
   - Architecture diagrams
   - Troubleshooting guides

8. **Testing**
   - Recovery edge cases
   - Contract regression tests
   - Cross-platform checks

9. **Developer Experience**
   - Better error messages
   - Structured logging
   - Local diagnostics

## Code Style Guidelines

### Python

- **PEP 8** compliant
- **Type hints** everywhere
- **Docstrings** for public APIs
- **Maximum line length**: 100 characters

Example:

```python
def process_file(path: str, mode: str = "read") -> dict[str, Any]:
    """
    Process a file with the given mode.
    
    Args:
        path: File path relative to workspace
        mode: Processing mode ("read" or "write")
        
    Returns:
        Dict with status and content
        
    Raises:
        SecurityError: If path is outside workspace
    """
    # Implementation
```

### Testing

- **Descriptive names**: `test_filesystem_validates_external_symlinks`
- **Arrange-Act-Assert** pattern
- **Mock external dependencies**
- **One assertion per test** (when possible)

Example:

```python
def test_read_file_validates_path(fs: FileSystem):
    """Test read_file rejects paths outside workspace."""
    # Arrange
    external_path = "../outside.txt"
    
    # Act
    result = fs.read_file(external_path)
    
    # Assert
    assert result["status"] == "error"
    assert "outside workspace" in result["error"].lower()
```

## Architecture Principles

1. **Layered Architecture**
   - Each layer depends only on layers below
   - Clear separation of concerns

2. **Security First**
   - Validate all user inputs
   - Check paths before operations
   - Version conflicts detection

3. **Testability**
   - Dependency injection
   - Protocol-based interfaces
   - Mockable components

4. **Async by Default**
   - Database operations
   - Model calls
   - File I/O (where beneficial)

## Questions?

- Open an issue for discussion
- Check existing issues first
- Be respectful and constructive

## License

By contributing, you agree that your contributions will be licensed under the same license as the project (MIT).

---

Thank you for contributing to CodeHarness! 🚀
