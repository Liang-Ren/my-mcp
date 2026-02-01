from __future__ import annotations

"""
Minimal MCP server exposing local files to an MCP host (e.g. Claude Desktop).

Architecture:
- Transport: stdio (MCP standard)
- Server: FastMCP from mcp[cli]
- Tools:
  - list_dir(path, max_items)
  - read_file(path, max_bytes)
  - search_in_files(query, path, regex, case_sensitive, max_hits)

Security principles:
- ALLOW_DIR: all file access is restricted to this directory and its children.
- Path resolution via _safe_resolve to prevent path traversal / symlink escape.
- Text extension allowlist + max bytes limit.
- No prints to stdout; only JSON-RPC over stdio.
"""

import os
import re
from pathlib import Path
from typing import List

from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# 1) MCP Server instance
# ---------------------------------------------------------------------------

mcp = FastMCP("local-files")

# ---------------------------------------------------------------------------
# 2) Security boundaries & helpers
# ---------------------------------------------------------------------------

# Root directory the model is allowed to access.
# Set via environment variable MCP_ALLOW_DIR; default is the user's home dir.
ALLOW_DIR = Path(os.environ.get("MCP_ALLOW_DIR", str(Path.home()))).resolve()

# Maximum bytes per file we will read.
MAX_BYTES = int(os.environ.get("MCP_MAX_BYTES", "200000"))  # 200 KB default

# Only treat these extensions as text files we are willing to read/search
TEXT_EXT_ALLOWLIST = {
    ".txt",
    ".md",
    ".log",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".py",
    ".tf",
    ".conf",
    ".ini",
}


def _safe_resolve(rel_path: str) -> Path:
    """Resolve a user-supplied path inside ALLOW_DIR.

    This prevents path traversal ("../") and symlink escapes by resolving the
    final real path and ensuring it is still under ALLOW_DIR.
    """

    # Interpret rel_path relative to ALLOW_DIR, then resolve symlinks / .. etc.
    p = (ALLOW_DIR / rel_path).resolve()

    # Ensure the resolved path is within ALLOW_DIR (or ALLOW_DIR itself).
    if ALLOW_DIR not in p.parents and p != ALLOW_DIR:
        raise ValueError("Path is outside allowed directory.")

    return p


def _is_text_file(p: Path) -> bool:
    """Return True if file extension is in the text allowlist."""

    return p.suffix.lower() in TEXT_EXT_ALLOWLIST


# ---------------------------------------------------------------------------
# 3) Tools exposed to the MCP host
# ---------------------------------------------------------------------------


@mcp.tool()
def list_dir(path: str = ".", max_items: int = 200) -> List[str]:
    """List files under an allowed directory (non-recursive).

    Returns lines in the format: "dir\tNAME" or "file\tNAME".
    """

    p = _safe_resolve(path)

    if not p.exists():
        raise FileNotFoundError("Path does not exist.")

    if not p.is_dir():
        raise NotADirectoryError("Path is not a directory.")

    items: List[str] = []
    for i, child in enumerate(sorted(p.iterdir(), key=lambda x: x.name.lower())):
        if i >= max_items:
            break
        kind = "dir" if child.is_dir() else "file"
        items.append(f"{kind}\t{child.name}")

    return items


@mcp.tool()
def read_file(path: str, max_bytes: int = MAX_BYTES) -> str:
    """Read a text file under allowed directory (size-limited)."""

    p = _safe_resolve(path)

    if not p.exists():
        raise FileNotFoundError("File does not exist.")

    if not p.is_file():
        raise IsADirectoryError("Path is not a file.")

    if not _is_text_file(p):
        raise ValueError(f"File extension not allowed: {p.suffix}")

    size = p.stat().st_size
    if size > max_bytes:
        raise ValueError(
            f"File too large ({size} bytes). Limit is {max_bytes} bytes."
        )

    return p.read_text(encoding="utf-8", errors="replace")


@mcp.tool()
def search_in_files(
    query: str,
    path: str = ".",
    regex: bool = False,
    case_sensitive: bool = False,
    max_hits: int = 200,
) -> List[str]:
    """Search text files in a directory tree (recursive).

    Returns hits as strings in the format:
    "relative_path:line_no: line".
    """

    root = _safe_resolve(path)

    if not root.exists() or not root.is_dir():
        raise NotADirectoryError("Search path must be an existing directory.")

    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(query if regex else re.escape(query), flags)

    hits: List[str] = []

    for p in root.rglob("*"):
        if len(hits) >= max_hits:
            break

        if not p.is_file():
            continue

        if not _is_text_file(p):
            continue

        try:
            size = p.stat().st_size
            if size > MAX_BYTES:
                # Skip very large files to avoid overloading the host.
                continue

            rel = p.relative_to(ALLOW_DIR).as_posix()

            for idx, line in enumerate(
                p.read_text(encoding="utf-8", errors="replace").splitlines(),
                start=1,
            ):
                if pattern.search(line):
                    hits.append(f"{rel}:{idx}: {line[:300]}")
                    if len(hits) >= max_hits:
                        break
        except Exception:
            # Ignore unreadable files, keep the tool robust.
            continue

    return hits


# ---------------------------------------------------------------------------
# 4) Entry point (stdio transport)
# ---------------------------------------------------------------------------


def main() -> None:
    """Run MCP server over stdio for local hosts (Claude Desktop, etc.)."""

    # IMPORTANT: do not print() to stdout here; FastMCP handles JSON-RPC frames.
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
