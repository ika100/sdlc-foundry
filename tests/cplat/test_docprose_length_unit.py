"""Unit tests of the page-length rule of `docprose.check_prose` (spec 260, AC-260.12)."""
import sys
from pathlib import Path

from system_fixtures import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import docprose  # noqa: E402

LANDING = "site/src/content/docs/index.mdx"


def sentences(n: int) -> str:
    """n words as short sentences of five words each (n must be a multiple of 5)."""
    return "\n".join("Short plain words stay here." for _ in range(n // 5)) + "\n"


def problems(tmp_path: Path, body: str, rel: str = "docs/x.md", front: str = "") -> list[str]:
    f = tmp_path / "page.md"
    f.write_text(f"{front}Lead for the reader here.\n\n## Part\n\n{body}")
    return [p for _, p in docprose.check_prose(f, rel, tmp_path) if "words of prose" in p]


def test_a_page_over_2500_words_fails_with_its_count(tmp_path):
    found = problems(tmp_path, sentences(2495) + "One more word.\n")
    assert found == ["docs/x.md:1: page has 2503 words of prose (at most 2500)"]


def test_a_page_of_2500_words_passes(tmp_path):
    assert problems(tmp_path, sentences(2490)) == []


def test_code_tables_and_comments_do_not_count(tmp_path):
    filler = "word " * 3000
    body = (sentences(100) + f"\n```\n{filler}\n```\n\n| a | b |\n|---|---|\n| {filler} | x |\n\n"
            f"<!-- {filler} -->\n")
    assert problems(tmp_path, body) == []


def test_the_landing_page_is_limited_to_600_words(tmp_path):
    front = "---\ntitle: T\n---\n"
    found = problems(tmp_path, sentences(600), LANDING, front)
    assert len(found) == 1 and found[0].endswith("(at most 600)")
    assert problems(tmp_path, sentences(400), LANDING, front) == []


def test_the_landing_counts_hero_and_card_text(tmp_path):
    front = "---\ntitle: T\nhero:\n  title: One two three.\n  tagline: Four five six seven.\n---\n"
    body = sentences(585) + '<Card title="A b c" description="d e f g" />\n'
    found = problems(tmp_path, body, LANDING, front)
    assert found and "page has 604 words" in found[0]
