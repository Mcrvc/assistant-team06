"""CV PDF text extraction and Job Profile parsing (URL fetch + HTML/text cleanup)."""
from __future__ import annotations

import io
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from assistant.ai import (
    AiError,
    AiResponseError,
    AiTimeoutError,
    AiUnavailableError,
    ContextChunk,
    _readable_text,
)
from assistant.interview_schemas import JobProfile
from assistant.interviews import InterviewError

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_CV_CHARS = 20_000
MAX_JOB_CHARS = 12_000
MAX_JOB_PAGE_BYTES = 3 * 1024 * 1024
JOB_FETCH_TIMEOUT_S = 8.0
# Text typed next to a link that is long enough to stand on its own when the
# link itself cannot be read (e.g. "Link: https://..." is not enough).
MIN_TEXT_BESIDE_LINK = 40

_HTML_TAG_RE = re.compile(
    r"<(?:!doctype|html|head|body|div|p|br|span|ul|ol|li|h[1-6]|section|article|table|tr|td|th|script|style|a)\b[^>]*>",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_URL_TRAILING_PUNCT = ").,;:!?]}'\""
_JSONLD_RE = re.compile(
    r"<script[^>]*type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain")
# Many job boards refuse obvious bot user agents (403/999), so present a
# normal browser request.
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}


_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(r"(?:\+?\d[\d .()-]{7,}\d)")
_YEAR_RE = re.compile(r"\b(?:19[5-9]\d|20[0-4]\d)\b")
# Section headings and common CV words. English single words; Vietnamese as
# whole phrases (accents removed) because single syllables are too common.
_CV_WORDS = frozenset({
    "experience", "education", "skills", "skill", "projects", "project", "summary", "objective",
    "profile", "certifications", "certificate", "languages", "references", "employment",
    "internship", "university", "college", "degree", "bachelor", "gpa", "responsibilities",
    "achievements", "awards", "contact", "email", "phone", "linkedin", "github", "developer",
    "engineer", "intern", "manager", "student",
})
_CV_PHRASES_VI = (
    "kinh nghiem", "hoc van", "ky nang", "du an", "muc tieu", "chung chi", "lien he",
    "dai hoc", "sinh vien", "thuc tap", "cong viec", "thong tin ca nhan",
)


def _ascii_fold(word: str) -> str:
    import unicodedata
    folded = unicodedata.normalize("NFD", word.casefold().replace("đ", "d"))
    return "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")


def looks_like_cv_text(text: str) -> bool:
    """Cheap check that extracted PDF text is real prose that could be a CV.

    Rejects random characters, repeated filler and documents with no CV signal.
    It is a heuristic, not an AI classifier: the aim is to stop obvious junk.
    """
    words = [w for w in _WORD_RE.findall(text) if len(w) >= 2]
    if len(words) < 4:
        return False
    visible = sum(1 for ch in text if not ch.isspace())
    letters = sum(len(w) for w in _WORD_RE.findall(text))
    if visible == 0 or letters / visible < 0.5:
        return False  # mostly digits/symbols
    folded = [_ascii_fold(w) for w in words]
    if len(set(folded)) / len(folded) < 0.3:
        return False  # the same few tokens repeated
    vowels = set("aeiouy")
    wordlike = [w for w in folded if 2 <= len(w) <= 20 and vowels & set(w)
                and not re.search(r"[^aeiouy]{6,}", w)]
    if len(wordlike) / len(folded) < 0.6:
        return False  # keyboard mashing / random letters
    joined = " " + " ".join(folded) + " "
    cv_terms = len({w for w in folded if w in _CV_WORDS}) + sum(
        f" {phrase} " in joined for phrase in _CV_PHRASES_VI)
    signals = sum((
        bool(_EMAIL_RE.search(text)),
        bool(_PHONE_RE.search(text)),
        bool(_YEAR_RE.search(text)),
        cv_terms >= 2,
    ))
    return signals >= 1


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def extract_pdf_text(
    data: bytes,
    *,
    max_bytes: int = MAX_PDF_BYTES,
    max_chars: int = MAX_CV_CHARS,
) -> tuple[str, bool]:
    """Extract readable text from an uploaded PDF file.

    Returns ``(text, truncated)`` or raises ``InterviewError(400, ...)``.
    """
    if not data:
        raise InterviewError(400, "empty_pdf", "Uploaded PDF file is empty. Please upload a valid PDF or paste your CV text.")
    if len(data) > max_bytes:
        raise InterviewError(400, "pdf_too_large", "PDF file exceeds the 5 MB limit. Please upload a smaller file or paste your CV text.")
    if not data.lstrip().startswith(b"%PDF-"):
        raise InterviewError(400, "invalid_pdf", "Invalid PDF file. Please upload a valid .pdf file or paste your CV text.")

    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency misconfiguration
        raise InterviewError(503, "pdf_parser_unavailable", "PDF parser is not installed on the server.") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise ValueError("Encrypted PDF")
            except Exception as exc:
                raise InterviewError(
                    400,
                    "pdf_unreadable",
                    "This PDF is password-protected. Please unlock it or paste your CV text instead.",
                ) from exc
        pages = [page.extract_text() or "" for page in reader.pages]
    except InterviewError:
        raise
    except Exception as exc:
        raise InterviewError(
            400,
            "pdf_unreadable",
            "Could not read this PDF file. Please check the file or paste your CV text instead.",
        ) from exc

    text = _normalize_whitespace("\n\n".join(pages))
    if not text:
        raise InterviewError(
            400,
            "pdf_no_text",
            "No selectable text found in this PDF (it may be a scanned image). Please paste your CV text instead.",
        )
    if not looks_like_cv_text(text[:max_chars]):
        raise InterviewError(
            400,
            "pdf_not_cv",
            "This PDF does not look like a CV. Please upload your CV, or paste your CV text instead.",
        )
    truncated = len(text) > max_chars
    return text[:max_chars], truncated


