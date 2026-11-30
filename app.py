"""Streamlit web interface for uploading or fetching documents and streaming briefs."""

from collections.abc import Callable
import hashlib
import os
from pathlib import Path
import re
import threading

from dotenv import load_dotenv
import streamlit as st

from analyzer import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    LANGUAGES,
    LENGTHS,
    MAX_INPUT_CHARS,
    AnalysisError,
    stream_analysis,
    stream_answer,
)
from extractor import (
    DocumentData,
    ExtractionError,
    extract_from_bytes,
    extract_from_text,
    extract_from_url,
)
from keywords import bag_of_words_text, keywords_markdown, tfidf_markdown
from styles import get_custom_css

load_dotenv()


# Read a setting from Streamlit secrets first, then fall back to environment variables.
def _get_setting(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()


# Cache file parsing so Streamlit reruns do not re-parse the same upload.
@st.cache_data(show_spinner=False, max_entries=8, ttl=3600)
def _load_uploaded_file(filename: str, raw_bytes: bytes) -> DocumentData:
    return extract_from_bytes(filename, raw_bytes)


# Cache URL fetching and extraction so reruns do not re-download remote pages.
@st.cache_data(show_spinner=False, max_entries=32, ttl=600)
def _load_url(url: str) -> DocumentData:
    return extract_from_url(url)


# Compute the keyword tables once per document instead of on every rerun.
@st.cache_data(show_spinner=False, max_entries=32)
def _keyword_report(text: str) -> tuple[str, str]:
    sections = (keywords_markdown(text), tfidf_markdown(text))
    keywords_md = "\n\n".join(section for section in sections if section)
    return keywords_md, bag_of_words_text(text) if keywords_md else ""


MAX_CACHED_BRIEFS = 200


# Shared in-memory store of finished briefs, so re-analyzing a document costs no API call.
@st.cache_resource(show_spinner=False)
def _brief_cache() -> tuple[dict[str, str], threading.Lock]:
    return {}, threading.Lock()


# Hash a sequence of strings and bytes into one stable key.
def _digest(*parts: str | bytes) -> str:
    digest = hashlib.sha256()
    for part in parts:
        data = part.encode("utf-8") if isinstance(part, str) else part
        digest.update(len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


# Look up a previously generated brief for this document, if any.
def _cached_brief(key: str) -> str | None:
    cache, lock = _brief_cache()
    with lock:
        return cache.get(key)


# Save a finished brief, dropping the oldest entries once the cache is full.
def _remember_brief(key: str, result: str) -> None:
    cache, lock = _brief_cache()
    with lock:
        cache[key] = result
        while len(cache) > MAX_CACHED_BRIEFS:
            cache.pop(next(iter(cache)))


# Format compact document metadata for display in the header and sidebar.
def _format_stats(doc: DocumentData) -> str:
    parts = []
    if doc.pages is not None:
        unit = "pg" if doc.pages == 1 else "pgs"
        parts.append(f"{doc.pages} {unit}")
    if doc.pdf_bytes is not None:
        return " · ".join([*parts, "scanned"])
    parts.append(f"{doc.words:,} words")
    parts.append(f"~{doc.read_minutes} min read")
    return " · ".join(parts)


# Tell the reader when only the start of a long document reaches the model.
def _show_truncation_notice(doc: DocumentData) -> None:
    if len(doc.text) > MAX_INPUT_CHARS:
        st.info(
            f"This document is long: the brief covers only the first {MAX_INPUT_CHARS:,} characters."
        )


# Build a clean filename for downloading the generated Markdown brief.
def _export_filename(title: str) -> str:
    stem = Path(title).stem or "document"
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-").lower()
    return f"{safe or 'document'}-brief.md"


# Render the sidebar and return the chosen input (if any), brief options and theme.
def _render_sidebar() -> tuple[tuple | None, str, str, bool]:
    with st.sidebar:
        st.markdown("### Docbrief")
        st.caption("TL;DR, summary, key terms & citations.")

        mode = st.radio(
            "Input source",
            ["Upload", "URL", "Text"],
            horizontal=True,
            label_visibility="collapsed",
        )

        source: tuple | None = None
        if mode == "Upload":
            uploaded = st.file_uploader(
                "Drop a document",
                type=["pdf", "docx", "txt", "md", "markdown", "csv"],
                label_visibility="collapsed",
            )
            if uploaded is not None:
                source = (mode, uploaded.name, uploaded.getvalue())
        elif mode == "URL":
            url = st.text_input(
                "Document or article URL",
                placeholder="https://example.com/document.pdf",
                label_visibility="collapsed",
            ).strip()
            if url:
                source = (mode, url)
        else:
            text = st.text_area(
                "Text to analyze",
                placeholder="Paste text here",
                height=180,
                label_visibility="collapsed",
            ).strip()
            # Clicking the button takes focus from the text box, which submits the text.
            st.button("Analyze", type="primary", width="stretch")
            if text:
                source = (mode, text)

        with st.expander("Brief options"):
            length = st.selectbox("Length", list(LENGTHS))
            language = st.selectbox("Language", LANGUAGES)

        st.divider()
        light_mode = st.toggle("Light mode", value=False)

    return source, length, language, light_mode


# Turn the chosen sidebar input into a parsed document.
def _load_document(source: tuple) -> DocumentData:
    mode, *payload = source
    if mode == "Upload":
        return _load_uploaded_file(*payload)
    if mode == "URL":
        return _load_url(*payload)
    return extract_from_text(*payload)


# Render the header and the Brief, Keywords and Source tabs; return the brief text.
def _render_document(doc: DocumentData, produce_brief: Callable[[], str]) -> str:
    st.markdown(f"# {doc.title}")
    st.markdown(
        f'<div class="docbrief-meta">{_format_stats(doc)}</div>',
        unsafe_allow_html=True,
    )
    _show_truncation_notice(doc)
    keywords_md, bag_text = _keyword_report(doc.text)
    brief_tab, keywords_tab, source_tab = st.tabs(["Brief", "Keywords", "Source"])

    # Fill the side tabs first so they are readable while the brief streams.
    with keywords_tab:
        if keywords_md:
            st.markdown(keywords_md)
            with st.expander("Bag of words"):
                st.text(bag_text)
        else:
            st.caption("No keywords found.")
    with source_tab:
        if doc.pdf_bytes is None:
            st.text(doc.text)
        else:
            st.caption("Scanned PDF with no text layer. The brief is read from the page images.")
    with brief_tab:
        brief = produce_brief()
        export = f"# {doc.title}\n\n{brief}\n"
        if keywords_md:
            export += f"\n{keywords_md}\n"
        st.download_button(
            "Download .md",
            data=export,
            file_name=_export_filename(doc.title),
            mime="text/markdown",
            on_click="ignore",
        )
    return brief


# Show a stored brief and hand its text back for export.
def _show_brief(brief: str) -> str:
    st.markdown(brief)
    return brief


# Read the API key and preferred model from settings.
def _model_settings() -> tuple[str, str]:
    configured = _get_setting("GEMINI_MODEL", DEFAULT_MODEL)
    model = configured if configured in AVAILABLE_MODELS else DEFAULT_MODEL
    return _get_setting("GEMINI_API_KEY"), model


# Parse the input, stream or reuse its brief, and remember the result for later reruns.
def _analyze(source: tuple, length: str, language: str) -> None:
    api_key, model = _model_settings()

    with st.spinner("Reading document..."):
        doc = _load_document(source)
    key = _digest(doc.title, doc.text, doc.pdf_bytes or b"", length, language)

    # Stream a new brief, or show the cached one without calling the model.
    def produce() -> str:
        cached = _cached_brief(key)
        if cached is not None:
            return _show_brief(cached)
        brief = st.write_stream(
            stream_analysis(
                doc, api_key=api_key, model=model, length=length, language=language
            )
        )
        if isinstance(brief, str) and brief.strip():
            _remember_brief(key, brief)
        return brief

    brief = _render_document(doc, produce)
    st.session_state["doc"] = doc
    st.session_state["result"] = brief


# Show the conversation under the tabs, with the question box pinned to the bottom.
def _render_chat(doc: DocumentData) -> None:
    history = st.session_state.setdefault("chat", [])
    question = st.chat_input("Ask about this document…")
    for asked, answered in history:
        st.chat_message("user", avatar=":material/person:").markdown(asked)
        st.chat_message("assistant", avatar=":material/description:").markdown(answered)
    if not question:
        return

    st.chat_message("user", avatar=":material/person:").markdown(question)
    api_key, model = _model_settings()
    with st.chat_message("assistant", avatar=":material/description:"):
        try:
            answer = st.write_stream(
                stream_answer(doc, history, question, api_key=api_key, model=model)
            )
        except AnalysisError as exc:
            st.error(str(exc))
            return
    if isinstance(answer, str) and answer.strip():
        history.append((question, answer))


# Describe the app before anything has been analyzed.
def _render_welcome() -> None:
    st.markdown("# Docbrief")
    st.markdown(
        "Drop a **PDF, DOCX, TXT, or Markdown** file, enter a **URL**, or paste **text** "
        "in the sidebar. The brief starts right away."
    )
    st.caption("On mobile, tap the top-left arrow to open the sidebar.")


# Configure the page and analyze whenever the input or the brief options change.
def main() -> None:
    st.set_page_config(
        page_title="Docbrief",
        page_icon="📄",
        layout="centered",
        initial_sidebar_state="expanded",
    )
    source, length, language, light_mode = _render_sidebar()
    st.markdown(get_custom_css(light_mode=light_mode), unsafe_allow_html=True)
    state = st.session_state

    if source is not None:
        signature = _digest(*source, length, language)
        if signature != state.get("signature"):
            for name in ("doc", "result", "error", "chat"):
                state.pop(name, None)
            try:
                _analyze(source, length, language)
            except (ExtractionError, AnalysisError) as exc:
                state["error"] = str(exc)
            else:
                # Recorded only when finished, so an interrupted run starts over.
                state["signature"] = signature
                _render_chat(state["doc"])
                return
            state["signature"] = signature
            # Rerun so the error replaces any half-drawn result.
            st.rerun()

    if "error" in state:
        st.error(state["error"])
        # Forgetting the signature makes the next run analyze the same input again.
        st.button("Try again", key="retry", on_click=lambda: state.pop("signature", None))
    elif "doc" in state:
        _render_document(state["doc"], lambda: _show_brief(state["result"]))
        _render_chat(state["doc"])
    else:
        _render_welcome()


if __name__ == "__main__":
    main()
