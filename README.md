<h1 align="center">Docbrief</h1>

<p align="center">
  <a href="https://furina-docbrief.streamlit.app/">
    <img src="https://img.shields.io/badge/Live_Demo-Streamlit-FF4B4B?logo=streamlit&logoColor=white" alt="Live Demo">
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white" alt="Python 3.11+">
  </a>
  <a href="https://ai.google.dev/">
    <img src="https://img.shields.io/badge/Gemini-2.5_Flash-4285F4?logo=googlegemini&logoColor=white" alt="Gemini 2.5 Flash">
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License">
  </a>
</p>

<p align="center">
  Fast Python web app that reads documents, web pages, and pasted text, streams a TL;DR, summary, key terms, and citations, and answers follow-up questions.
</p>

<p align="center">
  <strong>Live site:</strong> <a href="https://furina-docbrief.streamlit.app/">furina-docbrief.streamlit.app</a>
</p>

<p align="center">
  <img src="docs/screenshots/brief.png" alt="Docbrief showing the TL;DR and summary of a report" width="900">
</p>

## Overview

`docbrief` takes a file, a web link, or pasted text and streams a structured reading brief using Google's free Gemini API tier. You can then ask questions about the document. Citations are included only when the source document actually contains them.

## Features

- **Three inputs**: upload `.pdf`, `.docx`, `.txt`, `.md`, or `.csv` files, enter a link to a document or web article, or paste text.
- **No extra clicks**: analysis starts as soon as the input is in.
- **Streamed brief**: TL;DR, summary, key terms, and conditional citations appear as Gemini writes them.
- **Follow-up questions**: ask about the document from the box at the bottom of the page.
- **Scanned PDFs**: PDFs without a text layer are sent to Gemini, which reads the page images.
- **Brief options**: choose a short, standard, or detailed brief and the output language.
- **Keyword ranking**: word frequency and TF-IDF tables computed locally, with the full bag of words one click away.
- **Rate-limit friendly**: falls back to `gemini-3.5-flash-lite` when `gemini-2.5-flash` is busy or rate limited, and reuses finished briefs.
- **Exportable**: download the brief as a `.md` file or inspect the extracted source text.
- **Dark and light themes**: monochrome layout that works on desktop and mobile.

## Screenshots

| Start | Follow-up questions |
|:---:|:---:|
| ![Welcome screen](docs/screenshots/welcome.png) | ![A question answered from the document](docs/screenshots/ask.png) |
| **Keywords** | **Light mode** |
| ![Keyword frequency table](docs/screenshots/keywords.png) | ![Brief in light mode](docs/screenshots/light.png) |

## Quickstart

### 1. Clone the repo

```bash
git clone https://github.com/Furina-star/docbrief.git
cd docbrief
```

### 2. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Add a free Gemini API key

Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey), then copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Set `GEMINI_API_KEY` inside `.env`:

```env
GEMINI_API_KEY=api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

### 4. Run the app

```bash
streamlit run app.py
```

## Project Layout

```text
docbrief/
├── app.py                  # Streamlit UI: inputs, tabs, follow-up chat, export
├── extractor.py            # PDF, DOCX, TXT/MD, pasted text, and safe URL fetching
├── analyzer.py             # Gemini prompts, streaming, and model fallback
├── keywords.py             # Local bag-of-words, frequency ranking, and TF-IDF
├── styles.py               # JetBrains Mono styling, themes, and mobile CSS
├── .streamlit/config.toml  # Default dark monochrome theme and upload limit
├── docs/screenshots/       # Images used in this README
├── tests/                  # Tests for extraction, analysis, keywords, and the UI
├── TROUBLESHOOT.md         # Common problems and fixes
├── requirements.txt
├── .env.example
└── LICENSE
```

## Running Tests

```bash
pip install pytest
pytest -v
```

## Notes

- The URL input only fetches public web addresses. Localhost, private network, and cloud metadata addresses are refused, including through redirects.
- Files and downloads are limited to 20 MB. Only the first 400,000 characters of a long document are analyzed, and the app says so when this happens.
- Follow-up questions send the document and the last six exchanges to Gemini, so each question counts against your quota.
- See [TROUBLESHOOT.md](TROUBLESHOOT.md) if something does not work.

## License

MIT — see [LICENSE](LICENSE).
