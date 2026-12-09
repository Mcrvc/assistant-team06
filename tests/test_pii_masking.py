"""CV contact details are masked before any CV text reaches an AI prompt."""
import pytest

from assistant.aiworker import mask_cv_pii


@pytest.mark.parametrize("phone", [
    "0912345678", "0912 345 678", "0912.345.678", "0912-345-678",
    "+84912345678", "+84 912 345 678", "+84-912-345-678",
    # Bug: brackets around the country code or area code leaked the number.
    "(+84) 912.345.678", "(+84) 912 345 678", "(+84)912345678",
    "+84 (0) 912 345 678", "(028) 3835 4266", "(0236) 383 4266",
])
def test_phone_numbers_are_masked(phone):
    masked = mask_cv_pii(f"Contact: {phone}. Python developer.")
    assert masked == "Contact: [phone]. Python developer."


@pytest.mark.parametrize("email", ["an.nguyen@gmail.com", "an+cv@student.hcmus.edu.vn", "AN.NGUYEN@GMAIL.COM"])
def test_emails_are_masked(email):
    assert mask_cv_pii(f"Email {email} today") == "Email [email] today"


@pytest.mark.parametrize("text", [
    "Python 3.12, 2 years, GPA 3.5/4, class of 2026, 120 credits",
    "HCMUS 2024-2027, top 10 (2025), v1.2.3",
    "Reduced latency (40%) across 3 services in 2025",
])
def test_years_versions_and_counts_are_kept(text):
    assert mask_cv_pii(text) == text
