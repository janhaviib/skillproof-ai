import pytest

from app.modules.job_intelligence.normalize import (
    content_hash,
    detect_country,
    detect_employment_type,
    detect_experience,
    detect_work_mode,
    html_to_text,
)


def test_html_to_text_handles_double_escaped_html() -> None:
    raw = "&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;"
    assert html_to_text(raw) == "Build & ship\n\n- Python"


def test_html_to_text_plain_text_is_unchanged() -> None:
    assert html_to_text("Just text") == "Just text"


@pytest.mark.parametrize(
    ("workplace", "location", "text", "expected"),
    [
        ("remote", "Bengaluru", "", "remote"),
        ("onsite", None, "", "onsite"),
        ("hybrid", None, "", "hybrid"),
        (None, "Remote Globally", "", "remote"),
        (None, "Hybrid in Santa Clara, CA", "", "hybrid"),
        (None, "Pune", "We work in a hybrid model.", "hybrid"),
        (None, "Pune", "Office based role", "onsite"),
        (None, None, "", "unknown"),
    ],
)
def test_detect_work_mode(
    workplace: str | None, location: str | None, text: str, expected: str
) -> None:
    assert detect_work_mode(workplace, location, text) == expected


@pytest.mark.parametrize(
    ("title", "commitment", "expected"),
    [
        ("Software Engineering Intern", None, "internship"),
        ("Backend Engineer", "Full-Time", "full_time"),
        ("Backend Engineer", "Contract", "contract"),
        ("Data Analyst", "Part-time", "part_time"),
        ("Backend Engineer", None, "full_time"),
        ("Backend Engineer", "Seasonal", "unknown"),
    ],
)
def test_detect_employment_type(title: str, commitment: str | None, expected: str) -> None:
    assert detect_employment_type(title, commitment) == expected


@pytest.mark.parametrize(
    ("title", "text", "expected"),
    [
        ("Software Engineer Intern", "", ("intern", None, None)),
        ("Senior Backend Engineer", "5+ years of experience", ("senior", 5, None)),
        ("Backend Engineer", "You have 2-4 years of experience with Python", ("mid", 2, 4)),
        ("Backend Engineer", "0 to 1 years experience", ("entry", 0, 1)),
        ("Software Engineer II", "", ("mid", None, None)),
        ("Backend Engineer", "Founded 10 years ago", ("unknown", None, None)),
        ("Associate Software Engineer", "", ("entry", None, None)),
    ],
)
def test_detect_experience(
    title: str, text: str, expected: tuple[str, int | None, int | None]
) -> None:
    assert detect_experience(title, text) == expected


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Bengaluru, Karnataka", "India"),
        ("Gurugram", "India"),
        ("London, UK", "United Kingdom"),
        ("Remote Globally", None),
        ("Remote - US", "United States"),
        ("Palo Alto, CA", "United States"),
        ("Tokyo, JPN", "Japan"),
        ("Campus Recruiting", None),  # "us" inside a word must not match
        ("Hybrid", None),
        ("London or New York", None),  # two countries: stay unknown rather than guess
        (None, None),
    ],
)
def test_detect_country(location: str | None, expected: str | None) -> None:
    assert detect_country(location) == expected


def test_content_hash_ignores_whitespace_and_case() -> None:
    assert content_hash("Backend  Engineer", "Acme") == content_hash("backend engineer", " ACME ")
    assert content_hash("Backend Engineer", "Acme") != content_hash("Frontend Engineer", "Acme")
