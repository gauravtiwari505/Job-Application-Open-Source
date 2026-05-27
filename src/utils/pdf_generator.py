import logging
import re
import tempfile
from pathlib import Path

from jinja2 import Template

logger = logging.getLogger(__name__)

try:
    from weasyprint import HTML
    WEASYPRINT_AVAILABLE = True
except (ImportError, OSError) as e:
    WEASYPRINT_AVAILABLE = False
    logger.warning(f"WeasyPrint not available ({e}). PDF generation will be skipped.")

CV_HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
    @page {
        size: A4;
        margin: 0.8cm 1.2cm;
    }
    body {
        font-family: 'Helvetica Neue', Arial, sans-serif;
        font-size: 8.5pt;
        line-height: 1.25;
        color: #333;
        max-height: 100vh;
        overflow: hidden;
    }
    h1 {
        font-size: 18pt;
        margin-bottom: 0;
        color: #1a1a1a;
        letter-spacing: 0.5pt;
    }
    .subtitle {
        font-size: 10pt;
        color: #2563eb;
        font-weight: 600;
        margin: 1pt 0 2pt 0;
    }
    .contact-info {
        font-size: 7.5pt;
        color: #555;
        margin-bottom: 2pt;
        padding-bottom: 5pt;
        border-bottom: 2px solid #2563eb;
    }
    .contact-info span {
        margin-right: 3pt;
    }
    .contact-info .sep {
        color: #ccc;
        margin: 0 3pt;
    }
    h2 {
        font-size: 9.5pt;
        border-bottom: 1px solid #ddd;
        padding-bottom: 1pt;
        margin-top: 6pt;
        margin-bottom: 3pt;
        color: #2563eb;
        text-transform: uppercase;
        letter-spacing: 0.8pt;
    }
    h3 {
        font-size: 8.5pt;
        margin-bottom: 0;
        margin-top: 4pt;
        color: #1a1a1a;
    }
    p {
        margin: 1pt 0;
    }
    li {
        margin: 0;
    }
    ul {
        margin: 1pt 0;
        padding-left: 14pt;
    }
    .job-header {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        margin-top: 4pt;
        margin-bottom: 0;
    }
    .job-title-company {
        font-weight: 700;
        font-size: 8.5pt;
        color: #1a1a1a;
    }
    .job-company {
        font-weight: 400;
        color: #555;
    }
    .job-location {
        font-weight: 400;
        color: #555;
        font-size: 7.5pt;
    }
    .job-dates {
        font-size: 7.5pt;
        color: #666;
        font-style: italic;
        white-space: nowrap;
        flex-shrink: 0;
    }
    .edu-header {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        margin-top: 3pt;
        margin-bottom: 0;
    }
    .edu-title {
        font-weight: 700;
        font-size: 8.5pt;
    }
    .edu-detail {
        font-size: 7.5pt;
        color: #666;
        font-style: italic;
    }
    strong {
        font-weight: 700;
    }
    em {
        font-style: italic;
    }
    a {
        color: #2563eb;
        text-decoration: none;
    }
