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
    seen = {"analysis": 0, "keywords": 0}

    def fake_stream(doc, **kwargs):
        seen["analysis"] += 1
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
    app.sidebar.button[0].click().run()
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
