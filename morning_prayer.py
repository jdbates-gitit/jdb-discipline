"""Fixed prayer wording and the rotation of the visible line."""

from datetime import date
from html import escape


PRAYER_LINES = {
    "source": "Oh breathing Source of all existence, from whom all things emerge,\nmay Your sacred presence be recognized and honored in everything we do.",
    "creation": "May the feminine, creative, life-giving expression of the Divine become manifest in our earthly reality.",
    "fullness": "May Your loving desire for the fullness of divine expression be realized here on earth.",
    "nourishment": "Nourish us physically, emotionally, and spiritually, with everything necessary for our flourishing.",
    "release": "Release us from everything that binds us, as we release others from the grip of our resentment.",
    "belonging": "May we never become lost in the illusion of our separation from You, or the darkness that comes from forgetting our divine origin.",
    "participation": "May the creative expression of the Divine, the power of life, and the radiance of existence be grounded in me, expressed through me, and made real through my conscious participation.",
}


def prayer_plan(state, day):
    """Offer unused lines from the current cycle, oldest first for the fallback."""
    published = {}
    for entry in state.get("history", []):
        try:
            entry_day = date.fromisoformat(entry["date"])
        except (KeyError, TypeError, ValueError):
            continue
        position = entry.get("prayer_position")
        if (entry_day <= day and entry.get("prayer_line") in PRAYER_LINES
                and type(position) is int and position >= 0):
            published[entry_day] = entry

    if day in published:
        entry = published[day]
        return entry["prayer_position"], (entry["prayer_line"],)
    if not published:
        return 0, tuple(PRAYER_LINES)

    latest = published[max(published)]
    position = latest["prayer_position"] + 1
    cycle_start = position - position % len(PRAYER_LINES)
    used = {entry["prayer_line"] for entry in published.values()
            if cycle_start <= entry["prayer_position"] < position}
    if position == cycle_start:
        # The last line of a cycle remains available after the first edition.
        used.add(latest["prayer_line"])
    return position, tuple(key for key in PRAYER_LINES if key not in used)


def render_prayer(line):
    highlighted = escape(PRAYER_LINES[line]).replace("\\n", " ")
    full_prayer = "\\n".join(
        "<p>" + escape(text).replace("\\n", "<br>") + "</p>"
        for text in PRAYER_LINES.values()
    )
    return f"""<section class="morning-prayer" aria-labelledby="prayer-heading">
<h2 class="eyebrow" id="prayer-heading">Begin with prayer</h2>
<p class="prayer-line" data-prayer-line="{line}">{highlighted}</p>
<details class="full-prayer">
<summary>Read the full prayer</summary>
<div class="prayer-body">
<p class="prayer-caption">A meditation inspired by the Lord’s Prayer</p>
<div class="prayer-text">
{full_prayer}
<p>Amen.</p>
</div>
</div>
</details>
</section>"""
