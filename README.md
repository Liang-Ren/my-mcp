# mcp-local-context

Minimal Python MCP server that exposes a local folder as **read-only context** to an MCP host (e.g. Claude Desktop). You can ask the LLM questions about files in that folder via MCP tools.

## 1. MCP architecture in this project

- **Server implementation**: Python + `mcp[cli]` SDK + `FastMCP`.
- **Transport**: `stdio` (Model Context Protocol standard for local servers).
- **MCP server id**: `local-files` (see `server.py`).
- **Tools exposed** (MCP concepts):
  - `list_dir(path, max_items)` – list files/directories under an allowed path.
  - `read_file(path, max_bytes)` – read a text file with a size limit.
  - `search_in_files(query, path, regex, case_sensitive, max_hits)` – search within text files under a directory tree.
- **Security boundary**: all tools are restricted to `ALLOW_DIR` (configured via the `MCP_ALLOW_DIR` environment variable).

The LLM never accesses the file system directly. Instead, it uses these **MCP tools** as capability interfaces to “view files / search / then answer you” based on the retrieved content.

## 2. Install & run locally

Requirements: Python 3.10+.

```bash
cd mcp-local-context
python -m venv .venv
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1
# macOS/Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

Then choose a local directory to act as the context sandbox, for example:

```bash
# Windows PowerShell example:
$env:MCP_ALLOW_DIR = "C:/Users/you/Documents/mcp-sandbox"
$env:MCP_MAX_BYTES = "200000"  # Optional, default is 200 KB

python -u server.py
```

> Important: do not use `print()` for logging in `server.py`, as this will corrupt the MCP JSON‑RPC communication over stdout. For debugging, use logging to stderr or to a file instead.

## 3. Connect from an MCP host (Claude Desktop example)

In the Claude Desktop configuration file, declare this local MCP server (see the official documentation for the exact path):

```json
{
  "mcpServers": {
    "local-files": {
      "command": "python",
      "args": ["-u", "C:/ABSOLUTE/PATH/TO/mcp-local-context/server.py"],
      "env": {
        "MCP_ALLOW_DIR": "C:/ABSOLUTE/PATH/TO/mcp-sandbox",
        "MCP_MAX_BYTES": "200000"
      }
    }
  }
}
```

Key points:
- `command` + `args` define how the host starts this MCP server over `stdio`.
- `env` defines the **security boundary**: the model can only access `MCP_ALLOW_DIR` and its subdirectories.

After restarting Claude Desktop, you will see an MCP server named `local-files` in the tools list, with the `list_dir`, `read_file`, and `search_in_files` tools.

## 4. How to “ask about the local folder”

Assume `MCP_ALLOW_DIR = C:/Users/you/Documents/mcp-sandbox`, and the directory contains:

```text
mcp-sandbox/
  notes.md
  logs/
    app.log
  code/
    main.py
```

You can query it from the host in natural language, for example:

- “List all files and folders in the sandbox root.”
  → Triggers `list_dir(".")`.
- “Read notes.md and summarize the key points.”
  → Triggers `read_file("notes.md")`; the LLM then summarizes the content.
- “Search for all code lines containing TODO in the entire sandbox.”
  → Triggers `search_in_files("TODO", path=".")`, and the LLM aggregates the results.

You do not need to call tools manually. Just chat with the LLM; the host will invoke MCP tools as needed.

## 5. Mapping back to MCP concepts

- **Server**: `FastMCP("local-files")` in `server.py` is a standard MCP server instance.
- **Tools**: Python functions decorated with `@mcp.tool()` are MCP tools; the host calls them via JSON‑RPC.
- **Capabilities / Context**: The local file system contents are exposed through these tools and become one of the LLM’s context sources.
- **Transport**: `mcp.run(transport="stdio")` configures standard I/O as the transport layer; the host manages the server process lifecycle.

This project intentionally stays **read‑only with a small tool set**, so you can clearly understand how MCP works end‑to‑end. On top of this, you can later add more “product-like” capabilities such as write operations, resources, and audit logging.
