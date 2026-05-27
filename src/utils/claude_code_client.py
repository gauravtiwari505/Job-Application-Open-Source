"""Claude Code CLI wrapper - routes prompts through local Claude Code instead of API."""
import json
import logging
import os
import subprocess
from typing import Optional

logger = logging.getLogger(__name__)


def extract_json_from_response(text: str) -> dict:
    """Extract JSON object from response that may contain extra text."""
    import re

    text = text.strip()

    # Strip markdown code fences
    if "```json" in text:
        text = text.split("```json", 1)[1]
        if "```" in text:
            text = text.split("```", 1)[0]
    elif "```" in text:
        text = text.split("```", 1)[1]
        if "```" in text:
            text = text.split("```", 1)[0]

    text = text.strip()

    # Find JSON object boundaries
    start = text.find("{")
    if start == -1:
        raise ValueError("No JSON object found in response")

    # Find matching closing brace
    depth = 0
    end = start
    in_string = False
    escape_next = False

    for i, char in enumerate(text[start:], start):
        if escape_next:
            escape_next = False
            continue
        if char == "\\":
            escape_next = True
            continue
        if char == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break

    json_str = text[start:end]

    # Try parsing, with fallback fixes for common issues
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        # Try fixing common issues: unescaped newlines in strings
        fixed = re.sub(r'(?<!\\)\n', '\\n', json_str)
        fixed = re.sub(r'(?<!\\)\r', '\\r', fixed)
        fixed = re.sub(r'(?<!\\)\t', '\\t', fixed)
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            # Last resort: try to extract fields manually via regex
            logger.warning(f"JSON parse failed, attempting regex extraction: {e}")
            result = {}
            for field in ["title", "company", "location", "date_posted"]:
                match = re.search(rf'"{field}"\s*:\s*"([^"]*)"', json_str)
                if match:
                    result[field] = match.group(1)
            # For description, capture everything between quotes (may contain escaped quotes)
            desc_match = re.search(r'"description"\s*:\s*"((?:[^"\\]|\\.)*)"', json_str, re.DOTALL)
            if desc_match:
                result["description"] = desc_match.group(1).replace("\\n", "\n").replace('\\"', '"')
            if result:
                return result
            raise ValueError(f"Failed to parse JSON: {e}")


def query_claude_code(prompt: str, max_tokens: int = 4096) -> str:
    """Send a prompt to Claude Code CLI and return the response text.

    This uses the local Claude Code installation instead of the Anthropic API,
    leveraging your existing Claude Code subscription.
    """
    # Remove CLAUDECODE env var to allow nested sessions
    env = os.environ.copy()
    env.pop("CLAUDECODE", None)

    try:
        result = subprocess.run(
            [
                "claude",
                "-p", prompt,
                "--output-format", "json",
                "--max-turns", "1",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )

        if result.returncode != 0:
            logger.error(f"Claude Code CLI failed: {result.stderr}")
            raise RuntimeError(f"Claude Code CLI error: {result.stderr}")

        output = json.loads(result.stdout)

        if output.get("is_error"):
            raise RuntimeError(f"Claude Code error: {output.get('result', 'Unknown error')}")

        return output.get("result", "")

    except subprocess.TimeoutExpired:
        logger.error("Claude Code CLI timed out")
        raise RuntimeError("Claude Code request timed out")
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude Code output: {e}")
        logger.debug(f"Raw output: {result.stdout}")
        raise RuntimeError(f"Failed to parse Claude Code response: {e}")
    except FileNotFoundError:
        raise RuntimeError("Claude Code CLI not found. Make sure 'claude' is in your PATH.")
