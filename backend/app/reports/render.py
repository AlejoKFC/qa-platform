"""Turns a DailyReport into an email (subject, plain text and HTML).

Email clients ignore <style> blocks and modern CSS, so the HTML uses tables and inline styles.
Every dynamic value goes through html.escape.
"""

from dataclasses import dataclass
from html import escape

from app.reports.data import FAIL_BELOW, DailyReport

DEEP = "#063f5c"
OCEAN = "#419ebd"
SKY_TINT = "#eef9fc"
AMBER = "#f7ad1a"
INK = "#0d2433"
MUTED = "#5b6f7c"
LINE = "#e4ecf1"
PAPER = "#f5f8fa"
GOOD = "#1f7a50"
WARN = "#8a5a00"
BAD = "#c0392b"
FONT = "'Segoe UI', Helvetica, Arial, sans-serif"


@dataclass
class RenderedEmail:
    subject: str
    text: str
    html: str


def _day(report: DailyReport) -> str:
    return f"{report.report_date:%a, %b} {report.report_date.day}, {report.report_date.year}"


def _num(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{value:g}{suffix}"


def _score_color(score: float | None) -> str:
    if score is None:
        return MUTED
    if score >= 80:
        return GOOD
    return WARN if score >= FAIL_BELOW else BAD


def render_report(report: DailyReport, app_url: str) -> RenderedEmail:
    subject = f"[QA] {report.campaign_name} · Daily report for {_day(report)}"
    return RenderedEmail(subject, _text(report, app_url), _html(report, app_url))


# ---------------------------------------------------------------- plain text


def _text(report: DailyReport, app_url: str) -> str:
    lines = [
        f"{report.campaign_name} — daily QA report",
        f"{_day(report)} ({report.timezone})",
        "",
    ]
    if not report.has_rubric:
        lines.append("This campaign has no active rubric yet, so nothing was analyzed.")
    lines += [
        f"Interactions: {report.interactions}",
        f"Analyzed by AI: {report.analyzed} (coverage {_num(report.coverage, '%')})",
        f"Average QA score: {_num(report.average_score)}",
        f"With high-severity alerts: {report.with_high_alerts}",
        f"Reviewed by analysts: {report.reviewed}"
        f" (AI-analyst agreement {_num(report.agreement_rate, '%')} of criteria, ±10 pts)",
        f"Review queue now: {report.backlog_pending} pending, {report.backlog_on_hold} on hold",
    ]
    if report.attention:
        lines += ["", "Needs attention:"]
        for item in report.attention:
            alerts = ", ".join(item.alert_types) or "low score"
            lines.append(
                f"- {item.reference} ({item.channel}) · {item.agent_name} · "
                f"score {_num(item.score)} · {alerts}"
            )
    if report.failed_criteria:
        lines += ["", "Most failed criteria:"]
        lines += [f"- {c.name}: {c.failures} of {c.scored}" for c in report.failed_criteria]
    if report.agents_to_coach:
        lines += ["", "Agents averaging under 70:"]
        lines += [
            f"- {a.name}: {a.average} ({a.analyses} analyses)" for a in report.agents_to_coach
        ]
    if report.is_empty:
        lines += ["", "No interactions or reviews were recorded for this day."]
    lines += ["", f"Open the platform: {app_url}", "", _footer_text()]
    return "\n".join(lines)


def _footer_text() -> str:
    return (
        "AI scores are proposals until an analyst reviews them. "
        "This email contains no conversation text or customer data."
    )


# ---------------------------------------------------------------- HTML


def _html(report: DailyReport, app_url: str) -> str:
    sections = [_header(report), _kpis(report)]
    if not report.has_rubric:
        sections.append(_note("This campaign has no active rubric yet, so nothing was analyzed."))
    if report.is_empty:
        sections.append(_note("No interactions or reviews were recorded for this day."))
    if report.attention:
        sections.append(_attention(report))
    if report.failed_criteria:
        sections.append(_failed(report))
    if report.agents_to_coach:
        sections.append(_coach(report))
    sections.append(_cta(app_url))
    body = "".join(sections)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(report.campaign_name)} daily QA report</title></head>
<body style="margin:0;padding:0;background:{PAPER};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
  style="max-width:640px;background:#ffffff;border:1px solid {LINE};border-radius:16px;
  font-family:{FONT};color:{INK};">
{body}
<tr><td style="padding:16px 28px 24px;font-size:12px;line-height:18px;color:{MUTED};
  border-top:1px solid {LINE};">{escape(_footer_text())}</td></tr>
</table></td></tr></table></body></html>"""


def _header(report: DailyReport) -> str:
    return f"""<tr><td style="background:{DEEP};border-radius:16px 16px 0 0;padding:22px 28px;">
<div style="font-size:12px;letter-spacing:1px;text-transform:uppercase;color:#9fe7f5;">
Daily QA report</div>
<div style="font-size:22px;font-weight:700;color:#ffffff;margin-top:4px;">
{escape(report.campaign_name)}</div>
<div style="font-size:14px;color:#d6f4fb;margin-top:2px;">
{escape(_day(report))} · {escape(report.timezone)}</div></td></tr>"""


def _kpi(value: str, label: str, color: str = DEEP) -> str:
    return f"""<td width="33%" valign="top" style="padding:6px;">
