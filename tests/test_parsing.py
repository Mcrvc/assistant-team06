"""Tests for CV PDF parsing and Job Profile parsing (URL/HTML/text + SSRF)."""
from __future__ import annotations

import socket
from fastapi.testclient import TestClient
import pytest

from assistant.ai import AiResponseError, AiTimeoutError, ContextChunk
from assistant.interview_ai import MockInterviewAI
from assistant.interview_schemas import JobProfile
from assistant.interview_store import SQLAlchemyInterviewRepository
from assistant.interviews import InterviewError, InterviewService
from assistant.parsing import clean_job_text, extract_pdf_text, parse_job_profile, validate_public_url
from assistant.user_api import InMemoryProfileStore
from assistant.web import create_app


def _make_pdf_bytes(text: str = "") -> bytes:
    """Build a minimal valid single-page PDF containing ``text``."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET\n" if text else ""
    stream_bytes = stream.encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Length " + str(len(stream_bytes)).encode() + b" >>\nstream\n" + stream_bytes + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


def _client(tmp_path) -> TestClient:
    service = InterviewService(SQLAlchemyInterviewRepository.local(tmp_path / "parsing.sqlite"), MockInterviewAI())
    app = create_app(
        service=service,
        auth_resolver=lambda _req: "00000000-0000-0000-0000-000000000001",
        profile_store=InMemoryProfileStore(),
    )
    return TestClient(app)


CV_LINE = "Nguyen Van A - Backend Engineer since 2022, skills: Python and SQL"


def test_extract_pdf_text_reads_valid_pdf():
    pdf = _make_pdf_bytes(CV_LINE)
    text, truncated = extract_pdf_text(pdf)
    assert CV_LINE in text
    assert truncated is False


def test_extract_pdf_text_truncates_and_rejects_bad_inputs():
    long_pdf = _make_pdf_bytes(CV_LINE * 3)
    text, truncated = extract_pdf_text(long_pdf, max_chars=60)
    assert len(text) == 60
    assert truncated is True

    with pytest.raises(InterviewError) as exc_empty:
        extract_pdf_text(b"")
    assert exc_empty.value.status == 400

    with pytest.raises(InterviewError) as exc_invalid:
        extract_pdf_text(b"not a pdf")
    assert exc_invalid.value.status == 400

    with pytest.raises(InterviewError) as exc_big:
        extract_pdf_text(b"%PDF-1.4\n" + b"0" * 50, max_bytes=20)
    assert exc_big.value.status == 400

    with pytest.raises(InterviewError) as exc_blank:
        extract_pdf_text(_make_pdf_bytes(""))
    assert exc_blank.value.status == 400
    assert exc_blank.value.code == "pdf_no_text"


@pytest.mark.parametrize("junk", [
    "asdkjfh qwpoeiru zxmcnvb lkjhgf poiuyt mnbvcx qwerty asdfgh zxcvbn",
    "lorem lorem lorem lorem lorem lorem lorem lorem lorem lorem lorem lorem",
    "12345 67890 11111 22222 33333 44444 55555 66666 77777 88888 99999",
    "x7#k2!pq @@ 9zz ## 0x1F &&& *** ~~~ ^^^ %%% $$$ 0101 1010",
    "A" * 100,
    "Mix the flour with two eggs and a cup of milk, then bake the cake for thirty minutes.",
])
def test_extract_pdf_text_rejects_junk_that_is_not_a_cv(junk):
    with pytest.raises(InterviewError) as exc:
        extract_pdf_text(_make_pdf_bytes(junk))
    assert exc.value.status == 400
    assert exc.value.code == "pdf_not_cv"


@pytest.mark.parametrize("cv", [
    "John Tran - Email: john@example.com - Backend Developer at ABC Corp",
    "Tran Bao Anh - Student at HCMUS - Skills: Python, FastAPI - Projects: Yourin",
    "Nguyen Van A - Kinh nghiem: thuc tap Backend - Hoc van: Dai hoc KHTN",
    "Le Thi B - Phone +84 912 345 678 - Marketing intern",
])
def test_extract_pdf_text_accepts_short_real_cvs(cv):
    text, _ = extract_pdf_text(_make_pdf_bytes(cv))
    assert cv in text


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/job",
        "http://localhost:8000/secret",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "http://192.168.1.10/job",
        "http://[::1]/admin",
        "https://user:pass@example.com/job",
    ],
)
def test_validate_public_url_blocks_internal_and_invalid_urls(bad_url: str):
    with pytest.raises(InterviewError) as exc:
        validate_public_url(bad_url)
    assert exc.value.status == 400


def test_validate_public_url_blocks_dns_resolving_to_private_ip(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr("assistant.parsing.socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(InterviewError) as exc:
        validate_public_url("https://internal.example.com/job")
    assert exc.value.status == 400


def test_validate_public_url_allows_public_ip(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr("assistant.parsing.socket.getaddrinfo", fake_getaddrinfo)
    assert validate_public_url("https://example.com/jobs/123") == "https://example.com/jobs/123"


def test_clean_job_text_strips_html_and_preserves_plain_comparisons():
    html_job = "<div><h1>Backend Engineer</h1><script>alert(1)</script><p>Python &amp; SQL</p></div>"
    cleaned = clean_job_text(html_job)
    assert "Backend Engineer" in cleaned
    assert "Python & SQL" in cleaned
    assert "alert" not in cleaned
    assert "<div>" not in cleaned

    plain = "Need < 2 years of Python experience"
    assert clean_job_text(plain) == plain
    assert len(clean_job_text("X" * 50, max_chars=15)) == 15


def test_parse_job_profile_fetches_url_and_returns_400_on_failure(monkeypatch):
    monkeypatch.setattr(
        "assistant.parsing.socket.getaddrinfo",
        lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    monkeypatch.setattr(
        "assistant.parsing.fetch_page",
        lambda url, timeout_s=None: ContextChunk(text="Senior Python Engineer at Acme", source=url, score=1.0),
    )
    parsed = parse_job_profile(JobProfile(description="https://example.com/jobs/1"))
    assert parsed.description == "Senior Python Engineer at Acme"

    def fail_fetch(url, timeout_s=None):
        raise AiTimeoutError("timed out")

    monkeypatch.setattr("assistant.parsing.fetch_page", fail_fetch)
    with pytest.raises(InterviewError) as exc:
        parse_job_profile(JobProfile(description="https://example.com/jobs/1"))
    assert exc.value.status == 400
    assert exc.value.code == "job_profile_unreadable"


def test_parse_cv_pdf_endpoint_and_create_interview_parsing(monkeypatch, tmp_path):
    client = _client(tmp_path)
    pdf = _make_pdf_bytes("Tran Bao Anh Python FastAPI developer, 2024 internship")
    resp = client.post("/api/cv/parse-pdf", files={"file": ("cv.pdf", pdf, "application/pdf")})
    assert resp.status_code == 200
    body = resp.json()
    assert "Tran Bao Anh Python FastAPI developer, 2024 internship" in body["text"]
    assert body["truncated"] is False

    bad_resp = client.post("/api/cv/parse-pdf", files={"file": ("cv.pdf", b"not-a-pdf", "application/pdf")})
    assert bad_resp.status_code == 400
    assert bad_resp.json()["error"]["code"] == "invalid_pdf"

    # Internal URL returns 400 with clear message
    bad_job = client.post(
        "/api/interviews",
        json={"job_profile": {"description": "http://127.0.0.1:8000/secret"}, "cv": body["text"]},
    )
    assert bad_job.status_code == 400
    assert bad_job.json()["error"]["code"] == "invalid_job_url"

    # Unreachable external URL returns 400
    monkeypatch.setattr(
        "assistant.parsing.socket.getaddrinfo",
        lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    monkeypatch.setattr(
        "assistant.parsing.fetch_page",
        lambda url, timeout_s=None: (_ for _ in ()).throw(AiResponseError("empty")),
    )
    fail_job = client.post(
        "/api/interviews",
        json={"job_profile": {"description": "https://example.com/bad-job"}, "cv": body["text"]},
    )
    assert fail_job.status_code == 400
    assert fail_job.json()["error"]["code"] == "job_profile_unreadable"

    # HTML job description is cleaned before saving
    ok_job = client.post(
        "/api/interviews",
        json={"job_profile": {"description": "<p>Data Engineer</p><script>x()</script>"}, "cv": body["text"]},
    )
    assert ok_job.status_code == 201
    interview_id = ok_job.json()["id"]
    view = client.get(f"/api/interviews/{interview_id}").json()
    assert view["job_profile"]["description"] == "Data Engineer"
    assert view["cv"] == body["text"]


def _public_dns(monkeypatch):
    monkeypatch.setattr(
        "assistant.parsing.socket.getaddrinfo",
        lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )


def test_parse_job_profile_reads_link_pasted_with_other_text(monkeypatch):
    _public_dns(monkeypatch)
    seen = []

    def fake_fetch(url, timeout_s=None):
        seen.append(url)
        return ContextChunk(text="Senior Python Engineer at Acme", source=url, score=1.0)

    monkeypatch.setattr("assistant.parsing.fetch_page", fake_fetch)
    parsed = parse_job_profile(JobProfile(description="Job link: https://example.com/jobs/1."))
    assert seen == ["https://example.com/jobs/1"]
    assert parsed.description == "Senior Python Engineer at Acme"

    long_text = "Backend intern role; please also read the full posting here:"
    parsed = parse_job_profile(JobProfile(description=f"{long_text}\nhttps://example.com/jobs/1"))
    assert parsed.description == f"{long_text}\n\nSenior Python Engineer at Acme"


def test_parse_job_profile_keeps_typed_text_when_link_is_unreadable(monkeypatch):
    _public_dns(monkeypatch)

    def fail_fetch(url, timeout_s=None):
        raise AiResponseError("blocked")

    monkeypatch.setattr("assistant.parsing.fetch_page", fail_fetch)
    text = "Backend intern building FastAPI services and writing tests. Apply at"
    parsed = parse_job_profile(JobProfile(description=f"{text} https://example.com/jobs/1"))
    assert parsed.description == text

    with pytest.raises(InterviewError) as exc:
        parse_job_profile(JobProfile(description="Link: https://example.com/jobs/1"))
    assert exc.value.code == "job_profile_unreadable"


def test_parse_job_profile_never_fetches_internal_link_inside_long_text(monkeypatch):
    def must_not_fetch(url, timeout_s=None):
        raise AssertionError("internal link must not be fetched")

    monkeypatch.setattr("assistant.parsing.fetch_page", must_not_fetch)
    text = "Backend intern building FastAPI services and writing tests every day."
    parsed = parse_job_profile(JobProfile(description=f"{text} http://127.0.0.1/admin"))
    assert parsed.description == text


def test_job_posting_jsonld_is_preferred_over_page_chrome():
    from assistant.parsing import _job_posting_text

    html = (
        "<html><head><script type=\"application/ld+json\">"
        "{\"@context\": \"https://schema.org\", \"@graph\": [{\"@type\": \"JobPosting\","
        " \"title\": \"Data Engineer\", \"hiringOrganization\": {\"name\": \"Acme\"},"
        " \"description\": \"<p>Build pipelines with <b>Spark</b>.</p>\"}]}"
        "</script></head><body><nav>Sign in Jobs Home</nav></body></html>"
    )
    text = _job_posting_text(html)
    assert "Data Engineer" in text and "Company: Acme" in text and "Build pipelines with Spark." in text
    assert "Sign in" not in text
    assert _job_posting_text("<html><body>No data</body></html>") == ""


def test_job_link_redirect_to_internal_address_is_blocked():
    import urllib.request

    from assistant.parsing import _SafeRedirectHandler

    request = urllib.request.Request("https://example.com/jobs/1")
    with pytest.raises(InterviewError) as exc:
        _SafeRedirectHandler().redirect_request(request, None, 302, "Found", {}, "http://127.0.0.1/admin")
    assert exc.value.code == "invalid_job_url"
