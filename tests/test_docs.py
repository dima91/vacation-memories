"""The documentation: links that work, and pages that can be reached from the index."""
import re

import pytest
from ci_workflow import ROOT

DOCS = ROOT / "docs"
ROOT_PAGES = ("README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "CLAUDE.md")
DOCS_PAGES = sorted(
    page for page in DOCS.rglob("*.md") if "ui-mockup" not in page.parts and not page.name.endswith(".it.md")
)
PAGES = [ROOT / name for name in ROOT_PAGES if (ROOT / name).exists()] + DOCS_PAGES


def prose(page):
    """The text of a page without its code blocks, inline code and comments, where a link is not a link."""
    text = re.sub(r"^( *)```.*?^\1```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)


def links(page):
    return re.findall(r"\]\(([^)\s]+)\)", prose(page))


def slug(heading):
    """The anchor GitHub gives to a heading."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(page):
    text = re.sub(r"^( *)```.*?^\1```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)
    found = set()
    for heading in re.findall(r"^#{1,6} (.+)$", text, re.M):
        anchor, count = slug(heading), 0
        while (name := f"{anchor}-{count}" if count else anchor) in found:
            count += 1
        found.add(name)
    return found


def test_slug():
    assert slug("Launcher (one file, double click)") == "launcher-one-file-double-click"
    assert slug("The interface (`frontend/`)") == "the-interface-frontend"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_relative_links_resolve(page):
    broken = []
    for target in links(page):
        if re.match(r"(https?|mailto):", target):
            continue
        path, _, fragment = target.partition("#")
        linked = (page.parent / path).resolve() if path else page
        if not linked.exists() or (fragment and fragment not in anchors(linked)):
            broken.append(target)
    assert not broken


def test_every_page_is_in_the_index():
    index = DOCS / "README.md"
    linked = {(DOCS / target.partition("#")[0]).resolve() for target in links(index)}
    assert [str(page.relative_to(DOCS)) for page in DOCS_PAGES if page != index and page not in linked] == []
