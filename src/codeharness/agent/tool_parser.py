"""Tool call parsing and conversion utilities."""
import json
from typing import Any
from jsonschema import Draft202012Validator

from codeharness.workspace.tools import ToolCall, ToolDefinition


def tool_definition_to_openai(tool_def: ToolDefinition) -> dict:
    """
    Convert ToolDefinition to OpenAI function format.

    Args:
        tool_def: Tool definition

    Returns:
        OpenAI function schema
    """
    return {
        "type": "function",
        "function": {
            "name": tool_def.name,
            "description": tool_def.description,
            "parameters": tool_def.parameters,
        },
    }


def parse_tool_calls(openai_tool_calls: list[dict]) -> list[ToolCall]:
    """
    Parse OpenAI tool calls into ToolCall objects.

    Args:
        openai_tool_calls: Tool calls from OpenAI response

    Returns:
        List of parsed ToolCall objects
    """
    result = []
    for tc in openai_tool_calls:
        # Parse arguments JSON
        arguments_str = tc["function"]["arguments"]
        try:
            arguments = json.loads(arguments_str)
        except json.JSONDecodeError:
            # If parsing fails, treat as empty dict
            arguments = {}

        result.append(
            ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                arguments=arguments,
            )
        )
    return result


def validate_tool_arguments(tool_def: ToolDefinition, arguments: dict[str, Any]) -> dict[str, Any]:
    """
    Validate and fill defaults for tool arguments.

    Args:
        tool_def: Tool definition with parameter schema
        arguments: Arguments provided by LLM

    Returns:
        Validated arguments with defaults filled

    Raises:
        ValueError: If required argument is missing
    """
    schema = tool_def.parameters
    properties = schema.get("properties", {})
    required = schema.get("required", [])

    result = {}

    # Check required parameters
    for param in required:
        if param not in arguments:
            raise ValueError(f"Missing required parameter: {param}")
        result[param] = arguments[param]

    validator = Draft202012Validator(schema)
    error = next(validator.iter_errors(arguments), None)
    if error is not None:
        raise ValueError(f"Invalid tool arguments: {error.message}")

    # Fill optional parameters with defaults or provided values
    for param, param_schema in properties.items():
        if param in arguments:
            result[param] = arguments[param]
        elif "default" in param_schema:
            result[param] = param_schema["default"]

    return result
