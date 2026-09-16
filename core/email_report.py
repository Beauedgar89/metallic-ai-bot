"""
core/email_report.py
=====================
Converts a Markdown shift summary into email-safe themed HTML.

Email HTML rules (Outlook-safe):
  - Table-based layout, inline styles only
  - No flexbox, no external CSS, no border-radius reliance
  - Michelin palette: navy header, yellow accent
"""

import re

NAVY   = "#003A70"
YELLOW = "#FFCC00"
GRAY   = "#6B7280"
LIGHT  = "#F4F5F7"
WHITE  = "#FFFFFF"
DARK   = "#1A1D27"


def _md_inline(text: str) -> str:
    """Convert inline markdown (**bold**, *italic*) to HTML, escaping first."""
    text = (text.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;"))
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)
    return text


def markdown_to_email_html(markdown: str, title: str, subtitle: str) -> str:
    """
    Build a full themed HTML email from a markdown summary.
    Handles: ## / ** headers, - bullets, and paragraphs.
    """
    body_rows = []
    lines = markdown.split("\n")
    in_list = False

    def _close_list():
        nonlocal in_list
        if in_list:
            body_rows.append("</ul>")
            in_list = False

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            _close_list()
            continue

        # Section header: a line that is entirely **bold** (e.g. "**3. Downtime**")
        m = re.match(r"^\*\*(.+?)\*\*:?$", stripped)
        if m:
            _close_list()
            body_rows.append(
                f'<div style="background-color:{NAVY};color:{WHITE};'
                f'padding:10px 16px;margin:18px 0 0 0;font-size:15px;'
                f'font-weight:bold;border-left:4px solid {YELLOW};">'
                f'{_md_inline(m.group(1))}</div>'
            )
            continue

        # Bullet
        if stripped.startswith("- ") or stripped.startswith("• "):
            if not in_list:
                body_rows.append(
                    '<ul style="margin:8px 0 8px 0;padding-left:22px;'
                    'color:#222;font-size:14px;line-height:1.6;">'
                )
                in_list = True
            body_rows.append(f"<li>{_md_inline(stripped[2:])}</li>")
            continue

        # Plain paragraph
        _close_list()
        body_rows.append(
            f'<p style="margin:8px 0;color:#222;font-size:14px;'
            f'line-height:1.6;">{_md_inline(stripped)}</p>'
        )

    _close_list()
    body_html = "\n".join(body_rows)

    return f"""\
<html>
<body style="margin:0;padding:0;background-color:{LIGHT};
             font-family:'Segoe UI',Arial,sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:{LIGHT};padding:24px 0;">
    <tr><td align="center">
      <table role="presentation" width="640" cellpadding="0" cellspacing="0"
             style="background-color:{WHITE};border:1px solid #E3E5E8;">
        <!-- Header -->
        <tr>
          <td style="background-color:{NAVY};border-bottom:3px solid {YELLOW};
                     padding:20px 24px;">
            <div style="color:{WHITE};font-size:20px;font-weight:bold;">
              {title}
            </div>
            <div style="color:{YELLOW};font-size:13px;margin-top:4px;">
              {subtitle}
            </div>
          </td>
        </tr>
        <!-- Body -->
        <tr>
          <td style="padding:20px 24px;">
            {body_html}
          </td>
        </tr>
        <!-- Footer -->
        <tr>
          <td style="background-color:{LIGHT};padding:14px 24px;
                     border-top:1px solid #E3E5E8;color:{GRAY};font-size:12px;">
            MCal AI Assistant · Metallic Calender US2 · automated daily report
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
