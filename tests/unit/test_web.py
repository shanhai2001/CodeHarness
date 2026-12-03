"""Tests for Web UI."""
import pytest
from pathlib import Path

from codeharness.web import (
    SIMPLE_UI_HTML,
    REACT_COMPONENTS,
    REACT_STRUCTURE,
    get_ui_html,
    save_ui_html,
)


def test_simple_ui_html_contains_title():
    """Test simple UI HTML contains title."""
    assert "CodeHarness" in SIMPLE_UI_HTML
    assert "AI Coding Assistant" in SIMPLE_UI_HTML


def test_simple_ui_html_contains_chat():
    """Test simple UI has chat interface."""
    assert "chat-container" in SIMPLE_UI_HTML
    assert "messages" in SIMPLE_UI_HTML
    assert "messageInput" in SIMPLE_UI_HTML


def test_simple_ui_html_contains_javascript():
    """Test simple UI has JavaScript."""
    assert "sendMessage" in SIMPLE_UI_HTML
    assert "addMessage" in SIMPLE_UI_HTML
    assert "API_BASE" in SIMPLE_UI_HTML


def test_simple_ui_contains_features():
    """Test simple UI lists features."""
    assert "Multi-turn Conversations" in SIMPLE_UI_HTML
    assert "Built-in Tools" in SIMPLE_UI_HTML
    assert "Extensible" in SIMPLE_UI_HTML
    assert "Multi-Agent" in SIMPLE_UI_HTML


def test_simple_ui_responsive_design():
    """Test simple UI has responsive design."""
    assert "viewport" in SIMPLE_UI_HTML
    assert "grid-template-columns" in SIMPLE_UI_HTML


def test_simple_ui_has_styling():
    """Test simple UI has CSS styling."""
    assert "<style>" in SIMPLE_UI_HTML
    assert "background:" in SIMPLE_UI_HTML
    assert "border-radius:" in SIMPLE_UI_HTML


def test_get_ui_html():
    """Test getting UI HTML."""
    html = get_ui_html()

    assert isinstance(html, str)
    assert len(html) > 1000
    assert "CodeHarness" in html


def test_save_ui_html(tmp_path):
    """Test saving UI HTML to file."""
    output_file = tmp_path / "test_ui.html"
    save_ui_html(str(output_file))

    assert output_file.exists()
    content = output_file.read_text()
    assert "CodeHarness" in content


def test_react_components_defined():
    """Test React component specifications."""
    assert isinstance(REACT_COMPONENTS, dict)
    assert len(REACT_COMPONENTS) > 0

    # Check key components
    assert "App" in REACT_COMPONENTS
    assert "ChatContainer" in REACT_COMPONENTS
    assert "MessageList" in REACT_COMPONENTS


def test_react_structure_defined():
    """Test React structure specification."""
    assert isinstance(REACT_STRUCTURE, str)
    assert "web/" in REACT_STRUCTURE
    assert "components/" in REACT_STRUCTURE
    assert "package.json" in REACT_STRUCTURE


def test_ui_has_status_indicator():
    """Test UI has status indicator."""
    assert "status-dot" in SIMPLE_UI_HTML
    assert "System Ready" in SIMPLE_UI_HTML


def test_ui_has_input_validation():
    """Test UI validates input."""
    assert "if (!message)" in SIMPLE_UI_HTML
    assert "trim()" in SIMPLE_UI_HTML


def test_ui_disables_button_during_send():
    """Test UI disables send button during operation."""
    assert "sendButton.disabled = true" in SIMPLE_UI_HTML
    assert "sendButton.disabled = false" in SIMPLE_UI_HTML


def test_ui_has_animation():
    """Test UI has CSS animation."""
    assert "@keyframes" in SIMPLE_UI_HTML
    assert "animation:" in SIMPLE_UI_HTML
