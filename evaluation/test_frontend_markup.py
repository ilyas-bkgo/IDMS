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


def test_composer_has_native_mode_controls_one_submit_and_a_hint():
    markup = FrontendMarkup()
    radios = [
        attrs for (tag, attrs), parents in markup.elements
        if tag == "input" and attrs.get("name") == "query-mode"
        and ("form", {"id": "query", "class": "assistant-composer"}) in parents
    ]
    assert {radio["value"] for radio in radios} == {"ask", "search"}
    assert all(radio["type"] == "radio" for radio in radios)
    assert next(radio["value"] for radio in radios if "checked" in radio) == "ask"
    assert markup.by_id("send-query")[0]["type"] == "submit"
    assert markup.by_id("query-mode-hint")
    assert any(tag == "fieldset" and attrs.get("aria-describedby") == "query-mode-hint"
               for (tag, attrs), _ in markup.elements)


def test_answer_markup_supports_citations_copy_and_empty_state():
    markup = FrontendMarkup()
    assert markup.by_id("copy-answer")[0]["type"] == "button"
    assert markup.by_id("answer-citations")[0]["aria-label"] == "Citations"
    assert markup.by_id("answer-text")[0]["dir"] == "auto"
    empty, _ = markup.by_id("no-answer")
    assert empty["role"] == "status" and "hidden" in empty


def test_destructive_confirmation_is_a_labelled_dialog_with_cancel_focused():
    markup = FrontendMarkup()
    dialog, _ = markup.by_id("confirm-action-dialog")
    assert dialog["aria-labelledby"] == "confirm-action-title"
    assert dialog["aria-describedby"] == "confirm-action-description"
    assert markup.by_id("confirm-action-button")[0]["value"] == "confirm"
    assert any(
        tag == "button" and attrs.get("value") == "cancel" and "autofocus" in attrs
        and any(parent.get("id") == "confirm-action-dialog" for _, parent in parents)
        for (tag, attrs), parents in markup.elements
    )


def test_workspace_skip_link_and_pdf_dialog_have_accessible_targets():
    markup = FrontendMarkup()
    target, _ = markup.by_id("workspace-content")
    assert target["tabindex"] == "-1"
    assert any(tag == "a" and attrs.get("href") == "#workspace-content"
               for (tag, attrs), _ in markup.elements)
    preview, _ = markup.by_id("pdf-preview")
    dialog, _ = markup.by_id("preview-dialog")
    assert preview["aria-labelledby"] == dialog["aria-labelledby"] == "pdf-preview-title"
    assert any(tag == "dialog" and attrs == dialog for (tag, attrs), _ in markup.elements)


def test_library_filter_and_assistant_start_are_present():
    markup = FrontendMarkup()
    search, parents = markup.by_id("library-search")
    assert search["type"] == "search"
    assert any(tag == "label" for tag, _ in parents)
    assert markup.by_id("library-no-match")[0]["role"] == "status"
    assert any(parent.get("id") == "assistant-output" for _, parent in markup.by_id("assistant-start")[1])


def test_library_status_filter_has_labelled_native_choices_and_reset():
    markup = FrontendMarkup()
    choices = [
        attrs for (tag, attrs), parents in markup.elements
        if tag == "input" and attrs.get("name") == "library-status"
        and any(parent_tag == "label" for parent_tag, _ in parents)
    ]
    assert {choice["value"] for choice in choices} == {"", "ready", "processing", "failed"}
    assert all(choice["type"] == "radio" for choice in choices)
    assert [choice["value"] for choice in choices if "checked" in choice] == [""]
    assert markup.by_id("reset-library-filters")[0]["type"] == "button"
