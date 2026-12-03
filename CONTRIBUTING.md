# Contributing to CodeHarness

Thank you for your interest in contributing to CodeHarness!

## Getting Started

### Setup Development Environment

```bash
# Clone the repository
git clone <repo-url>
cd CodeHarness

# Run setup script
./setup_verify.sh

# This will:
# - Check Python version (3.11+ required)
# - Install dependencies
# - Run tests
# - Verify installation
```

### Project Structure

```
src/codeharness/
├── infrastructure/      # Database, models, repositories
├── workspace/          # File operations and tools
├── agent/              # Model integration and execution
├── context/            # (Future) Context management
├── interaction/        # (Future) CLI rendering
└── cli/                # Command-line interface

tests/
├── unit/              # Unit tests
└── e2e/               # Integration tests

examples/
├── demo.py            # Demo without API key
└── integration_test.py # Test with real API
```

## Development Workflow

### Running Tests

```bash
# All tests
pytest

# With coverage
pytest --cov=src --cov-report=html

# Specific test file
pytest tests/unit/test_filesystem.py -v

# Watch mode (requires pytest-watch)
ptw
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

### Running the Demo

```bash
# Demo without API key
python examples/demo.py

# Integration test with real API (requires OPENAI_API_KEY)
export OPENAI_API_KEY=your-key
python examples/integration_test.py
```

## Making Changes

### 1. Create a Branch

```bash
git checkout -b feature/your-feature-name
# or
git checkout -b fix/bug-description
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
pytest

# Run demo
python examples/demo.py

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

```bash
git push origin feature/your-feature-name
# Then create a Pull Request on GitHub
```

## Areas for Contribution

### High Priority

1. **Full LangGraph Integration**
   - Implement StateGraph
   - Add checkpoint/resume
   - Multi-turn conversations

2. **CLI Improvements**
   - Rich rendering
   - Progress bars
   - Interactive mode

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
   - Shell command execution
   - Git operations
   - File watching

### Good First Issues

7. **Documentation**
   - More examples
   - Architecture diagrams
   - Tutorial videos

8. **Testing**
   - Increase coverage
   - More edge cases
   - Performance tests

9. **Developer Experience**
   - Better error messages
   - Logging improvements
   - Debug mode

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
