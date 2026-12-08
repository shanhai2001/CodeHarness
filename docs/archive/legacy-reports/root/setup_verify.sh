#!/usr/bin/env bash
# Setup and verification script for CodeHarness

set -e

echo "=================================="
echo "CodeHarness Setup & Verification"
echo "=================================="
echo ""

# Check Python version
echo "1. Checking Python version..."
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
MAJOR=$(echo $PYTHON_VERSION | cut -d. -f1)
MINOR=$(echo $PYTHON_VERSION | cut -d. -f2)

if [ "$MAJOR" -lt 3 ] || { [ "$MAJOR" -eq 3 ] && [ "$MINOR" -lt 11 ]; }; then
    echo "   ❌ Python 3.11+ required (found $PYTHON_VERSION)"
    exit 1
fi
echo "   ✓ Python $PYTHON_VERSION"

# Install dependencies
echo ""
echo "2. Installing CodeHarness..."
pip install -e ".[dev]" > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "   ✓ Installation successful"
else
    echo "   ❌ Installation failed"
    exit 1
fi

# Check CLI
echo ""
echo "3. Checking CLI..."
if codeharness --version > /dev/null 2>&1; then
    VERSION=$(codeharness --version)
    echo "   ✓ $VERSION"
else
    echo "   ❌ CLI not working"
    exit 1
fi

# Run tests
echo ""
echo "4. Running tests..."
TEST_OUTPUT=$(pytest -q 2>&1 | tail -1)
if echo "$TEST_OUTPUT" | grep -q "passed"; then
    echo "   ✓ $TEST_OUTPUT"
else
    echo "   ❌ Tests failed"
    echo "   $TEST_OUTPUT"
    exit 1
fi

# Run demo
echo ""
echo "5. Running demo..."
if python examples/demo.py > /dev/null 2>&1; then
    echo "   ✓ Demo completed successfully"
else
    echo "   ❌ Demo failed"
    exit 1
fi

# Check for API key
echo ""
echo "6. Checking OpenAI API key..."
if [ -z "$OPENAI_API_KEY" ]; then
    echo "   ⚠️  OPENAI_API_KEY not set"
    echo ""
    echo "   To use CodeHarness with real AI models:"
    echo "   export OPENAI_API_KEY=your-api-key"
else
    KEY_PREVIEW="${OPENAI_API_KEY:0:10}...${OPENAI_API_KEY: -4}"
    echo "   ✓ API key set: $KEY_PREVIEW"
    echo ""
    echo "   You can now run:"
    echo "   codeharness start \"your task\""
fi

echo ""
echo "=================================="
echo "✅ Setup Complete!"
echo "=================================="
echo ""
echo "Next steps:"
echo "1. Set your API key (if not done):"
echo "   export OPENAI_API_KEY=your-key"
echo ""
echo "2. Navigate to a project:"
echo "   cd /path/to/your/project"
echo ""
echo "3. Run CodeHarness:"
echo "   codeharness start \"What does this project do?\""
echo ""
echo "For more examples, see QUICKSTART.md"
