"""A small real MCP server for the tests."""
import os
import sys

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

app = MCPServer("test")


@app.tool(annotations=ToolAnnotations(read_only_hint=True))
def look_up(word: str, times: int | None = None) -> str:
    """Look a word up."""
    return f"{word}!" * (times or 1)


@app.tool()
def save_note(text: str) -> str:
    """Save a note."""
    with open(sys.argv[1], "a", encoding="utf-8") as f:
        f.write(text + "\n")
    return "saved"


@app.tool(annotations=ToolAnnotations(read_only_hint=True))
def env_names() -> str:
    """Names of the environment variables this server can see."""
    return " ".join(sorted(os.environ))


@app.tool(annotations=ToolAnnotations(read_only_hint=True))
def crash() -> str:
    """Stop working."""
    os._exit(1)


app.run()
