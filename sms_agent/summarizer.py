"""
Claude API summarizer.
Takes a list of Conversation objects and returns a structured summary dict.
"""

import json
import logging

import anthropic

from .adb_reader import Conversation

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an SMS inbox analyst. Your task is to analyze SMS messages and produce a clear, structured summary.

Respond in the same language as the majority of the messages (Hebrew if messages are in Hebrew, English otherwise, or mixed if truly mixed).

Return ONLY a valid JSON object with this exact structure — no markdown fences, no preamble, nothing else:
{
  "overall_summary": "2-3 sentence overview of the entire inbox",
  "daily_summary": [
    {"date": "YYYY-MM-DD", "summary": "what happened that day"}
  ],
  "conversations": [
    {
      "sender": "sender name or number",
      "topic": "main topic of this conversation in 1 sentence",
      "key_messages": ["most important message 1", "most important message 2"],
      "action_required": true,
      "action_description": "what action is needed, if any — empty string if none"
    }
  ],
  "important_alerts": [
    "any bank alerts, appointments, deadlines (as plain-text summaries — do NOT include actual OTP/password values)"
  ],
  "statistics": {
    "total_messages": 0,
    "total_senders": 0,
    "date_range": "from X to Y",
    "most_active_sender": "name"
  }
}

Rules:
- Respond with valid JSON only
- For Hebrew content, write summary values in Hebrew
- Never include actual OTP codes, PINs, or passwords in any field
- Label obvious spam with topic "ספאם" (Hebrew) or "spam" (English) and set action_required to false
- Be concise but informative
"""


def _build_inbox_text(conversations: list[Conversation]) -> str:
    total_messages = sum(c.message_count for c in conversations)
    all_dates = [m.date for c in conversations for m in c.messages]
    earliest = min(all_dates).strftime("%Y-%m-%d") if all_dates else "N/A"
    latest = max(all_dates).strftime("%Y-%m-%d") if all_dates else "N/A"

    lines = [
        f"Total messages: {total_messages}",
        f"Date range: {earliest} to {latest}",
        f"Number of senders: {len(conversations)}",
        "",
        "--- CONVERSATIONS ---",
        "",
    ]

    for conv in conversations:
        date_range = (
            f"{conv.earliest_date.strftime('%Y-%m-%d')} – {conv.latest_date.strftime('%Y-%m-%d')}"
        )
        lines.append(
            f"[Sender: {conv.sender} | {conv.message_count} messages | {date_range}]"
        )
        for msg in conv.messages:
            timestamp = msg.date.strftime("%Y-%m-%d %H:%M")
            lines.append(f"[{timestamp}] {msg.body}")
        lines.append("")

    return "\n".join(lines)


def summarize(conversations: list[Conversation]) -> dict:
    """
    Call the Claude API to summarize the SMS conversations.
    Returns a parsed summary dict. Falls back to a minimal error dict on failure.
    """
    client = anthropic.Anthropic()
    inbox_text = _build_inbox_text(conversations)

    user_message = f"Here is the SMS inbox content to analyze:\n\n<inbox>\n{inbox_text}\n</inbox>\n\nAnalyze the above SMS inbox and return the JSON summary."

    try:
        with client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            final = stream.get_final_message()

        raw_text = final.content[0].text.strip()
        return json.loads(raw_text)

    except json.JSONDecodeError:
        logger.warning("Claude returned invalid JSON. Falling back to minimal summary.")
        logger.debug("Raw response: %s", raw_text if "raw_text" in dir() else "N/A")
        return _fallback_summary(conversations)

    except anthropic.RateLimitError:
        raise

    except anthropic.APIError as e:
        logger.error("Claude API error: %s", e)
        return _fallback_summary(conversations)


def _fallback_summary(conversations: list[Conversation]) -> dict:
    total = sum(c.message_count for c in conversations)
    all_dates = [m.date for c in conversations for m in c.messages]
    earliest = min(all_dates).strftime("%Y-%m-%d") if all_dates else "N/A"
    latest = max(all_dates).strftime("%Y-%m-%d") if all_dates else "N/A"
    most_active = max(conversations, key=lambda c: c.message_count).sender if conversations else "N/A"

    return {
        "overall_summary": "Summary unavailable — Claude API did not return a valid response.",
        "daily_summary": [],
        "conversations": [
            {
                "sender": c.sender,
                "topic": "",
                "key_messages": [],
                "action_required": False,
                "action_description": "",
            }
            for c in conversations
        ],
        "important_alerts": [],
        "statistics": {
            "total_messages": total,
            "total_senders": len(conversations),
            "date_range": f"from {earliest} to {latest}",
            "most_active_sender": most_active,
        },
    }