def _is_public_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> str:
    """Ensure ``url`` is an external http(s) URL and not an internal/private target."""
    candidate = url.strip()
    parts = urlsplit(candidate)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise InterviewError(
            400,
            "invalid_job_url",
            "Invalid job URL. Please use an http(s) link or paste the job description manually.",
        )
    if parts.username or parts.password:
        raise InterviewError(
            400,
            "invalid_job_url",
            "Job URLs with embedded credentials are not allowed. Please paste the job description manually.",
        )

    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or any(host.endswith(suffix) for suffix in _BLOCKED_HOST_SUFFIXES):
        raise InterviewError(
            400,
            "invalid_job_url",
            "Internal or local URLs are not allowed. Please paste the job description manually.",
        )

    try:
        ipaddress.ip_address(host)
    except ValueError:
        port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise InterviewError(
                400,
                "job_profile_unreadable",
                "Could not reach that job link. Please copy and paste the job description manually.",
            ) from exc
        resolved_ips = {info[4][0].split("%", 1)[0] for info in infos if info[4]}
        if not resolved_ips or any(not _is_public_ip(ip) for ip in resolved_ips):
            raise InterviewError(
                400,
                "invalid_job_url",
                "Internal or private URLs are not allowed. Please paste the job description manually.",
            )
    else:
        if not _is_public_ip(host):
            raise InterviewError(
                400,
                "invalid_job_url",
                "Internal or private URLs are not allowed. Please paste the job description manually.",
            )

    return candidate


def clean_job_text(raw: str, *, max_chars: int = MAX_JOB_CHARS) -> str:
    """Strip HTML tags/scripts when present, normalize whitespace, and truncate."""
    text = raw.strip()
    if not text:
        return ""
    if _HTML_TAG_RE.search(text):
        text = _readable_text(text, max_chars)
    text = _normalize_whitespace(text)
    return text[:max_chars]


def _jsonld_nodes(data):
    """Yield every dict inside a JSON-LD document (lists and @graph included)."""
    if isinstance(data, list):
        for entry in data:
            yield from _jsonld_nodes(entry)
    elif isinstance(data, dict):
        yield data
        if "@graph" in data:
            yield from _jsonld_nodes(data["@graph"])


def _jsonld_text(value) -> str:
    if isinstance(value, str):
        return _readable_text(value, MAX_JOB_CHARS) if _HTML_TAG_RE.search(value) else value
    if isinstance(value, list):
        return "\n".join(t for t in (_jsonld_text(v) for v in value) if t)
    if isinstance(value, dict):
        return _jsonld_text(value.get("name") or value.get("description") or "")
    return ""


