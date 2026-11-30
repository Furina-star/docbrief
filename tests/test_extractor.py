"""Unit tests for document and URL text extraction."""

import io

import docx
import httpx
import pymupdf
import pytest

import extractor
from extractor import DocumentData, ExtractionError, extract_from_bytes, extract_from_text, extract_from_url


# Build an in-memory PDF with optional text for testing PDF extraction.
def _make_pdf_bytes(text: str = "") -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = pdf.tobytes()
    pdf.close()
    return data


# Build an in-memory DOCX containing both a paragraph and a table.
def _make_docx_bytes(paragraph: str, cell_text: str) -> bytes:
    document = docx.Document()
    document.add_paragraph(paragraph)
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = cell_text
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


# Verify plain text files are decoded and word stats are calculated.
def test_extract_txt_bytes():
    raw = b"Neural networks learn layered representations from raw data."
    doc = extract_from_bytes("notes.txt", raw)

    assert isinstance(doc, DocumentData)
    assert doc.title == "notes.txt"
    assert "Neural networks" in doc.text
    assert doc.pages is None
    assert doc.words == 8
    assert doc.read_minutes == 1


# Verify PDF extraction reads page text and reports page count.
def test_extract_pdf_bytes():
    pdf_bytes = _make_pdf_bytes("Attention is all you need for sequence modeling.")
    doc = extract_from_bytes("paper.pdf", pdf_bytes)

    assert doc.title == "paper.pdf"
    assert "Attention is all you need" in doc.text
    assert doc.pages == 1
    assert doc.words >= 7


# Verify blank or scanned image-only PDFs raise a helpful ExtractionError.
def test_extract_empty_pdf_raises():
    blank_pdf = _make_pdf_bytes("")

    with pytest.raises(ExtractionError, match="(?i)empty|scanned|no readable text"):
        extract_from_bytes("scan.pdf", blank_pdf)


# Verify DOCX extraction captures both body paragraphs and table cells.
def test_extract_docx_bytes():
    docx_bytes = _make_docx_bytes("Quarterly revenue grew 18 percent.", "Region: APAC")
    doc = extract_from_bytes("report.docx", docx_bytes)

    assert "Quarterly revenue grew 18 percent." in doc.text
    assert "Region: APAC" in doc.text
    assert doc.pages is None


# Verify unsupported file extensions are rejected cleanly.
def test_extract_unsupported_extension_raises():
    with pytest.raises(ExtractionError, match="(?i)unsupported"):
        extract_from_bytes("archive.zip", b"PK\x03\x04")


# Verify non-HTTP(S) URLs are rejected to block local file reads.
def test_extract_url_rejects_non_http_scheme():
    with pytest.raises(ExtractionError, match="(?i)http"):
        extract_from_url("file:///etc/passwd")


