"""How the monthly report looks and reads: one HTML page for the screen, email and PDF.

What: `render` turns a `ReportData` into HTML, `plain_text` into the email's text part.
Why tables and simple CSS: Outlook and the PDF engine know neither flexbox nor grid. Amounts are
US dollars. Every text from outside goes through `escape`.
Order: the answer first (how much, more or less, why), then what to do, then the details.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from typing import Any

from src.services.branding_service import BRAND_MARK
from src.services.connectors.registry import provider_label
from src.services.freshness import change_pct

_INK, _MUTED, _LINE, _SOFT, _ACCENT = "#111827", "#5b6472", "#e5e7eb", "#f5f7fa", "#2563eb"
_UP, _DOWN = "#b42318", "#067647"

_STYLE = f"""
@page {{ size: a4; margin: 1.4cm 1.5cm; }}
body {{ font-family: Helvetica, Arial, sans-serif; color: {_INK}; background: #ffffff; margin: 0;
       padding: 28px 24px; font-size: 13px; line-height: 1.45; }}
.page {{ max-width: 720px; margin: 0 auto; }}
table {{ width: 100%; border-collapse: collapse; }}
td, th {{ vertical-align: middle; }}
h1 {{ font-size: 21px; line-height: 1.3; margin: 22px 0 4px; }}
h2 {{ font-size: 15px; margin: 26px 0 6px; -pdf-keep-with-next: true; }}
p {{ margin: 4px 0; }}
.brand {{ font-size: 15px; font-weight: bold; }}
.muted {{ color: {_MUTED}; }}
.small {{ color: {_MUTED}; font-size: 11px; }}
.right {{ text-align: right; }}
.up {{ color: {_UP}; }}
.down {{ color: {_DOWN}; }}
.head td {{ padding: 0 0 12px; border-bottom: 2px solid {_INK}; }}
.note {{ background: #fff7e6; padding: 9px 12px; margin: 12px 0; }}
.kpis td {{ vertical-align: top; background-color: {_SOFT}; padding: 12px 14px; border: 1px solid {_LINE}; }}
.figure {{ font-size: 20px; font-weight: bold; }}
.data th {{ color: {_MUTED}; font-size: 11px; font-weight: normal; text-align: left;
           padding: 6px 6px; border-bottom: 1px solid #c9ced6; }}
.data td {{ padding: 7px 6px; border-bottom: 1px solid {_LINE}; }}
.data .right {{ text-align: right; }}
"""


@dataclass
class Line:
    """Spend of one thing. `now` and `before` cover equal periods; `total` is everything."""

    name: str
    total: float
    now: float
    before: float
    provider: str = ""

    @property
    def difference(self) -> float:
        return self.now - self.before


@dataclass
class ReportData:
    month: date
    previous: date
    running: bool
    total: float
    now: float
    before: float
    # Provider -> last complete day, for providers that still miss days of this month.
    unfinished: dict[str, date] = field(default_factory=dict)
    providers: list[Line] = field(default_factory=list)
    services: list[Line] = field(default_factory=list)
    accounts: list[Line] = field(default_factory=list)
    trend: list[tuple[date, float]] = field(default_factory=list)
    budgets: list[dict[str, Any]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    savings: float = 0.0
    commitments: list[dict[str, Any]] = field(default_factory=list)
    units: list[dict[str, Any]] = field(default_factory=list)
    score: dict[str, Any] | None = None
    narrative: str = ""


def money(value: Any) -> str:
    """Whole dollars from $100 on: cents there are noise."""
    amount = abs(float(value or 0))
    text = f"${amount:,.0f}" if amount >= 100 else f"${amount:,.2f}"
    return f"-{text}" if float(value or 0) < 0 else text


def signed(value: float) -> str:
    return f"{'+' if value > 0 else ''}{money(value)}"


def day_text(day: date) -> str:
    return f"{day.day} {day:%B}"


def _change(line: Line) -> str:
    pct = change_pct(line.now, line.before)
    if pct is None:
        return '<span class="muted">New</span>' if line.now > 0 else '<span class="muted">-</span>'
    if abs(pct) < 0.5:
        return '<span class="muted">Same</span>'
    # A jump from almost nothing gives a percentage nobody can use.
    text = f"{pct:+.0f}%" if pct < 1000 else "10x or more"
    return f'<span class="{"up" if pct > 0 else "down"}">{text}</span>'


def headline(data: ReportData) -> str:
    """The one sentence to remember."""
    if data.running:
        start = f"You have spent {money(data.total)} on cloud so far in {data.month:%B}"
        period = f"the same days of {data.previous:%B}"
    else:
        start = f"You spent {money(data.total)} on cloud in {data.month:%B}"
        period = f"{'the same days of ' if data.unfinished else ''}{data.previous:%B}"
    pct = change_pct(data.now, data.before)
    if pct is None:
        return f"{start}."
    if abs(pct) < 1:
        return f"{start}, about the same as {period}."
    if data.running or data.unfinished:
        return f"{start}, {abs(pct):.0f}% {'more' if pct > 0 else 'less'} than on {period}."
    return f"{start}, {abs(pct):.0f}% {'more' if pct > 0 else 'less'} than in {period}."


def reason(data: ReportData) -> str:
    """The service that moved most in the direction of the total."""
    difference = data.now - data.before
    movers = [m for m in _movers(data) if (m.difference > 0) == (difference > 0)]
    pct = change_pct(data.now, data.before)
    if pct is None or abs(pct) < 1 or not movers:
        return ""
    top = movers[0]
    word = "rise" if top.difference > 0 else "drop"
    return f"Biggest {word}: {top.name}, {signed(top.difference)}."


def status(data: ReportData) -> str:
    """Why the total can still change; empty once every provider has reported everything."""
    if not data.unfinished:
        return ""
    first = min(data.unfinished.values())
    if data.running and first >= data.month:
        return f"Costs are complete up to {day_text(first)}. Newer days are still arriving and can rise."
    parts = [
        f"{provider_label(p)} up to {day_text(day)}"
        if day >= data.month
        else f"{provider_label(p)} nothing yet"
        for p, day in sorted(data.unfinished.items())
    ]
    lead = "Costs are complete for" if data.running else "Not final yet. Costs are complete for"
    return f"{lead}: {', '.join(parts)}. The days after that can still rise."


def _movers(data: ReportData) -> list[Line]:
    """Services behind the change, biggest first; small moves are left out."""
    if data.before <= 0:
        return []
    floor = max(1.0, data.before * 0.005)
    moved = [s for s in data.services if abs(s.difference) >= floor]
    return sorted(moved, key=lambda s: -abs(s.difference))[:5]


def _table(columns: list[tuple[str, str]], rows: list[list[str]]) -> str:
    """`columns` are (title, width). The first is text, the rest are right-aligned. Cells are HTML."""

    def cells(values: list[str], tag: str) -> str:
        return "".join(
            f'<{tag} width="{columns[i][1]}"{" class=\"right\"" if i else ""}>{value}</{tag}>'
            for i, value in enumerate(values)
        )

    body = "".join(f"<tr>{cells(row, 'td')}</tr>" for row in rows)
    head = cells([title for title, _ in columns], "th")
    return f'<table class="data"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _named(name: str, detail: str = "") -> str:
    note = f'<br/><span class="small">{escape(detail)}</span>' if detail else ""
    return f"{escape(name)}{note}"


def _bar(share: float) -> str:
    """A horizontal bar from two table cells, which every mail app draws the same way."""
    filled = max(1, min(100, round(share * 100)))

    def part(width: int, color: str) -> str:
        # The color is CSS, not `bgcolor`: the PDF engine paints a whole row in the first bgcolor.
        style = "height: 8px; font-size: 4px; line-height: 8px; padding: 0; border: 0;"
        return f'<td width="{width}%" style="{style} background-color: {color};">&nbsp;</td>'

    rest = part(100 - filled, _LINE) if filled < 100 else ""
    return (
        '<table cellpadding="0" cellspacing="0"><tr>'
        f"{part(filled, _ACCENT)}{rest}</tr></table>"
    )


def _bars(rows: list[tuple[str, float, str]], last: str) -> str:
    """Rows of name, bar, amount and one more value. The longest bar is the largest amount."""
    top = max((amount for _, amount, _ in rows), default=0) or 1
    body = "".join(
        f'<tr><td width="28%">{name}</td><td width="38%">{_bar(max(0.0, amount) / top)}</td>'
        f'<td width="18%" class="right"><b>{money(amount)}</b></td>'
        f'<td width="16%" class="right">{extra}</td></tr>'
        for name, amount, extra in rows
    )
    head = f'<th>&nbsp;</th><th>&nbsp;</th><th class="right">Spend</th><th class="right">{last}</th>'
    return f'<table class="data"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _kpis(data: ReportData) -> str:
    boxes = [("Spend so far" if data.running else "Total spend", money(data.total), "")]
    if data.before > 0:
        difference = data.now - data.before
        tone = "" if abs(difference) < 1 else "up" if difference > 0 else "down"
        label = f"Change from {'same days of ' if data.running or data.unfinished else ''}{data.previous:%B}"
        boxes.append((label, signed(difference), tone))
    if data.savings > 0:
        boxes.append(("Possible savings a month", money(data.savings), ""))
    over = sum(1 for b in data.budgets if b["pct"] >= 100)
    if data.budgets:
        boxes.append(
            ("Budgets exceeded", f"{over} of {len(data.budgets)}", "up" if over else "")
        )
    width = 100 // len(boxes)
    cells = "".join(
        f'<td width="{width}%"><span class="small">{escape(label)}</span><br/>'
        f'<span class="figure {tone}">{escape(value)}</span></td>'
        for label, value, tone in boxes
    )
    return f'<table class="kpis" style="margin-top: 14px;"><tr>{cells}</tr></table>'


def _sections(data: ReportData) -> list[str]:
    out: list[str] = []
    previous = f"{data.previous:%B}"
    same_days = data.running or bool(data.unfinished)

    if movers := _movers(data):
        note = (
            '<p class="small">Compared over the same days of both months.</p>' if same_days else ""
        )
        out.append(
            "<h2>What changed most</h2>"
            + note
            + _table(
                [("Service", "46%"), (previous, "18%"), (f"{data.month:%B}", "18%"), ("Change", "18%")],
                [
                    [
                        _named(m.name, provider_label(m.provider)),
                        money(m.before),
                        money(m.now),
                        f'<b class="{"up" if m.difference > 0 else "down"}">{signed(m.difference)}</b>',
                    ]
                    for m in movers
                ],
            )
        )
    if data.actions:
        out.append(
            "<h2>What you can do now</h2>"
            + _table(
                [("Action", "78%"), ("Saves a month", "22%")],
                [[escape(a["title"]), f'<b>{money(a["savings"])}</b>'] for a in data.actions],
            )
        )
    if data.providers:
        out.append(
            "<h2>Spend by provider</h2>"
            + _bars(
                [(escape(p.name), p.total, _change(p)) for p in data.providers], f"vs {previous}"
            )
        )
    if len(data.trend) > 1:
        out.append(
            "<h2>Month by month</h2>"
            + _bars(
                [
                    (
                        f"{month:%B %Y}",
                        amount,
                        '<span class="muted">So far</span>'
                        if data.running and month == data.month
                        else _change(Line("", amount, amount, data.trend[i - 1][1] if i else 0))
                        if i
                        else "",
                    )
                    for i, (month, amount) in enumerate(data.trend)
                ],
                "Change",
            )
        )
    largest = [s for s in data.services if s.total > 0][:8]
    if largest:
        out.append(
            "<h2>Largest services</h2>"
            + _table(
                [("Service", "46%"), ("Spend", "18%"), ("Share", "18%"), (f"vs {previous}", "18%")],
                [
                    [
                        _named(s.name, provider_label(s.provider)),
                        money(s.total),
                        f"{s.total / data.total * 100:.0f}%" if data.total > 0 else "-",
                        _change(s),
                    ]
                    for s in largest
                ],
            )
        )
    # With one account per provider this would repeat the provider table.
    if len(data.accounts) > len(data.providers):
        out.append(
            "<h2>Spend by account</h2>"
            + _table(
                [("Account", "64%"), ("Spend", "18%"), (f"vs {previous}", "18%")],
                [
                    [_named(a.name, provider_label(a.provider)), money(a.total), _change(a)]
                    for a in data.accounts
                ],
            )
        )
    if data.budgets:
        out.append(
            "<h2>Budgets</h2>"
            + _table(
                [("Budget", "36%"), ("Spent", "16%"), ("Limit", "16%"), ("Used", "12%"), ("Status", "20%")],
                [
                    [
                        escape(b["name"]),
                        money(b["spent"]),
                        money(b["limit"]),
                        f"{b['pct']:.0f}%",
                        '<b class="up">Over budget</b>'
                        if b["pct"] >= 100
                        else "<b>Near the limit</b>"
                        if b["pct"] >= 75
                        else "On track",
                    ]
                    for b in data.budgets
                ],
            )
        )
    if data.commitments:
        out.append(
            "<h2>Commitments to review</h2>"
            '<p class="small">Discount plans that end soon or that you do not fully use.</p>'
            + _table(
                [("Commitment", "46%"), ("Cost a month", "18%"), ("Used", "14%"), ("Ends", "22%")],
                [
                    [
                        escape(c["name"]),
                        money(c["cost"]),
                        "-" if c["used"] is None else f"{c['used']:.0f}%",
                        "-" if c["ends"] is None else f"{day_text(c['ends'])} {c['ends'].year}",
                    ]
                    for c in data.commitments
                ],
            )
        )
    if data.units:
        out.append(
            "<h2>Cost per unit</h2>"
            + _table(
                [("Measure", "50%"), ("Amount", "25%"), ("Cloud cost each", "25%")],
                [
                    [escape(u["name"]), escape(u["amount"]), f"<b>{escape(u['each'])}</b>"]
                    for u in data.units
                ],
            )
        )
    if data.score:
        out.append(
            "<h2>Cost control score</h2>"
            f"<p><b>{float(data.score['overall_score']):.0f} out of 100</b>, "
            f"grade {escape(str(data.score['grade']))}. It rates budgets, unused resources, "
            "commitments and how much spend has an owner.</p>"
        )
    return out


def render(data: ReportData, generated: str) -> str:
    """The full document. The brand is filled in later, see `branding_service.apply_brand`."""
    label = f"{data.month:%B %Y}"
    note = f'<div class="note">{escape(status(data))}</div>' if data.unfinished else ""
    why = f'<p class="muted">{escape(reason(data))}</p>' if reason(data) else ""
    narrative = f"<p>{escape(data.narrative)}</p>" if data.narrative else ""
    empty = "" if data.providers else '<p class="muted">No costs were recorded for this month.</p>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Cloud cost report, {label}</title>
<style>{_STYLE}</style></head>
<body><div class="page">
<table class="head"><tr><td width="60%">{BRAND_MARK}</td>
<td width="40%" class="right"><b>Cloud cost report</b><br/><span class="muted">{label}</span></td></tr></table>
<h1>{escape(headline(data))}</h1>
{why}{note}{_kpis(data)}{narrative}{empty}
{''.join(_sections(data))}
<p class="small" style="margin-top: 28px; border-top: 1px solid {_LINE}; padding-top: 10px;">
Amounts are in US dollars, as reported by each provider. Days are UTC. Created {generated}.</p>
</div></body></html>"""


def plain_text(data: ReportData) -> str:
    lines = [f"Cloud cost report, {data.month:%B %Y}", "", headline(data), reason(data), status(data)]
    lines += ["", *(f"{p.name}: {money(p.total)}" for p in data.providers)]
    if data.savings > 0:
        lines += ["", f"Possible savings: {money(data.savings)} a month"]
    text = "\n".join(lines)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip() + "\n"
