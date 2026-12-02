"""
Loaders that fetch text from external sources so it can be added to the RAG index.

Every loader returns plain text. Feed it to SimpleRAG.add_document(name, text).
"""

import io  # In-memory byte streams (for PDFs downloaded from a URL)
import json  # Pretty-printing JSON API responses
import requests  # HTTP requests
from bs4 import BeautifulSoup  # HTML parsing
from pypdf import PdfReader  # PDF text extraction

HEADERS = {"User-Agent": "rag-demo/1.0"}  # Some sites reject requests with no User-Agent
TIMEOUT = 20  # Seconds to wait before giving up on a request


def load_webpage(url):
    """Download a web page and return its readable text (scripts, nav and styling removed)."""
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()  # Raise on 4xx/5xx instead of indexing an error page
    soup = BeautifulSoup(resp.text, "html.parser")
    # Drop elements that are not article content
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    # Collapse blank lines left behind by the removed elements
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def load_pdf_bytes(data):
    """Extract text from PDF bytes (an upload, or a downloaded file)."""
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def load_pdf_url(url):
    """Download a PDF from a URL and extract its text."""
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    return load_pdf_bytes(resp.content)


def load_json_api(url, params=None, headers=None):
    """Call a JSON REST API and return the response as indented text."""
    merged_headers = {**HEADERS, **(headers or {})}  # Caller can add e.g. an Authorization header
    resp = requests.get(url, params=params, headers=merged_headers, timeout=TIMEOUT)
    resp.raise_for_status()
    return json.dumps(resp.json(), indent=2, ensure_ascii=False)


def load_source(source):
    """Pick the right loader from the source string (URL ending in .pdf, other URL, or local file)."""
    if source.lower().startswith(("http://", "https://")):
        if source.lower().split("?")[0].endswith(".pdf"):
            return load_pdf_url(source)
        return load_webpage(source)
    # Otherwise treat it as a local file path
    if source.lower().endswith(".pdf"):
        with open(source, "rb") as f:
            return load_pdf_bytes(f.read())
    with open(source, encoding="utf-8") as f:
        return f.read()