# Serve canned responses and fake DNS so URL tests never touch the network.
@pytest.fixture
def web(monkeypatch):
    routes: dict[str, httpx.Response] = {}
    hosts = {"example.com": "93.184.216.34", "intranet.test": "10.0.0.5"}
    seen: list[str] = []

    def handler(request):
        seen.append(str(request.url))
        return routes[str(request.url)]

    def resolve(host, port, *args, **kwargs):
        return [(2, 1, 6, "", (hosts.get(host, host), port))]

    monkeypatch.setattr(extractor.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(
        extractor, "_make_client",
        lambda timeout: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return routes, seen


# Verify HTML pages strip scripts and navigation while keeping main article text.
def test_extract_url_html_strips_noise(web):
    html = (
        "<html><head><title>Fast Python</title><script>alert(1)</script></head>"
        "<body><nav>Home About</nav>"
        "<article><h1>Fast Python</h1><p>Keep modules small and clear.</p></article>"
        "<footer>Copyright</footer></body></html>"
    )
    web[0]["https://example.com/fast-python"] = httpx.Response(200, html=html)

    doc = extract_from_url("https://example.com/fast-python")

    assert doc.title == "Fast Python"
    assert "Keep modules small and clear." in doc.text
    assert "alert(1)" not in doc.text
    assert "Home About" not in doc.text


# Verify URLs serving PDF content route through the PDF extractor.
def test_extract_url_remote_pdf(web):
    web[0]["https://example.com/files/study.pdf"] = httpx.Response(
        200,
        content=_make_pdf_bytes("Remote PDF content with citation [1]."),
        headers={"content-type": "application/pdf"},
    )

    doc = extract_from_url("https://example.com/files/study.pdf")

    assert doc.title == "study.pdf"
    assert "Remote PDF content" in doc.text
    assert doc.pages == 1


# Verify oversized remote responses are rejected before parsing.
def test_extract_url_oversized_raises(web):
    web[0]["https://example.com/huge.txt"] = httpx.Response(200, content=b"a" * 100)

    with pytest.raises(ExtractionError, match="(?i)too large"):
        extract_from_url("https://example.com/huge.txt", max_bytes=50)


# Verify the download stops at the limit instead of reading the whole body first.
def test_extract_url_stops_downloading_at_limit(web):
    sent = []

    def body():
        for _ in range(1000):
            sent.append(1)
            yield b"a" * 65536

    web[0]["https://example.com/endless.txt"] = httpx.Response(200, content=body())

    with pytest.raises(ExtractionError, match="(?i)too large"):
        extract_from_url("https://example.com/endless.txt", max_bytes=100_000)
    assert len(sent) < 10


# Verify addresses on the host or its private network are never requested.
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8501/",
        "http://localhost.localdomain.invalid@127.0.0.1/",
        "http://10.0.0.5/admin",
        "http://intranet.test/",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://100.64.0.1/",
    ],
)
def test_extract_url_blocks_internal_addresses(web, url):
    with pytest.raises(ExtractionError, match="(?i)public"):
        extract_from_url(url)
    assert web[1] == []


# Verify a public page cannot redirect the fetch to an internal address.
def test_extract_url_blocks_redirect_to_internal_address(web):
    web[0]["https://example.com/go"] = httpx.Response(
        302, headers={"location": "http://127.0.0.1/secret"}
    )

    with pytest.raises(ExtractionError, match="(?i)public"):
        extract_from_url("https://example.com/go")
    assert web[1] == ["https://example.com/go"]


# Verify ordinary relative redirects are still followed.
def test_extract_url_follows_public_redirect(web):
    web[0]["https://example.com/old"] = httpx.Response(301, headers={"location": "/new.txt"})
    web[0]["https://example.com/new.txt"] = httpx.Response(200, text="Moved here.")

    assert extract_from_url("https://example.com/old").text == "Moved here."


# Verify redirect loops end with an error.
def test_extract_url_redirect_loop_raises(web):
    web[0]["https://example.com/loop"] = httpx.Response(302, headers={"location": "/loop"})

    with pytest.raises(ExtractionError, match="(?i)redirect"):
        extract_from_url("https://example.com/loop")


# Verify a host that re-resolves to an internal address after the check is rejected.
def test_extract_url_blocks_rebound_connection(web):
    class Stream:
        def get_extra_info(self, name):
            return ("127.0.0.1", 80) if name == "server_addr" else None

    web[0]["http://example.com/"] = httpx.Response(
        200, text="internal", extensions={"network_stream": Stream()}
    )

    with pytest.raises(ExtractionError, match="(?i)public"):
        extract_from_url("http://example.com/")


# Verify pasted text becomes a document with reading stats.
def test_extract_from_text():
    doc = extract_from_text("one two three")

    assert (doc.title, doc.words) == ("Pasted text", 3)


# Verify a scanned PDF keeps its bytes so the model can read the page images.
def test_extract_scanned_pdf_keeps_bytes():
    pdf = pymupdf.open()
    page = pdf.new_page()
    pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20))
    pixels.clear_with(128)
    page.insert_image(pymupdf.Rect(0, 0, 200, 200), pixmap=pixels)
    data = pdf.tobytes()
    pdf.close()

    doc = extract_from_bytes("scan.pdf", data)

    assert (doc.text, doc.pages, doc.pdf_bytes) == ("", 1, data)
