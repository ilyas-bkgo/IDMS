"""Check workspace layout and accessibility contracts in the served HTML."""

from html.parser import HTMLParser
from pathlib import Path


class FrontendMarkup(HTMLParser):
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.stack = []
        self.elements = []
        self.feed((Path(__file__).resolve().parents[1] / "frontend" / "index.html").read_text())

    def handle_starttag(self, tag, attrs):
        item = (tag, dict(attrs))
        self.elements.append((item, tuple(self.stack)))
        if tag not in self.void:
            self.stack.append(item)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def by_id(self, identifier):
        return next((attrs, parents) for (_, attrs), parents in self.elements if attrs.get("id") == identifier)


def test_assistant_control_is_in_a_page_header_and_views_have_action_slots():
    markup = FrontendMarkup()
    attrs, parents = markup.by_id("open-assistant")
    assert attrs["aria-controls"] == "assistant-drawer"
    assert any("page-heading" in parent.get("class", "").split() for _, parent in parents)

    views_with_actions = {
        parent["id"]
        for (_, attrs), parents in markup.elements if "heading-actions" in attrs.get("class", "").split()
        for tag, parent in parents if tag == "section" and parent.get("id", "").endswith("-view")
    }
    assert views_with_actions == {"library-view", "dossiers-view", "settings-view", "admin-view"}
