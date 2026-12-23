"""The public page, not a green job or a date flag, is the freshness contract."""

import datetime
import html
import json
import re

from morning_prayer import PRAYER_LINES, render_prayer

VERSION = 1
ROLES = ("lead", "companion", "echo")


def manifest_script(readings, day, mode, prayer_line):
    manifest = {
        "version": VERSION,
        "layout": "morning-reading",
        "date": day.isoformat(),
        "editorial_mode": mode,
        "prayer_line": prayer_line,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "selections": {role: reading["selection_key"] for role, reading in zip(ROLES, readings)},
    }
    encoded = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script id="discipline-freshness" type="application/json">{encoded}</script>'


def text_present(markup):
    return bool(html.unescape(re.sub(r"<[^>]*>", "", markup)).strip())


def validate_page(page, day):
    """Raise on stale, incomplete, or mismatched output; return its manifest."""
    matches = re.findall(r'<script id="discipline-freshness" type="application/json">(.*?)</script>', page, re.S)
    if len(matches) != 1:
        raise ValueError("Missing or duplicate freshness manifest")
    manifest = json.loads(matches[0])
    expected = day.isoformat()
    if not isinstance(manifest, dict):
        raise ValueError("Malformed freshness manifest")
    if type(manifest.get("version")) is not int or manifest.get("version") != VERSION or manifest.get("date") != expected:
        raise ValueError("Wrong contract version or reading date")
    if manifest.get("layout") != "morning-reading":
        raise ValueError("Missing current morning layout")
    if manifest.get("editorial_mode") not in ("ai", "fixed"):
        raise ValueError("Unknown editorial mode")
    prayer_line = manifest.get("prayer_line")
    if (
        not isinstance(prayer_line, str) or prayer_line not in PRAYER_LINES
        or page.count(render_prayer(prayer_line)) != 1
    ):
        raise ValueError("Missing or incomplete morning prayer")
    selections = manifest.get("selections", {})
    if not isinstance(selections, dict) or set(selections) != set(ROLES):
        raise ValueError("Three distinct reading selections are required")
    authors = set()
    for role in ROLES:
        key = selections[role]
        if not isinstance(key, str) or not re.fullmatch(r"[a-z_]+:[A-Za-z0-9_]+", key):
            raise ValueError("Invalid selection key")
        authors.add(key.split(":")[0])
        blocks = re.findall(rf'<section\b([^>]*data-reading-role="{role}"[^>]*)>(.*?)</section>', page, re.S)
        if len(blocks) != 1 or f'data-selection-key="{html.escape(key, quote=True)}"' not in blocks[0][0]:
            raise ValueError(f"Missing, duplicate, or mismatched {role} reading")
        verse = re.search(r'<blockquote class="verse">(.*?)</blockquote>', blocks[0][1], re.S)
        if not verse or not text_present(verse[1]):
            raise ValueError(f"Empty {role} source text")
        if role == "lead":
            for pattern in (
                r'<p class="reading-summary"><strong>In brief[.]</strong>(.*?)</p>',
                r'<p class="reading-question" id="daily-question"><strong>Reflect[.]</strong>(.*?)</p>',
            ):
                block = re.search(pattern, blocks[0][1], re.S)
                if not block or not text_present(block[1]):
                    raise ValueError("Missing lead summary or reflection")
    if len(authors) != 3:
        raise ValueError("Three distinct authors are required")
    if manifest["editorial_mode"] == "fixed" and 'id="editorial-status"' not in page:
        raise ValueError("Fixed prompts must be visibly labelled")
    for pattern in (
        r'<section class="confluence"[^>]*>.*?<p>(.*?)</p>',
        r'<section class="carry"[^>]*>.*?<p class="action"><strong>Try today[.]</strong>(.*?)</p>',
        r'<details class="return">(.*?)</details>',
    ):
        block = re.search(pattern, page, re.S)
        if not block or not text_present(block[1]):
            raise ValueError("Incomplete Confluence, practice, or evening structure")
    evening = re.search(r'<details class="return">(.*?)</details>', page, re.S)[1]
    question = re.search(r'<p class="night-question">(.*?)</p>', evening, re.S)
    if not question or not text_present(question[1]) or f'data-note-date="{expected}"' not in evening:
        raise ValueError("Missing today's evening question")
    if f'data-discipline-date="{expected}"' not in page or "</body></html>" not in page:
        raise ValueError("Missing page date or incomplete document")
    trail = re.search(r'<details class="trail">(.*?)</details>\s*<footer>', page, re.S)
    if not trail or '<ul class="trail-list">' not in trail[1] or f'datetime="{expected}"' not in trail[1]:
        raise ValueError("Missing today's Seven-Day Trail entry")
    return manifest
