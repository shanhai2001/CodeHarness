# CodeHarness Quick Start Guide

## Installation

```bash
# Clone the repository
cd /path/to/CodeHarness

# Install in development mode
pip install -e ".[dev]"

# Set up your OpenAI API key
export OPENAI_API_KEY=your-api-key-here
```

## Basic Usage

### 1. Simple File Reading

```bash
# Navigate to your project
cd /path/to/your/project

# Ask CodeHarness to read a file
codeharness start "Read the README.md file"
```

**What happens:**
- CodeHarness analyzes your request
- Calls the `read_file` tool
- Shows you the file content with line numbers

### 2. File Analysis

```bash
codeharness start "What files are in this directory?"
```

**What happens:**
- Uses the `list_files` tool
- Shows directory structure
- Returns a summary

### 3. Search in Files

```bash
codeharness start "Search for the word 'TODO' in all files"
```

**What happens:**
- Uses the `grep` tool
- Recursively searches all files
- Returns matching lines with file paths

### 4. Specify Workspace

```bash
# Work on a specific directory
codeharness start --workspace /path/to/project "List all Python files"
```

## Example Session

```bash
$ cd ~/my_project
$ codeharness start "Read the main.py file and tell me what it does"

🚀 CodeHarness v0.1.0-alpha
📁 Workspace: /Users/you/my_project
🤖 Model: gpt-4o
💬 Prompt: Read the main.py file and tell me what it does

🧠 Calling model...
🔧 Calling 1 tools...
   → read_file({'path': 'main.py'})
   ✓ Success

💭 This file is a Flask web application that provides a simple REST API...

✅ Done!

📝 Response: This file is a Flask web application...

🆔 Run ID: 7f3a9b2c-...
```

## Configuration

### Environment Variables

Create a `.env` file in your project:

```bash
# Model Configuration
CODEHARNESS_MODEL__API_KEY=your-api-key
CODEHARNESS_MODEL__MODEL=gpt-4o
CODEHARNESS_MODEL__TEMPERATURE=0.7

# Agent Configuration
CODEHARNESS_AGENT__MAX_ITERATIONS=50

# Logging
CODEHARNESS_LOGGING__LEVEL=INFO
```

Or set them directly:

```bash
export OPENAI_API_KEY=your-key
export CODEHARNESS_MODEL__MODEL=gpt-3.5-turbo
```

## Available Tools

CodeHarness automatically uses these tools when needed:

1. **read_file** - Read file content with line numbers
   - Supports offset and limit for large files
   - Returns SHA256 hash for version tracking

2. **write_file** - Create or modify files
   - Version checking to prevent conflicts
   - Atomic writes for safety

3. **edit_file** - Precise text replacement
   - Must match exactly once
   - Version-checked

4. **list_files** - List directory contents
   - Shows files and directories
   - File sizes included

5. **grep** - Search for text in files
   - Recursive search
   - Returns file paths and line numbers

## Tips

### Work with Multiple Files

```bash
codeharness start "Read all Python files in src/ and summarize the architecture"
```

### Specific Model

```bash
codeharness start --model gpt-3.5-turbo "Quick task here"
```

### Check What Changed

After CodeHarness makes changes:

```bash
git diff
```

## Troubleshooting

### "OPENAI_API_KEY not set"

```bash
export OPENAI_API_KEY=sk-...
```

### "Path outside workspace"

CodeHarness only accesses files within the workspace directory for security.

### "File already exists"

When creating files, CodeHarness checks if they already exist. Use version hashes to update.

## What's Working (v0.1.0-alpha)

✅ File reading and listing  
✅ Text search (grep)  
✅ Single-turn interactions  
✅ Tool execution tracking  
✅ OpenAI model integration  

## Coming Soon (v0.2)

🔄 Multi-turn conversations  
🔄 File editing and writing  
🔄 Interactive mode  
🔄 Session resumption  
🔄 Rich progress display  

## Example Use Cases

### Code Review
```bash
codeharness start "Review the auth.py file for security issues"
```

### Documentation
```bash
codeharness start "Read all files in src/ and create a README"
```

### Analysis
```bash
codeharness start "Find all TODOs in the codebase"
```

### Understanding
```bash
codeharness start "Explain how the database layer works"
```

## Safety Features

- ✅ **Path Validation**: Files must be within workspace
- ✅ **Symlink Protection**: External symlinks are blocked
- ✅ **Version Checking**: Prevents accidental overwrites
- ✅ **Read-Only by Default**: Safe exploration

## Need Help?

```bash
codeharness --help
codeharness start --help
```

## Feedback

This is an alpha release. Please report issues and suggestions!