<div style="background:{PAPER};border-radius:12px;padding:14px 16px;">
<div style="font-size:24px;font-weight:700;color:{color};">{escape(value)}</div>
<div style="font-size:12px;color:{MUTED};margin-top:2px;">{escape(label)}</div></div></td>"""


def _kpis(report: DailyReport) -> str:
    alerts_color = BAD if report.with_high_alerts else DEEP
    row1 = (
        _kpi(str(report.interactions), "Interactions")
        + _kpi(_num(report.coverage, "%"), "Analyzed by AI")
        + _kpi(_num(report.average_score), "Average QA score", _score_color(report.average_score))
    )
    row2 = (
        _kpi(str(report.with_high_alerts), "With high-severity alerts", alerts_color)
        + _kpi(str(report.reviewed), "Reviewed by analysts")
        + _kpi(str(report.backlog_pending + report.backlog_on_hold), "In the review queue")
    )
    agreement = ""
    if report.agreement_rate is not None:
        agreement = (
            f'<div style="font-size:13px;color:{MUTED};padding:4px 6px 0;">'
            f"AI-analyst agreement on yesterday's reviews (criteria within ±10 points): "
            f'<b style="color:{INK};">{report.agreement_rate:g}%</b></div>'
        )
    return f"""<tr><td style="padding:18px 22px 6px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">
<tr>{row1}</tr><tr>{row2}</tr></table>{agreement}</td></tr>"""


def _section_title(title: str, hint: str) -> str:
    return f"""<div style="font-size:15px;font-weight:700;color:{DEEP};">{escape(title)}</div>
<div style="font-size:12px;color:{MUTED};margin:2px 0 10px;">{escape(hint)}</div>"""


def _attention(report: DailyReport) -> str:
    rows = []
    for item in report.attention:
        alerts = ", ".join(a.replace("_", " ") for a in item.alert_types) or "low score"
        badge_bg = "#fdf1ef" if item.has_high_alert else "#fff6e0"
        badge_fg = BAD if item.has_high_alert else WARN
        rows.append(f"""<tr>
<td style="padding:10px 0;border-top:1px solid {LINE};font-size:14px;">
<b>{escape(item.reference)}</b>
<span style="color:{MUTED};"> · {escape(item.channel)} · {escape(item.agent_name)}</span><br>
<span style="display:inline-block;margin-top:4px;padding:1px 8px;border-radius:999px;
font-size:12px;background:{badge_bg};color:{badge_fg};">{escape(alerts)}</span></td>
<td align="right" valign="top" style="padding:10px 0;border-top:1px solid {LINE};
font-size:16px;font-weight:700;color:{_score_color(item.score)};">{_num(item.score)}</td></tr>""")
    return f"""<tr><td style="padding:18px 28px 4px;">
{_section_title("Needs attention", "High-severity alerts first, then the lowest scores.")}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>
</td></tr>"""


def _bar_row(label: str, detail: str, ratio: float, color: str) -> str:
    width = max(2, min(100, round(ratio * 100)))
    return f"""<tr><td style="padding:6px 0;font-size:14px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td style="font-size:14px;">{escape(label)}</td>
<td align="right" style="font-size:13px;color:{MUTED};white-space:nowrap;">{escape(detail)}</td>
</tr></table>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
style="margin-top:5px;background:{LINE};border-radius:999px;"><tr>
<td width="{width}%" style="height:6px;background:{color};border-radius:999px;font-size:0;
line-height:0;">&nbsp;</td><td style="font-size:0;line-height:0;">&nbsp;</td></tr></table>
</td></tr>"""


def _failed(report: DailyReport) -> str:
    rows = "".join(
        _bar_row(c.name, f"{c.failures} of {c.scored}", c.failures / c.scored, AMBER)
        for c in report.failed_criteria
        if c.scored
    )
    return f"""<tr><td style="padding:18px 28px 4px;">
{_section_title("Most failed criteria", f"Scored under {FAIL_BELOW} where the criterion applied.")}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table></td></tr>"""


def _coach(report: DailyReport) -> str:
    rows = "".join(
        _bar_row(a.name, f"{a.average:g} · {a.analyses} analyses", a.average / 100, OCEAN)
        for a in report.agents_to_coach
    )
    return f"""<tr><td style="padding:18px 28px 4px;">
{_section_title("Agents to coach", "Averaged under 70 yesterday, with at least 2 analyses.")}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table></td></tr>"""


def _note(message: str) -> str:
    return f"""<tr><td style="padding:12px 28px 0;">
<div style="background:{SKY_TINT};border-radius:12px;padding:12px 16px;font-size:14px;">
{escape(message)}</div></td></tr>"""


def _cta(app_url: str) -> str:
    return f"""<tr><td style="padding:22px 28px 24px;">
<a href="{escape(app_url, quote=True)}" style="display:inline-block;background:{DEEP};
color:#ffffff;text-decoration:none;font-weight:600;font-size:14px;padding:11px 20px;
border-radius:999px;">Open the platform</a></td></tr>"""
