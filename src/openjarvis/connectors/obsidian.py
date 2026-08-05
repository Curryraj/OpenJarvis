"""Obsidian / Markdown vault connector.

Reads ``.md``, ``.markdown``, and ``.txt`` files from a local vault directory,
parses optional YAML frontmatter, and yields :class:`Document` objects that
can be ingested by the knowledge pipeline.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import quote

from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.tools._stubs import ToolSpec

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_TEXT_EXTENSIONS = {".md", ".markdown", ".txt"}

_SKIP_DIRS = {
    ".obsidian",
    ".git",
    ".trash",
    "__pycache__",
    "node_modules",
    ".venv",
}

# Optional per-vault ignore file: one directory name per line, ``#`` comments.
# Real vaults keep generated output — graph exports, site builds — beside
# authored notes, and indexing it buries the authored content under
# machine-serialised restatements of itself. Which directories those are is a
# property of the vault, not of this connector, so the vault declares them.
_IGNORE_FILE = ".jarvisignore"


def _read_ignored_dirs(vault: Path) -> set:
    """Read directory names to skip from ``<vault>/.jarvisignore``.

    Missing or unreadable file means "ignore nothing" — an index that is too
    broad is recoverable, one that silently skipped content is not.
    """
    ignore_path = vault / _IGNORE_FILE
    try:
        raw = ignore_path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return set()

    names = set()
    for line in raw.splitlines():
        entry = line.split("#", 1)[0].strip().strip("/\\")
        if entry:
            names.add(entry)
    return names


# ---------------------------------------------------------------------------
# Frontmatter parser (no PyYAML dependency)
# ---------------------------------------------------------------------------


def _parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Extract YAML frontmatter and return ``(metadata, body)``.

    Frontmatter is the block between two ``---`` lines at the very start of
    the file.  Only simple ``key: value`` and ``key: [a, b, c]`` syntax is
    handled — no nested YAML.
    """
    if not text.startswith("---"):
        return {}, text

    # Find the closing --- marker
    rest = text[3:]
    # Accept both \n--- and \r\n---
    end_marker = "\n---"
    end_idx = rest.find(end_marker)
    if end_idx == -1:
        return {}, text

    raw_fm = rest[:end_idx]
    # Body starts after the closing ---
    body_start = end_idx + len(end_marker)
    # Consume an optional trailing newline after the closing ---
    if body_start < len(rest) and rest[body_start] == "\n":
        body_start += 1
    body = rest[body_start:]

    metadata: Dict[str, Any] = {}
    for line in raw_fm.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, raw_value = line.partition(":")
        key = key.strip()
        raw_value = raw_value.strip()
        if not key:
            continue

        # List syntax:  [a, b, c]
        if raw_value.startswith("[") and raw_value.endswith("]"):
            inner = raw_value[1:-1]
            items = [v.strip().strip("'\"") for v in inner.split(",") if v.strip()]
            metadata[key] = items
        else:
            # Strip optional surrounding quotes
            metadata[key] = raw_value.strip("'\"")

    return metadata, body


# ---------------------------------------------------------------------------
# ObsidianConnector
# ---------------------------------------------------------------------------


@ConnectorRegistry.register("obsidian")
class ObsidianConnector(BaseConnector):
    """Connector that reads a local Obsidian (or plain Markdown) vault.

    Parameters
    ----------
    vault_path:
        Absolute path to the vault root directory.  An empty string falls back
        to the ``OBSIDIAN_VAULT_PATH`` environment variable, and only if that is
        unset too does it mean "not yet configured" — :meth:`is_connected` will
        then return ``False``.

        The fallback exists because nothing persists a filesystem connector's
        path: the server sets ``_vault_path`` on a process-lifetime instance
        (``connectors_router._instances``), and OAuth connectors are the only
        ones with a credential store to write to.  Without it the vault
        disconnects on every daemon restart even though its synced chunks are
        still sitting in ``knowledge.db``.  Reading a path from the environment
        matches how engines pick up ``{ENGINE_ID}_API_KEY``.
    """

    connector_id = "obsidian"
    display_name = "Obsidian / Markdown"
    auth_type = "filesystem"

    def __init__(self, vault_path: str = "") -> None:
        self._vault_path = vault_path or os.environ.get("OBSIDIAN_VAULT_PATH", "")
        self._connected: bool = bool(self._vault_path) and Path(
            self._vault_path
        ).is_dir()
        self._items_synced: int = 0
        self._items_total: int = 0

    # ------------------------------------------------------------------
    # BaseConnector interface
    # ------------------------------------------------------------------

    def is_connected(self) -> bool:
        """Return ``True`` if vault_path is set and the directory exists."""
        return bool(self._vault_path) and Path(self._vault_path).is_dir()

    def disconnect(self) -> None:
        """Clear vault_path and mark as disconnected."""
        self._vault_path = ""
        self._connected = False

    def sync(
        self,
        *,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,  # noqa: ARG002 — unused but part of ABC
    ) -> Iterator[Document]:
        """Walk the vault and yield one :class:`Document` per text file.

        Parameters
        ----------
        since:
            If provided, skip files whose mtime is before this datetime.
        cursor:
            Not used for this filesystem connector (included for API
            compatibility).
        """
        vault = Path(self._vault_path)
        vault_name = vault.name

        ignored_dirs = _read_ignored_dirs(vault)

        collected_paths: List[Path] = []
        for root, dirs, files in os.walk(vault):
            # Prune hidden, known-junk and vault-declared directories in-place
            # so os.walk does not descend into them.
            dirs[:] = [
                d
                for d in dirs
                if d not in _SKIP_DIRS
                and d not in ignored_dirs
                and not d.startswith(".")
            ]

            for filename in files:
                fpath = Path(root) / filename
                if fpath.suffix.lower() not in _TEXT_EXTENSIONS:
                    continue
                collected_paths.append(fpath)

        self._items_total = len(collected_paths)
        synced = 0

        for fpath in collected_paths:
            # Apply since filter based on mtime
            mtime = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc)
            if since is not None and mtime < since:
                continue

            try:
                text = fpath.read_text(encoding="utf-8", errors="replace")
            except (OSError, PermissionError):
                continue

            metadata, _body = _parse_frontmatter(text)

            title = metadata.get("title") or fpath.stem
            rel_path = fpath.relative_to(vault)

            url = (
                f"obsidian://open?vault={quote(vault_name)}&file={quote(str(rel_path))}"
            )

            doc = Document(
                doc_id=f"obsidian:{rel_path}",
                source="obsidian",
                doc_type="note",
                content=text,
                title=str(title),
                timestamp=mtime,
                url=url,
                metadata={k: v for k, v in metadata.items() if k != "title"},
            )
            synced += 1
            yield doc

        self._items_synced = synced

    def sync_status(self) -> SyncStatus:
        """Return sync progress from the most recent :meth:`sync` call."""
        return SyncStatus(
            state="idle",
            items_synced=self._items_synced,
            items_total=self._items_total,
        )

    # ------------------------------------------------------------------
    # MCP tools
    # ------------------------------------------------------------------

    def mcp_tools(self) -> List[ToolSpec]:
        """Expose a single ``obsidian_search_notes`` tool for agent queries."""
        return [
            ToolSpec(
                name="obsidian_search_notes",
                description=(
                    "Search notes in the local Obsidian vault by keyword. "
                    "Returns matching note titles and snippets."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Search query string",
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Maximum number of results to return",
                            "default": 10,
                        },
                    },
                    "required": ["query"],
                },
                category="knowledge",
            )
        ]
