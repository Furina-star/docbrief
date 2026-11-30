"""Behaviour tests for the Streamlit interface, run headless with a fake model and fetcher."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import analyzer
import extractor
import keywords

BRIEF = "> **TL;DR:** Short.\n\n## Summary\nBody."
SOURCE = "Solar panels convert sunlight. Solar farms scale solar output."


# Replace the network and the model, and start every test with empty caches.
@pytest.fixture
def calls(monkeypatch):
    st.cache_data.clear()
    st.cache_resource.clear()
    seen = {"analysis": 0, "keywords": 0, "options": []}

    def fake_stream(doc, **kwargs):
        seen["analysis"] += 1
        seen["options"].append((kwargs["length"], kwargs["language"]))
        yield BRIEF

    def fake_url(url):
        return extractor.extract_from_bytes("notes.txt", SOURCE.encode())

    real_keywords = keywords.keywords_markdown

    def counted_keywords(text, *args):
        seen["keywords"] += 1
        return real_keywords(text, *args)

    monkeypatch.setattr(analyzer, "stream_analysis", fake_stream)
    monkeypatch.setattr(extractor, "extract_from_url", fake_url)
    monkeypatch.setattr(keywords, "keywords_markdown", counted_keywords)
    return seen


# Analyze a URL through the sidebar and return the finished app.
def _analyze_url() -> AppTest:
    app = AppTest.from_file("../app.py", default_timeout=15).run()
    app.sidebar.radio[0].set_value("URL").run()
    app.sidebar.text_input[0].set_value("https://example.com/a").run()
    return app


# Verify reruns such as the theme toggle do not recompute the keyword tables.
def test_rerun_does_not_recompute_keywords(calls):
    app = _analyze_url()
    app.sidebar.toggle[0].set_value(True).run()
    app.run()

    assert not app.exception
    assert calls["keywords"] == 1


# Verify the reader is told when only part of a long document was analyzed.
def test_long_document_shows_truncation_notice(calls, monkeypatch):
    monkeypatch.setattr(analyzer, "MAX_INPUT_CHARS", 20)

    app = _analyze_url()

    assert any("first 20 characters" in item.value for item in app.info)


# Verify a URL is analyzed as soon as it is entered and the result is split into tabs.
def test_url_is_analyzed_without_a_button_and_shown_in_tabs(calls):
    app = _analyze_url()

    assert not app.exception
    assert calls["analysis"] == 1
    assert [tab.label for tab in app.tabs] == ["Brief", "Keywords", "Source"]


# Verify pasted text is accepted as a third input.
def test_pasted_text_is_analyzed(calls):
    app = AppTest.from_file("../app.py", default_timeout=15).run()
    app.sidebar.radio[0].set_value("Text").run()
    app.sidebar.text_area[0].set_value(SOURCE).run()

    assert not app.exception
    assert calls["analysis"] == 1
    assert any(item.value == "# Pasted text" for item in app.markdown)


# Verify changing an option makes a new brief but unrelated reruns do not.
def test_options_reanalyze_but_theme_toggle_does_not(calls):
    app = _analyze_url()
    app.sidebar.toggle[0].set_value(True).run()
    assert calls["analysis"] == 1

    app.sidebar.selectbox[0].set_value("Short").run()
    app.sidebar.selectbox[1].set_value("Spanish").run()

    assert calls["options"] == [
        ("Standard", analyzer.SAME_LANGUAGE),
        ("Short", analyzer.SAME_LANGUAGE),
        ("Short", "Spanish"),
    ]


# Verify a failed analysis can be retried without re-entering the input.
def test_failed_analysis_offers_retry(calls, monkeypatch):
    working = analyzer.stream_analysis

    def failing(doc, **kwargs):
        raise analyzer.AnalysisError("Service is temporarily busy.")

    monkeypatch.setattr(analyzer, "stream_analysis", failing)
    app = _analyze_url()
    assert app.error[0].value == "Service is temporarily busy."

    monkeypatch.setattr(analyzer, "stream_analysis", working)
    app.button(key="retry").click().run()

    assert not app.error
    assert calls["analysis"] == 1


# Verify follow-up questions are answered, kept across reruns and never re-run the brief.
def test_follow_up_question_is_answered_and_kept(calls, monkeypatch):
    histories = []

    def fake_answer(doc, history, question, **kwargs):
        histories.append(list(history))
        yield f"Answer to {question}"

    monkeypatch.setattr(analyzer, "stream_answer", fake_answer)
    app = _analyze_url()
    app.chat_input[0].set_value("first?").run()
    app.chat_input[0].set_value("second?").run()
    app.run()

    assert not app.exception
    assert calls["analysis"] == 1
    assert histories == [[], [("first?", "Answer to first?")]]
    shown = [item.value for item in app.markdown]
    assert "Answer to first?" in shown and "Answer to second?" in shown


# Verify a new document starts a new conversation.
def test_new_document_clears_the_conversation(calls, monkeypatch):
    monkeypatch.setattr(analyzer, "stream_answer", lambda *a, **k: iter(["Old answer"]))
    app = _analyze_url()
    app.chat_input[0].set_value("first?").run()
    app.sidebar.text_input[0].set_value("https://example.com/b").run()

    assert not any(item.value == "Old answer" for item in app.markdown)


# Verify the question box only appears once there is a document to ask about.
def test_no_question_box_before_a_document(calls):
    app = AppTest.from_file("../app.py", default_timeout=15).run()

    assert not app.chat_input