</style>
</head>
<body>
{{ content }}
</body>
</html>"""


def _apply_inline_formatting(text: str) -> str:
    """Convert inline markdown to HTML: **bold**, *italic*, [text](url)."""
    # Links: [text](url)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)
    # Bold: **text**
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    # Italic: *text*
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    return text


def _is_contact_line(text: str) -> bool:
    """Detect if a line is a contact info line (pipes + email/phone/linkedin)."""
    if '|' not in text:
        return False
    lower = text.lower()
    contact_signals = ['@', 'linkedin', 'phone', 'email', 'github', 'location']
    return sum(1 for s in contact_signals if s in lower) >= 2


def _is_date_like(text: str) -> bool:
    """Check if text looks like a date range (e.g. '2021 - Present', '2019 - 2021')."""
    return bool(re.search(r'\d{4}\s*[-\u2013]\s*(\d{4}|[Pp]resent)', text))


def _parse_pipe_separated(text: str) -> list[str]:
    """Split pipe-separated text into parts."""
    return [p.strip() for p in text.split('|') if p.strip()]


def _build_contact_html(parts: list[str]) -> str:
    """Build contact info HTML from pipe-separated parts."""
    sep = '<span class="sep">|</span>'
    spans = [f'<span>{_apply_inline_formatting(p)}</span>' for p in parts]
    return f'<div class="contact-info">{sep.join(spans)}</div>'


def _build_job_header_html(parts: list[str]) -> str:
    """Build structured job header from parts like [Title, Company, Location, Dates]."""
    title = parts[0] if len(parts) > 0 else ""
    company = parts[1] if len(parts) > 1 else ""
    location = parts[2] if len(parts) > 2 else ""
    dates = parts[3] if len(parts) > 3 else ""

    # If no separate dates part, check if location is actually dates
    if not dates and _is_date_like(location):
        dates = location
        location = ""
    # If only 2 parts and second is date-like
    if len(parts) == 2 and _is_date_like(company):
        dates = company
        company = ""

    left = f'<span class="job-title-company">{title}</span>'
    if company:
        left += f' <span class="job-company">| {company}</span>'
    if location:
        left += f' <span class="job-location">| {location}</span>'

    right = f'<span class="job-dates">{dates}</span>' if dates else ""

    return f'<div class="job-header">{left}{right}</div>'


def _build_edu_header_html(parts: list[str]) -> str:
    """Build education header from parts like [Degree, University, Year]."""
    degree = parts[0] if len(parts) > 0 else ""
    school = parts[1] if len(parts) > 1 else ""
    year = parts[2] if len(parts) > 2 else ""

    left = f'<span class="edu-title">{degree}</span>'
    if school:
        left += f' <span class="job-company">| {school}</span>'
    right = f'<span class="edu-detail">{year}</span>' if year else ""

    return f'<div class="edu-header">{left}{right}</div>'


def markdown_to_html_simple(markdown_text: str) -> str:
    """Convert CV markdown to structured HTML with professional formatting."""
    lines = markdown_text.split("\n")
    html_lines = []
    in_list = False
    after_h1 = False
    in_education_section = False

    i = 0
    while i < len(lines):
        stripped = lines[i].strip()

        def close_list():
            nonlocal in_list
            if in_list:
                html_lines.append("</ul>")
                in_list = False

        # --- Headings ---
        if stripped.startswith("# "):
            close_list()
            html_lines.append(f"<h1>{_apply_inline_formatting(stripped[2:])}</h1>")
            after_h1 = True
            in_education_section = False
            i += 1
            continue

        if stripped.startswith("## "):
            close_list()
            section_name = stripped[3:]
            html_lines.append(f"<h2>{_apply_inline_formatting(section_name)}</h2>")
            in_education_section = 'education' in section_name.lower()
            after_h1 = False
            i += 1
            continue

        if stripped.startswith("### "):
            close_list()
            content = stripped[4:]
            parts = _parse_pipe_separated(content)
            if len(parts) >= 2:
                if in_education_section:
                    html_lines.append(_build_edu_header_html(parts))
                else:
                    html_lines.append(_build_job_header_html(parts))
            else:
                html_lines.append(f"<h3>{_apply_inline_formatting(content)}</h3>")
            after_h1 = False
            i += 1
            continue

        # --- List items ---
        if stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            html_lines.append(f"<li>{_apply_inline_formatting(stripped[2:])}</li>")
            after_h1 = False
            i += 1
            continue

        # --- Empty lines ---
        if stripped == "":
            close_list()
            # Keep after_h1 true through blank lines (subtitle may follow)
            i += 1
            continue

        # --- Standalone bold line: **text** ---
        bold_match = re.match(r'^\*\*(.+)\*\*$', stripped)
        if bold_match:
            close_list()
            bold_content = bold_match.group(1)

            # After h1: this is the professional subtitle
            if after_h1:
                html_lines.append(f'<div class="subtitle">{bold_content}</div>')
                after_h1 = False
                i += 1
                continue

            # Check if it's a pipe-separated job/edu header
            parts = _parse_pipe_separated(bold_content)
            if len(parts) >= 2:
                # Peek ahead for italic date line
                date_line = ""
                if i + 1 < len(lines):
                    next_stripped = lines[i + 1].strip()
                    italic_match = re.match(r'^\*(.+)\*$', next_stripped)
                    if italic_match:
                        date_line = italic_match.group(1)
                        i += 1  # consume the date line

                if date_line:
                    parts.append(date_line)

                if in_education_section:
                    html_lines.append(_build_edu_header_html(parts))
                else:
                    html_lines.append(_build_job_header_html(parts))
                i += 1
                continue

            # Standalone bold paragraph (e.g. skill category header)
            html_lines.append(f'<p><strong>{bold_content}</strong></p>')
            after_h1 = False
            i += 1
            continue

        # --- Italic date line on its own: *2021 - Present* ---
        italic_match = re.match(r'^\*(.+)\*$', stripped)
        if italic_match:
            close_list()
            html_lines.append(f'<div class="job-dates">{italic_match.group(1)}</div>')
            after_h1 = False
            i += 1
            continue

        # --- Contact info line (pipes + email/linkedin/etc) ---
        if _is_contact_line(stripped):
            close_list()
            parts = _parse_pipe_separated(stripped)
            html_lines.append(_build_contact_html(parts))
            after_h1 = False
            i += 1
            continue

        # --- Bold-prefixed pipe line: **Title** | Company | Location ---
        bold_prefix_match = re.match(r'^\*\*(.+?)\*\*\s*\|(.+)$', stripped)
        if bold_prefix_match:
            close_list()
            title_part = bold_prefix_match.group(1)
            rest = bold_prefix_match.group(2)
            parts = [title_part] + [p.strip() for p in rest.split('|') if p.strip()]

            # Peek ahead for italic date line
            date_line = ""
            if i + 1 < len(lines):
                next_stripped = lines[i + 1].strip()
                italic_date = re.match(r'^\*(.+)\*$', next_stripped)
                if italic_date:
                    date_line = italic_date.group(1)
                    i += 1

            if date_line:
                parts.append(date_line)

            if in_education_section:
                html_lines.append(_build_edu_header_html(parts))
            else:
                html_lines.append(_build_job_header_html(parts))
            after_h1 = False
            i += 1
            continue

        # --- Fallback: paragraph ---
        close_list()
        html_lines.append(f"<p>{_apply_inline_formatting(stripped)}</p>")
        after_h1 = False
        i += 1

    if in_list:
        html_lines.append("</ul>")

    return "\n".join(html_lines)


def generate_cv_pdf(markdown_content: str, output_path: str | Path | None = None) -> Path:
    """Generate a PDF from markdown CV content."""
    if not WEASYPRINT_AVAILABLE:
        raise RuntimeError(
            "WeasyPrint is not available. Install system dependencies: "
            "brew install pango glib (macOS) or apt-get install libpango-1.0-0 (Linux)"
        )

    html_content = markdown_to_html_simple(markdown_content)
    full_html = Template(CV_HTML_TEMPLATE).render(content=html_content)

    if output_path is None:
        output_path = Path(tempfile.mktemp(suffix=".pdf"))
    else:
        output_path = Path(output_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    HTML(string=full_html).write_pdf(str(output_path))
    logger.info(f"Generated CV PDF: {output_path}")
    return output_path
