"""The Obsidian connector honours a ``.jarvisignore`` file.

Real vaults contain generated output — knowledge-graph exports, build
artefacts, site output — sitting next to authored notes. Indexing those buries
the authored content: on the vault this was written for, generated directories
held 225 of ~343 markdown files, so two thirds of the index would have been
machine-serialised restatements of the other third.

Hardcoding tool names in the connector would not age well, so the vault says
what to skip.
"""

from __future__ import annotations

from openjarvis.connectors.obsidian import ObsidianConnector


def _vault(tmp_path, files: dict[str, str], ignore: str | None = None):
    for rel, body in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    if ignore is not None:
        (tmp_path / ".jarvisignore").write_text(ignore, encoding="utf-8")
    return ObsidianConnector(str(tmp_path))


def _titles(conn) -> set[str]:
    return {d.title for d in conn.sync()}


class TestJarvisIgnore:
    def test_without_ignore_everything_is_indexed(self, tmp_path) -> None:
        conn = _vault(
            tmp_path,
            {
                "notes/real.md": "# Real\nauthored",
                "generated/graph.md": "# Graph\nderived",
            },
        )
        assert _titles(conn) == {"real", "graph"}

    def test_ignored_directory_is_skipped(self, tmp_path) -> None:
        conn = _vault(
            tmp_path,
            {
                "notes/real.md": "# Real\nauthored",
                "generated/graph.md": "# Graph\nderived",
            },
            ignore="generated\n",
        )
        assert _titles(conn) == {"real"}

    def test_comments_and_blank_lines_are_ignored(self, tmp_path) -> None:
        conn = _vault(
            tmp_path,
            {"a/x.md": "# X\n", "b/y.md": "# Y\n"},
            ignore="# skip the build output\n\n  b  \n",
        )
        assert _titles(conn) == {"x"}

    def test_nested_directory_name_matches_at_any_depth(self, tmp_path) -> None:
        conn = _vault(
            tmp_path,
            {"deep/nested/out/z.md": "# Z\n", "deep/keep.md": "# Keep\n"},
            ignore="out\n",
        )
        assert _titles(conn) == {"keep"}

    def test_ignore_file_itself_is_not_indexed(self, tmp_path) -> None:
        conn = _vault(tmp_path, {"a.md": "# A\n"}, ignore="nothing\n")
        assert _titles(conn) == {"a"}
