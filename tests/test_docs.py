"""The documentation: links that work, pages in the index, and reference pages that name all the code has."""
import argparse
import dataclasses
import json
import re

import pytest
from ci_workflow import ROOT

from vacation_memories.cli import build_parser
from vacation_memories.core import config, exit_codes
from vacation_memories.editor.projects import DEFAULT_SETTINGS
from vacation_memories.editor.server import _ROUTES
from vacation_memories.planning import edit_plan
from vacation_memories.planning.edit_plan import plan_from_dict
from vacation_memories.planning.selection_config import SelectionConfig

DOCS = ROOT / "docs"
# A page of `docs/` links to a file outside it with the full address: the site has only `docs/`.
REPOSITORY = "https://github.com/dima91/vacation-memories/blob/main/"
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
        folder = ROOT if target.startswith(REPOSITORY) else page.parent
        target = target.removeprefix(REPOSITORY)
        if re.match(r"(https?|mailto):", target):
            continue
        path, _, fragment = target.partition("#")
        linked = (folder / path).resolve() if path else page
        if not linked.exists() or (fragment and fragment not in anchors(linked)):
            broken.append(target)
    assert not broken


def test_every_page_is_in_the_index():
    index = DOCS / "README.md"
    linked = {(DOCS / target.partition("#")[0]).resolve() for target in links(index)}
    assert [str(page.relative_to(DOCS)) for page in DOCS_PAGES if page != index and page not in linked] == []


def test_every_page_is_in_the_menu_of_the_site():
    menu = re.findall(r"^ +- [^:\n]+: (\S+\.md)$", (ROOT / "mkdocs.yml").read_text(encoding="utf-8"), re.M)
    assert sorted(menu) == sorted(str(page.relative_to(DOCS)) for page in DOCS_PAGES)


# --- the reference pages name everything the code has ---------------------------------------------


def code_names(page):
    """What a page names in backticks or in its code blocks."""
    return " ".join(re.findall(r"```.*?```|`[^`\n]+`", (DOCS / page).read_text(encoding="utf-8"), re.S))


def undocumented(names, page):
    text = code_names(page)
    return sorted(name for name in names if not re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text))


def parser_options(parser):
    for action in parser._actions:
        yield from (option for option in action.option_strings if option not in ("-h", "--help"))
        if isinstance(action, argparse._SubParsersAction):
            for command in action.choices.values():
                yield from parser_options(command)


def test_cli_options_documented():
    assert undocumented(set(parser_options(build_parser())), "reference/cli.md") == []


def test_documented_options_exist():
    """An option or a key removed by mistake breaks the promise of `reference/stability.md`."""
    options = re.findall(r"^\| `(--[\w-]+)", (DOCS / "reference/cli.md").read_text(encoding="utf-8"), re.M)
    assert options and set(options) <= set(parser_options(build_parser()))

    cells = re.findall(r"^\| (`[^|]+) \|", (DOCS / "reference/configuration.md").read_text(encoding="utf-8"), re.M)
    names = set(re.findall(r"`(\w+)`", " ".join(cells)))
    compose = "".join((ROOT / name).read_text(encoding="utf-8") for name in ("compose.yaml", ".env.example"))
    known = {*config._PARSERS, *(item.name for item in dataclasses.fields(SelectionConfig)),
             *re.findall(r"[A-Z][A-Z_]+", compose)}
    assert names and names <= known


def test_configuration_keys_documented():
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = {*config._PARSERS, *(item.name for item in dataclasses.fields(SelectionConfig)),
             *re.findall(r"^(?:# )?([A-Z][A-Z_]+)=", template, re.M)}
    assert undocumented(names, "reference/configuration.md") == []


def test_configuration_defaults_documented():
    """The default of every number of `[selection]` is the one of the code."""
    rows = dict(re.findall(r"^\| `(\w+)` \| ([\d.]+) \|", (DOCS / "reference/configuration.md").read_text(), re.M))
    defaults = {key: value for key, value in vars(SelectionConfig()).items() if not isinstance(value, dict)}
    assert {key: float(rows.get(key, "nan")) for key in defaults} == defaults


def test_exit_codes_documented():
    codes = {value for name, value in vars(exit_codes).items() if name.isupper() and isinstance(value, int)}
    rows = re.findall(r"^\| `(\d+)", (DOCS / "reference/cli.md").read_text(encoding="utf-8"), re.M)
    assert codes == {int(row) for row in rows}


def test_launcher_options_documented():
    options = re.findall(r"add_argument\(\"(--[\w-]+)\"", (ROOT / "scripts/launcher.py").read_text(encoding="utf-8"))
    assert options and undocumented(options, "guides/launcher.md") == []
    rows = re.findall(r"^\| `(--[\w-]+)", (DOCS / "guides/launcher.md").read_text(encoding="utf-8"), re.M)
    assert set(rows) <= set(options)


def test_api_routes_documented():
    rows = set(re.findall(r"^\| (GET|PUT|POST) \| `([^`?]+)", (DOCS / "reference/api.md").read_text(), re.M))
    routes = {(method, re.sub(r"\(\?P<(\w+)>\[\^/\]\+\)", r"{\1}", pattern.pattern.removesuffix(r"\Z")))
              for method, pattern, _ in _ROUTES}
    assert rows == routes


def test_api_error_codes_documented():
    source = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "vacation_memories/editor").glob("*.py"))
    codes = set(re.findall(r"(?:ApiError\(\s*\d+,|bad_request\(|conflict\()\s*\"(\w+)\"", source))
    rows = set(re.findall(r"^\| \d+ \| `(\w+)`", (DOCS / "reference/api.md").read_text(encoding="utf-8"), re.M))
    assert rows == codes
    assert undocumented(DEFAULT_SETTINGS, "reference/api.md") == []


def test_plan_example_loads():
    """The example is a plan the program accepts, and the page names every field it can write."""
    page = (DOCS / "reference/edit-plan.md").read_text(encoding="utf-8")
    example = json.loads(re.search(r"```json\n(.*?)```", page, re.S).group(1))
    assert plan_from_dict(example).to_dict()["elements"][0]["id"] == example["elements"][0]["id"]
    parts = (edit_plan._PLAN_KEYS, edit_plan._ELEMENT_KEYS, {"audio"}, edit_plan.SCORE_KEYS,
             *({item.name for item in dataclasses.fields(part)} for part in
               (edit_plan.Effect, edit_plan.ClipAudio, edit_plan.MusicTrack, edit_plan.MusicPart, edit_plan.Exclusion)))
    assert undocumented(set().union(*parts), "reference/edit-plan.md") == []
