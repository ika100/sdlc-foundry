#!/usr/bin/env python3
"""Readability, replaced terms and glossary links on the reader pages (spec 225, rules `prose` and `glossary` of check-docs.py).

  docprose.py [PAGE...]   print the problems of the given pages (paths from the repository root)

Prose is every line of a page except front matter, fenced code, comments, tables, headings, HTML or JSX lines, MDX
imports, `:::` directives, link reference definitions, generated regions and image-only lines. Inline code counts as one
word, link text counts and the URL does not. The limits and the replaced terms are those of docs/STYLE-GUIDE.md.
`check_prose` returns (rule id, problem) pairs; the style guide and the glossary may be missing.
"""
import re
import sys
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docrefs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_SENTENCE, MAX_MEAN, MAX_PARAGRAPH, MAX_LEAD_SENTENCES, MAX_LEAD_WORDS = 35, 20, 100, 2, 50
MAX_PAGE, MAX_LANDING = 2500, 600
LANDING = "site/src/content/docs/index.mdx"
RECORDS = {"docs/PERFORMANCE.md", "docs/BASELINES.md"}  # records are not reader pages for the length rule
CARD_TEXT = re.compile(r"""\b(?:title|description)=(?:"([^"]*)"|'([^']*)')""")
ABBREVIATIONS = {"e.g.", "i.e.", "etc.", "vs."}
SITE_TARGET = "/sdlc-foundry/reference/glossary/"
SITE_URL = "https://ika100.github.io/sdlc-foundry/reference/glossary/"

FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
H2 = re.compile(r"^##(?!#)(\s|$)")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
REF_DEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S+")
IMAGE_ONLY = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")
ALERT = re.compile(r"^\s*\[!\w+\]\s*$")
COMMENT = re.compile(r"<!--.*?--!?>|\{/\*.*?\*/\}", re.S)
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
CODE = re.compile(r"(`+)[^`\n]+?\1")
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]*)(?:\s+\"[^\"]*\")?\)")
REF_LINK = re.compile(r"\[([^\]]+)\]\[[^\]]*\]")
AUTOLINK = re.compile(r"<(?:https?://|mailto:)[^>]*>")
TAG = re.compile(r"</?[A-Za-z][^>]*>")
BARE_URL = re.compile(r"https?://[^\s)>\]]+")
SENTENCE_END = re.compile(r"[.!?]+[\"')\]*_]*(?=\s+[A-Z0-9]|\s*$)")


@dataclass
class Entry:
    term: str
    anchor: str
    aliases: list[str] = field(default_factory=list)
    home: str | None = None
    text: str = ""


@dataclass
class Para:
    line: int
    lines: list[tuple[int, str]] = field(default_factory=list)


def slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def glossary(path: Path) -> list[Entry]:
    """The `## <Term>` entries of the glossary; [] when it does not exist."""
    if not path.is_file():
        return []
    out: list[Entry] = []
    for m in re.finditer(r"^## (.+?)[ \t]*\n(.*?)(?=^## |\Z)", path.read_text() + "\n", re.M | re.S):
        entry = Entry(m.group(1).strip().strip("`"), slug(m.group(1)))
        text = []
        for raw in m.group(2).splitlines():
            line = raw.strip()
            if line.startswith("Also:"):
                entry.aliases = [a.strip().rstrip(".").strip() for a in line[5:].split(",") if a.strip().rstrip(".")]
            elif line.startswith("Home:"):
                entry.home = line[5:].strip().strip("`") or None
            elif line:
                text.append(line)
        entry.text = " ".join(text)
        out.append(entry)
    return out


