#!/usr/bin/env python3
"""
SMS Inbox Reader and Summarizer

Reads SMS messages from a connected Android phone via ADB,
summarizes them using the Claude API, and generates an HTML report.

Usage:
    python main.py [--limit N] [--output-dir PATH] [--no-summary] [--adb-path PATH]

Options:
    --limit N          Max number of SMS to read (default: 500, 0 = all)
    --output-dir PATH  Directory for the HTML report (default: ./reports)
    --no-summary       Skip the Claude API call; generate report with raw messages only
    --adb-path PATH    Path to the adb binary (default: adb)
"""

import argparse
import logging
import sys
import time

from dotenv import load_dotenv

load_dotenv()

import anthropic

from sms_agent.adb_reader import DeviceNotConnectedError, EmptyInboxError, check_device, read_sms
from sms_agent.report import generate
from sms_agent.summarizer import summarize, _fallback_summary

logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")


def main():
    parser = argparse.ArgumentParser(
        description="Read SMS from Android via ADB and generate an HTML summary report."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=500,
        help="Max number of SMS messages to read (0 = all, default: 500)",
    )
    parser.add_argument(
        "--output-dir",
        default="./reports",
        help="Directory for the HTML report (default: ./reports)",
    )
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="Skip the Claude API call and generate a report with raw messages only",
    )
    parser.add_argument(
        "--adb-path",
        default="adb",
        help="Path to the adb binary (default: adb)",
    )
    args = parser.parse_args()

    # ── 1. Check device ──────────────────────────────────────────────────────
    try:
        check_device(adb_path=args.adb_path)
    except DeviceNotConnectedError as e:
        print(f"\n❌  {e}\n", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print(
            f"\n❌  adb not found at '{args.adb_path}'. "
            "Install Android platform-tools and make sure adb is on your PATH.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    # ── 2. Read SMS ──────────────────────────────────────────────────────────
    print(f"📲  Reading SMS messages (limit: {'all' if args.limit == 0 else args.limit})…")
    try:
        conversations = read_sms(limit=args.limit, adb_path=args.adb_path)
    except EmptyInboxError:
        print("📭  SMS inbox is empty. Nothing to summarize.")
        sys.exit(0)

    total = sum(c.message_count for c in conversations)
    print(f"✅  Read {total} messages from {len(conversations)} senders.")

    # ── 3. Summarize ─────────────────────────────────────────────────────────
    if args.no_summary:
        print("⏭   Skipping Claude summary (--no-summary).")
        summary = _fallback_summary(conversations)
    else:
        print("🤖  Calling Claude to summarize…")
        try:
            summary = summarize(conversations)
        except anthropic.AuthenticationError:
            print(
                "\n❌  Invalid ANTHROPIC_API_KEY. Check your .env file.\n",
                file=sys.stderr,
            )
            sys.exit(1)
        except anthropic.RateLimitError:
            print("⏳  Rate limit hit. Retrying in 60 seconds…")
            time.sleep(60)
            try:
                summary = summarize(conversations)
            except anthropic.RateLimitError:
                print("\n❌  Rate limit persists. Try again later.\n", file=sys.stderr)
                sys.exit(1)
        print("✅  Summary generated.")

    # ── 4. Generate report ───────────────────────────────────────────────────
    print("📄  Generating HTML report…")
    report_path = generate(conversations, summary, output_dir=args.output_dir)
    print(f"\n✅  Report saved to:\n    {report_path}\n")


if __name__ == "__main__":
    main()