def _job_posting_text(html: str) -> str:
    """Readable text of a schema.org JobPosting embedded as JSON-LD, if any.

    Most job boards (LinkedIn guest pages, TopCV, ITviec, Indeed, ...) embed
    the full posting this way even when the visible page is rendered by JS.
    """
    for block in _JSONLD_RE.findall(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in _jsonld_nodes(data):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if "JobPosting" not in kinds:
                continue
            parts = []
            for key, label in (("title", ""), ("hiringOrganization", "Company: "),
                               ("employmentType", "Employment type: "),
                               ("description", ""), ("responsibilities", "Responsibilities: "),
                               ("qualifications", "Qualifications: "), ("skills", "Skills: "),
                               ("experienceRequirements", "Experience: ")):
                text = _jsonld_text(node.get(key)).strip()
                if text:
                    parts.append(f"{label}{text}")
            joined = _normalize_whitespace("\n\n".join(parts))
            if joined:
                return joined
    return ""


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-check every redirect target so a public link cannot bounce inward."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SafeRedirectHandler)


def fetch_page(url: str, *, timeout_s: float = JOB_FETCH_TIMEOUT_S) -> ContextChunk:
    """Fetch one job posting page once (no retry) and return its readable text."""
    request = urllib.request.Request(url, headers=_BROWSER_HEADERS, method="GET")
    try:
        with _OPENER.open(request, timeout=timeout_s) as response:
            content_type = response.headers.get("Content-Type", "")
            if not any(k in content_type for k in ("text", "html", "xml", "json")):
                raise AiResponseError(f"job link returned {content_type or 'unknown'} - not a text page")
            charset = response.headers.get_content_charset() or "utf-8"
            html = response.read(MAX_JOB_PAGE_BYTES).decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise AiUnavailableError(f"job link failed: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise AiUnavailableError(f"job link failed: {exc.reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise AiTimeoutError("job link timed out") from exc
    except LookupError as exc:  # unknown charset
        raise AiResponseError("job link used an unknown text encoding") from exc

    text = _job_posting_text(html) or _readable_text(html, MAX_JOB_CHARS)
    if len(text) < 40:
        raise AiResponseError("job link produced no readable text")
    return ContextChunk(text=text, source=url, score=1.0)


def _split_link(raw: str) -> tuple[str, str] | None:
    """Find the first http(s) link in plain text: ``(url, remaining_text)``."""
    match = _URL_RE.search(raw)
    if not match:
        return None
    url = match.group(0).rstrip(_URL_TRAILING_PUNCT)
    rest = raw[:match.start()] + " " + raw[match.start() + len(url):]
    return url, _normalize_whitespace(rest)


def parse_job_profile(job_profile: JobProfile, *, timeout_s: float = JOB_FETCH_TIMEOUT_S) -> JobProfile:
    """Resolve a JobProfile's ``description`` (URL, HTML, or plain text) into clean text.

    A link may be pasted alone or together with other text. The page is read
    and combined with that text; when the page cannot be read, the typed text
    is used instead if it is long enough on its own.
    """
    raw_desc = (job_profile.description or "").strip()
    if not raw_desc:
        return job_profile

    link = None if _HTML_TAG_RE.search(raw_desc) else _split_link(raw_desc)
    if link:
        url, rest = link
        has_own_text = len(rest) >= MIN_TEXT_BESIDE_LINK
        try:
            safe_url = validate_public_url(url)
        except InterviewError:
            # A long description that merely mentions an unusable link is
            # still a valid description: keep the text, never fetch the link.
            if not has_own_text:
                raise
            safe_url = None
        fetched = ""
        if safe_url:
            try:
                fetched = _normalize_whitespace(fetch_page(safe_url, timeout_s=timeout_s).text)
            except AiError as exc:
                if not has_own_text:
                    raise InterviewError(
                        400,
                        "job_profile_unreadable",
                        "Could not read content from that job link (the site may block automatic "
                        "reading). Please copy and paste the job description manually.",
                    ) from exc
        # A short label next to the link ("Job link:") is noise, not content.
        own_text = rest if has_own_text else ""
        cleaned = "\n\n".join(part for part in (own_text, fetched) if part)[:MAX_JOB_CHARS]
    else:
        cleaned = clean_job_text(raw_desc, max_chars=MAX_JOB_CHARS)

    if not cleaned and not job_profile.title.strip():
        raise InterviewError(
            400,
            "job_profile_unreadable",
            "Could not extract readable job description text. Please paste the job description manually.",
        )

    return job_profile.model_copy(update={"description": cleaned})
