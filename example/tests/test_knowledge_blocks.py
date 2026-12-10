"""Knowledge blocks: the file format, review commands and release checks (ADR 0009)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from knowledge import blocks
from knowledge.blocks import Block, Source

pytestmark = pytest.mark.unit


def block(block_id: str, topic: str = "returns", **extra: Any) -> Block:
    fields: dict[str, object] = {
        "id": block_id,
        "topics": [topic],
        "sources": [Source(source="help/returns", evidence=["Returns within 30 days."])],
        "statement": f"Fact {block_id}: unworn items can be returned within 30 days.",
    }
    return Block.model_validate(fields | extra)


def drafts(root: Path, *items: Block) -> None:
    blocks.write_blocks(list(items), root / "draft")


def test_a_block_reads_back_exactly_as_written() -> None:
    original = block("returns-window", cite="Returns policy", eval_cases=["T03"])
    text = blocks.render(original)
    assert text.startswith("---\nid: returns-window\n")
    assert text.endswith("---\n" + original.statement + "\n")
    assert blocks.parse(text) == original


def test_unset_fields_stay_out_of_the_file_and_the_hash() -> None:
    text = blocks.render(block("a-fact"))
    assert "cite" not in text
    assert "approved" not in text
    assert "cite" not in block("a-fact").data()


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "Has Spaces"},
        {"topics": []},
        {"sources": []},
        {"statement": "short"},
        {"surprise": 1},
    ],
)
def test_a_malformed_block_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        block("a-fact", **bad)


def test_text_without_frontmatter_is_refused() -> None:
    with pytest.raises(ValueError, match="frontmatter"):
        blocks.parse("just a statement")


def test_approve_moves_a_topics_drafts_and_appends_a_release(tmp_path: Path) -> None:
    drafts(tmp_path, block("a-fact"), block("b-fact"), block("c-fact", topic="shipping"))
    moved = blocks.approve("returns", pr=12, date="2026-12-10", by="ana", root=tmp_path)
    assert [b.id for b in moved] == ["a-fact", "b-fact"]
    published = blocks.read_blocks(tmp_path / "published")
    assert {b.id for b in published} == {"a-fact", "b-fact"}
    assert all(b.approved and b.approved.pr == 12 and b.approved.by == "ana" for b in published)
    assert not (tmp_path / "draft" / "returns").exists()
    assert [b.id for b in blocks.read_blocks(tmp_path / "draft")] == ["c-fact"]
    (line,) = blocks.load_releases(tmp_path / "releases.jsonl")
    assert (line.id, line.blocks, line.supersedes, line.pr) == ("r0001", 2, None, 12)
    assert blocks.problems(tmp_path) == []


def test_a_second_review_supersedes_the_first(tmp_path: Path) -> None:
    drafts(tmp_path, block("a-fact"), block("c-fact", topic="shipping"))
    blocks.approve("returns", 12, "2026-12-10", root=tmp_path)
    blocks.approve("shipping", 13, "2026-12-11", root=tmp_path)
    first, second = blocks.load_releases(tmp_path / "releases.jsonl")
    assert (second.id, second.supersedes, second.blocks) == ("r0002", first.id, 2)
    assert blocks.problems(tmp_path) == []


def test_approving_a_topic_with_no_drafts_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no drafts"):
        blocks.approve("returns", 12, "2026-12-10", root=tmp_path)


def test_drop_removes_the_draft_and_records_who_dropped_it(tmp_path: Path) -> None:
    drafts(tmp_path, block("a-fact"))
    blocks.drop("a-fact", pr=12, by="ana", root=tmp_path)
    assert blocks.read_blocks(tmp_path / "draft") == []
    row = json.loads((tmp_path / "rejected.jsonl").read_text())
    assert row == {"id": "a-fact", "by": "ana", "pr": 12}
    with pytest.raises(ValueError, match="no draft"):
        blocks.drop("a-fact", pr=12, root=tmp_path)


def test_rollback_points_back_and_check_wants_the_files_reverted(tmp_path: Path) -> None:
    drafts(tmp_path, block("a-fact"), block("c-fact", topic="shipping"))
    blocks.approve("returns", 12, "2026-12-10", root=tmp_path)
    blocks.approve("shipping", 13, "2026-12-11", root=tmp_path)
    line = blocks.rollback("r0001", pr=14, date="2026-12-12", root=tmp_path)
    releases = blocks.load_releases(tmp_path / "releases.jsonl")
    assert (line.id, line.rollback_to, blocks.current(releases)) == ("r0003", "r0001", "r0001")
    assert any("hash doesn't match" in p for p in blocks.problems(tmp_path))
    (tmp_path / "published" / "shipping" / "c-fact.md").unlink()  # the revert
    assert blocks.problems(tmp_path) == []
    with pytest.raises(ValueError, match="no release"):
        blocks.rollback("r0009", pr=15, date="2026-12-12", root=tmp_path)


def test_check_finds_an_edit_made_after_release(tmp_path: Path) -> None:
    drafts(tmp_path, block("a-fact"))
    blocks.approve("returns", 12, "2026-12-10", root=tmp_path)
    path = tmp_path / "published" / "returns" / "a-fact.md"
    path.write_text(path.read_text().replace("30 days", "60 days"))
    assert blocks.problems(tmp_path) == ["release r0001: hash doesn't match the published blocks"]


def test_check_finds_unapproved_duplicate_misnamed_and_dangling_blocks(tmp_path: Path) -> None:
    blocks.write_blocks([block("a-fact", related=["ghost"])], tmp_path / "published")
    drafts(tmp_path, block("a-fact"))
    (tmp_path / "published" / "returns" / "a-fact.md").rename(
        tmp_path / "published" / "returns" / "wrong.md"
    )
    found = blocks.problems(tmp_path)
    assert "a-fact: appears twice" in found
    assert "a-fact: published without an approval" in found
    assert "a-fact: related ghost doesn't exist" in found
    assert "wrong.md: file name doesn't match its id" in found
    assert "published blocks without a release line" in found


def test_check_finds_releases_out_of_sequence(tmp_path: Path) -> None:
    lines = [
        {"id": "r0002", "hash": "x", "blocks": 0, "supersedes": "r0007", "pr": 1, "date": "d"},
        {"id": "r0002", "hash": "y", "blocks": 0, "supersedes": None, "pr": 2, "date": "d"},
        {
            "id": "r0003",
            "hash": "z",
            "blocks": 0,
            "supersedes": "r0002",
            "pr": 3,
            "date": "d",
            "rollback_to": "r0009",
        },
    ]
    (tmp_path / "releases.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    found = blocks.problems(tmp_path)
    assert "release line 1: id r0002 out of sequence" in found
    assert "release r0002: supersedes r0007, not the current one" in found
    assert "release r0003: rolls back to unknown r0009" in found


def test_the_command_line_approves_and_reports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drafts(tmp_path, block("a-fact"), block("b-fact"))
    assert blocks.main(["drop", "b-fact", "--pr", "12"], root=tmp_path) == 0
    assert blocks.main(["approve", "--topic", "returns", "--pr", "12"], root=tmp_path) == 0
    assert blocks.main(["rollback", "r0001", "--pr", "13"], root=tmp_path) == 0
    assert blocks.main(["check"], root=tmp_path) == 0
    assert blocks.main(["approve", "--topic", "returns", "--pr", "14"], root=tmp_path) == 1
    out = capsys.readouterr().out
    assert "1 blocks approved in PR #12." in out
    assert "no drafts for topic 'returns'" in out
    assert "1 published, 0 drafts, current release r0001, 0 problems." in out


def test_this_projects_knowledge_folder_passes_its_own_check() -> None:
    assert blocks.problems() == []