def style_terms(path: Path) -> tuple[list[tuple[list[str], str]], list[str]]:
    """(rows of `## Terms` as (replaced terms, use instead), the list under `## Glossary terms`); empty when missing."""
    if not path.is_file():
        return [], []
    text = path.read_text()
    rows: list[tuple[list[str], str]] = []
    terms = re.search(r"^## Terms\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    for line in (terms.group(1).splitlines() if terms else []):
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and len(cells) >= 2 and not set(line) <= set("|-: ") and cells[0] != "Replaced":
            replaced = [t.strip().strip("`") for t in cells[0].split(",") if t.strip().strip("`")]
            if replaced and cells[1]:
                rows.append((replaced, cells[1]))
    listed = re.search(r"^## Glossary terms\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    items = [i.strip("`") for i in re.findall(r"^\s*[-*]\s+(.+?)\s*$", listed.group(1), re.M)] if listed else []
    return rows, items


def front_matter(lines: list[str]) -> tuple[dict, int]:
    """(the parsed front matter, the number of lines it takes)."""
    if not lines or lines[0].strip() != "---":
        return {}, 0
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            try:
                data = yaml.safe_load("\n".join(lines[1:i]))
            except yaml.YAMLError:
                data = {}
            return (data if isinstance(data, dict) else {}), i + 1
    return {}, 0


def extract(text: str, skip: set[int] = frozenset(), glossary_page: bool = False) -> tuple[list[Para], int | None, int]:
    """(the prose paragraphs, the line of the first `##` heading, the lines taken by the front matter)."""
    lines = text.splitlines()
    _, first = front_matter(lines)
    paras: list[Para] = []
    cur: Para | None = None
    fence: str | None = None
    comment_end: str | None = None
    first_h2: int | None = None
    for n in range(first + 1, len(lines) + 1):
        raw = lines[n - 1]
        s = raw.strip()
        if fence is not None:
            if s.startswith(fence) and not s.strip(fence[0]):
                fence = None
            cur = None
            continue
        if comment_end is not None:
            if comment_end in raw:
                comment_end = None
            cur = None
            continue
        m = FENCE.match(raw)
        if m:
            fence, cur = m.group(1), None
            continue
        if s.startswith(("<!--", "{/*")):
            end = "-->" if s.startswith("<!--") else "*/}"
            if end not in s[4:]:
                comment_end = end
            cur = None
            continue
        if H2.match(raw) and first_h2 is None:
            first_h2 = n
        if (not s or n in skip or HEADING.match(raw) or s.startswith(("|", "<", "{", ":::", "import ", "export "))
                or REF_DEF.match(raw) or IMAGE_ONLY.match(raw)):
            cur = None
            continue
        if glossary_page and s.startswith(("Also:", "Home:")):
            cur = None
            continue
        line = COMMENT.sub("", raw)
        quoted = re.match(r"^\s*(?:>\s?)+", line)
        if quoted:
            line = line[quoted.end():]
        if ALERT.match(line) or not line.strip():
            cur = None
            continue
        item = LIST_ITEM.match(line)
        if item:
            cur = Para(n)
            paras.append(cur)
            line = item.group(1)
        elif cur is None:
            cur = Para(n)
            paras.append(cur)
        cur.lines.append((n, line.strip()))
    return paras, first_h2, first


def counted(line: str) -> str:
    """A line as the words that are counted: inline code is one word, link text stays and the URL goes."""
    codes: list[str] = []

    def keep(m: re.Match) -> str:
        codes.append(m.group(0).replace(" ", "\x00"))
        return f"\x01{len(codes) - 1}\x02"

    line = CODE.sub(keep, COMMENT.sub("", line))
    line = IMAGE.sub("", line)
    line = LINK.sub(r"\1", line)
    line = REF_LINK.sub(r"\1", line)
    line = TAG.sub("", AUTOLINK.sub("", line))
    return re.sub(r"\x01(\d+)\x02", lambda m: codes[int(m.group(1))], line)


def shown(token: str) -> str:
    return token.replace("\x00", " ")


def is_word(token: str) -> bool:
    return any(c.isalnum() for c in token)


def sentences(para: Para) -> list[tuple[int, str]]:
    """(start line, text) of each sentence of a paragraph."""
    joined, starts, lines = "", [], []
    for n, text in para.lines:
        text = counted(text)
        if joined:
            joined += " "
        starts.append(len(joined))
        lines.append(n)
        joined += text
    out, begin = [], 0

    def add(end: int) -> None:
        chunk = joined[begin:end]
        if any(is_word(t) for t in chunk.split()):
            offset = begin + len(chunk) - len(chunk.lstrip())
            out.append((lines[max(bisect_right(starts, offset) - 1, 0)], chunk.strip()))

    for m in SENTENCE_END.finditer(joined):
        tokens = joined[:m.start()].split()
        last = tokens[-1] if tokens else ""
        if (last + ".").lower().lstrip("(\"'[*_") in ABBREVIATIONS and m.group(0).startswith("."):
            continue
        add(m.end())
        begin = m.end()
    add(len(joined))
    return out


def word_count(text: str) -> int:
    return sum(1 for t in text.split() if is_word(t))


def plain(line: str) -> str:
    """A line for term matching: code, images, URLs and tags blank, link text kept."""
    line = CODE.sub(lambda m: " " * len(m.group(0)), COMMENT.sub("", line))
    line = IMAGE.sub("", line)
    line = LINK.sub(r"\1", REF_LINK.sub(r"\1", line))
    return BARE_URL.sub("", TAG.sub("", AUTOLINK.sub("", line)))


def term_pattern(term: str) -> str:
    base = r"\s+".join(re.escape(w) for w in term.split())
    if term.lower().endswith("y") and len(term) > 1:
        stem = r"\s+".join(re.escape(w) for w in term[:-1].split())
        return rf"{stem}(?:y|ies)"
    return rf"{base}(?:s|es)?"


def boundary(pattern: str) -> str:
    return rf"(?<!\w)(?:{pattern})(?!\w)"


def targets(rel: str, anchor: str) -> tuple[str, list[str]]:
    """(the target shown in the problem, the accepted link targets) for a page."""
    absolute = [f"{SITE_TARGET}#{anchor}", f"{SITE_URL}#{anchor}"]
    if rel == "README.md":
        return "docs/GLOSSARY.md", [f"docs/GLOSSARY.md#{anchor}", *absolute]
    if rel.startswith("docs/") and rel.count("/") == 1:
        return "GLOSSARY.md", [f"GLOSSARY.md#{anchor}", *absolute]
    return SITE_TARGET, absolute


SEGMENT = re.compile(r"\[([^\]]*)\]\(([^)\s]*)(?:\s+\"[^\"]*\")?\)|\[([^\]]+)\]\[[^\]]*\]")


def segments(line: str) -> list[tuple[str, str | None]]:
    """(text, link target) pieces of a line: plain text has no target, a reference link an empty one."""
    line = CODE.sub(lambda m: " " * len(m.group(0)), COMMENT.sub("", line))
    line = BARE_URL.sub("", TAG.sub("", AUTOLINK.sub("", IMAGE.sub("", line))))
    out, pos = [], 0
    for m in SEGMENT.finditer(line):
        out.append((line[pos:m.start()], None))
        out.append((m.group(1), m.group(2)) if m.group(1) is not None else (m.group(3), ""))
        pos = m.end()
    out.append((line[pos:], None))
    return out


def landing_extra(text: str) -> int:
    """Words of the landing page outside the paragraphs: hero title and tagline, and the title and description of cards."""
    lines = text.splitlines()
    data, skipped = front_matter(lines)
    hero = data.get("hero") if isinstance(data.get("hero"), dict) else {}
    words = sum(word_count(str(hero.get(k) or "")) for k in ("title", "tagline"))
    for line in lines[skipped:]:
        if line.lstrip().startswith("<"):
            words += sum(word_count(a or b) for a, b in CARD_TEXT.findall(line))
    return words


def check_prose(page: Path, rel: str, root: Path = ROOT) -> list[tuple[str, str]]:
    """The problems of a reader page as (rule id, text)."""
    text = page.read_text()
    skip = docrefs.generated_lines(text)
    is_glossary = rel == "docs/GLOSSARY.md"
    paras, first_h2, fm_lines = extract(text, skip, is_glossary)
    out: list[tuple[str, str]] = []

    def add(rule: str, n: int, msg: str) -> None:
        out.append((rule, f"{rel}:{n}: {msg}"))

    # lead
    data, _ = front_matter(text.splitlines())
    lead_n, lead_sents = None, []
    if data.get("template") == "splash":
        tagline = (data.get("hero") or {}).get("tagline") if isinstance(data.get("hero"), dict) else None
        if isinstance(tagline, str) and tagline.strip():
            lead_n = next((i for i, ln in enumerate(text.splitlines(), 1) if ln.strip().startswith("tagline:")), 1)
            lead_sents = sentences(Para(lead_n, [(lead_n, tagline.strip())]))
    else:
        lead = next((p for p in paras if first_h2 is None or p.line < first_h2), None)
        if lead:
            lead_n, lead_sents = lead.line, sentences(lead)
    if lead_n is None:
        out.append(("prose", f"{rel}:1: no lead paragraph before the first heading"))
    else:
        words = sum(word_count(s) for _, s in lead_sents)
        if len(lead_sents) > MAX_LEAD_SENTENCES or words > MAX_LEAD_WORDS:
            add("prose", lead_n, f"lead has {len(lead_sents)} sentences and {words} words "
                                 f"(at most {MAX_LEAD_SENTENCES} and {MAX_LEAD_WORDS})")

    # sentences, mean, paragraphs
    total_words = total_sents = 0
    for para in paras:
        pw = sum(word_count(counted(t)) for _, t in para.lines)
        if pw > MAX_PARAGRAPH:
            add("prose", para.line, f"paragraph of {pw} words (at most {MAX_PARAGRAPH})")
        for n, sent in sentences(para):
            w = word_count(sent)
            total_words, total_sents = total_words + w, total_sents + 1
            if w > MAX_SENTENCE:
                first = " ".join(shown(t) for t in sent.split()[:8])
                add("prose", n, f'sentence of {w} words (at most {MAX_SENTENCE}): "{first}…"')
    if rel not in RECORDS:
        words = sum(word_count(counted(t)) for p in paras for _, t in p.lines)
        limit = MAX_PAGE
        if rel == LANDING:
            limit, words = MAX_LANDING, words + landing_extra(text)
        if words > limit:
            add("prose", 1, f"page has {words} words of prose (at most {limit})")
    if total_sents and total_words / total_sents > MAX_MEAN:
        add("prose", 1, f"mean sentence length {total_words / total_sents:.1f} words (at most {MAX_MEAN})")

    # replaced terms
    rows, items = style_terms(root / "docs" / "STYLE-GUIDE.md")
    for para in paras:
        for n, line in para.lines:
            scan = plain(line)
            for replaced, instead in rows:
                for term in replaced:
                    if re.search(boundary(term_pattern(term)), scan, re.I):
                        add("prose", n, f"'{term}' is replaced: use '{instead}'")

    # glossary
    entries = glossary(root / "docs" / "GLOSSARY.md")
    wanted = list(dict.fromkeys([i for _, i in rows] + items))
    if is_glossary:
        known = {e.term.lower() for e in entries} | {a.lower() for e in entries for a in e.aliases}
        for term in wanted:
            if entries and term.lower() not in known:
                out.append(("glossary", f"{rel}: no entry for '{term}' of the style guide"))
    elif entries:
        # the style guide names the terms whose first use needs a link; further entries are plain look-ups
        named = {t.lower() for t in wanted}
        linked = [e for e in entries if e.term.lower() in named] if items else entries
        out += _first_uses(paras, linked, rel)
    return out


def _first_uses(paras: list[Para], entries: list[Entry], rel: str) -> list[tuple[str, str]]:
    forms = sorted(((form, e) for e in entries if e.home != rel for form in [e.term, *e.aliases]),
                   key=lambda fe: -len(fe[0]))
    if not forms:
        return []
    regex = re.compile("|".join(f"(?P<g{i}>{boundary(term_pattern(f))})" for i, (f, _) in enumerate(forms)), re.I)
    seen: dict[int, tuple[int, bool, str]] = {}
    for para in paras:
        for n, line in para.lines:
            for text, target in segments(line):
                if target is not None and (target == "" or not target):
                    continue  # a link without a target of the glossary is not a use
                for m in regex.finditer(text):
                    entry = forms[int(m.lastgroup[1:])][1]
                    if id(entry) in seen:
                        continue
                    if target is None:
                        seen[id(entry)] = (n, False, m.group(0))
                    elif target in targets(rel, entry.anchor)[1]:
                        seen[id(entry)] = (n, True, m.group(0))
    out = []
    for e in entries:
        if id(e) in seen and not seen[id(e)][1]:
            n, _, used = seen[id(e)]
            out.append((n, ("glossary", f"{rel}:{n}: first use of '{used}' needs a link to the glossary "
                                        f"({targets(rel, e.anchor)[0]}#{e.anchor})")))
    return [p for _, p in sorted(out, key=lambda t: t[0])]


def main(argv: list[str]) -> int:
    problems = [t for a in argv for _, t in check_prose(ROOT / a, a)]
    print("\n".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
