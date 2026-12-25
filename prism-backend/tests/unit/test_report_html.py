"""What the report says, and that it survives hostile names and the PDF engine."""

from datetime import date

from src.services.branding_service import Brand, apply_brand
from src.services.pdf_service import html_to_pdf
from src.services.report_html import Line, ReportData, headline, plain_text, reason, render, status


def _data(**changes: object) -> ReportData:
    values: dict = {
        "month": date(2026, 11, 1),
        "previous": date(2026, 10, 1),
        "running": False,
        "total": 1200.0,
        "now": 1200.0,
        "before": 1000.0,
        "providers": [Line("AWS", 1200, 1200, 1000, "aws")],
        "services": [
            Line("Amazon EC2", 900, 900, 650, "aws"),
            Line("Amazon S3", 300, 300, 350, "aws"),
        ],
    }
    return ReportData(**{**values, **changes})


def test_headline_answers_how_much_and_why() -> None:
    data = _data()
    assert headline(data) == "You spent $1,200 on cloud in November, 20% more than in October."
    assert reason(data) == "Biggest rise: Amazon EC2, +$250."
    assert status(data) == ""


def test_headline_of_saving_steady_and_first_month() -> None:
    less = _data(now=800.0, total=800.0)
    assert "20% less than in October" in headline(less)
    assert reason(less) == "Biggest drop: Amazon S3, -$50.00."
    assert "about the same as October" in headline(_data(now=1004.0))
    assert headline(_data(before=0.0)) == "You spent $1,200 on cloud in November."


def test_unfinished_month_says_what_is_missing() -> None:
    data = _data(unfinished={"snowflake": date(2026, 11, 28), "aws": date(2026, 10, 31)})
    assert "than on the same days of October" in headline(data)
    assert status(data) == (
        "Not final yet. Costs are complete for: AWS nothing yet, Snowflake up to 28 November. "
        "The days after that can still rise."
    )
    assert "Not final yet" in render(data, "1 December 2026")
    assert "Not final yet" in plain_text(data)


def test_empty_sections_are_left_out_and_names_are_escaped() -> None:
    html = render(_data(services=[Line("<script>x</script>", 1200, 1200, 1000, "aws")]), "today")
    for title in ("Budgets", "What you can do now", "Commitments", "Cost per unit", "score"):
        assert title not in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    branded = apply_brand(html, Brand("A & <b>Co</b>"))
    assert "A &amp; &lt;b&gt;Co&lt;/b&gt;" in branded
    assert html_to_pdf(branded)[:4] == b"%PDF"
