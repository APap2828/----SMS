"""
HTML report generator.
Renders the SMS summary as a self-contained HTML file using Jinja2.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .adb_reader import Conversation

TEMPLATES_DIR = Path(__file__).parent / "templates"


def generate(
    conversations: list[Conversation],
    summary: dict,
    output_dir: str = "./reports",
) -> str:
    """
    Render the HTML report and write it to output_dir.
    Returns the absolute path of the created file.
    """
    os.makedirs(output_dir, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    template = env.get_template("report.html.j2")

    generated_at = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"sms_report_{timestamp}.html"
    output_path = os.path.join(output_dir, filename)

    html = template.render(
        conversations=conversations,
        summary=summary,
        generated_at=generated_at,
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return os.path.abspath(output_path)
