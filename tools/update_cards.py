#!/usr/bin/env python3
"""Redraw the two profile cards: the contribution trail and the latest commits.

The workflow in .github/workflows/refresh-cards.yml runs this every 3 hours
and commits whatever changed in cards/. It can also be run by hand:

    GH_TOKEN=$(gh auth token) python tools/update_cards.py

It only writes into cards/, so a failed run never touches the rest of the repo.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import urllib.request

USER = os.environ.get("PROFILE_USER", "Outlaw-saw")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
ROOT = pathlib.Path(__file__).resolve().parent.parent
CARDS = ROOT / "cards"

INK = "#241a12"
PAPER = "#eadfc6"
SEPIA = "#6b563f"
RED = "#8f2b23"
LEVELS = ["#d9caa9", "#c3aa7b", "#9c7b4a", "#6b4d28", "#8f2b23"]

HEADERS = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {TOKEN}",
    "User-Agent": "outlaw-profile-cards",
}


def api(path: str):
    """Read one public GitHub REST endpoint."""
    req = urllib.request.Request("https://api.github.com" + path, headers=HEADERS)
    with urllib.request.urlopen(req) as response:
        return json.load(response)


def graphql(query: str, variables: dict):
    """Ask GitHub's GraphQL API one question."""
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as response:
        answer = json.load(response)
    if answer.get("errors"):
        raise RuntimeError(answer["errors"])
    return answer["data"]


def fetch_calendar():
    """The contribution calendar: one entry per day for the last year."""
    query = """
      query($login: String!) {
        user(login: $login) {
          contributionsCollection {
            contributionCalendar {
              totalContributions
              weeks { contributionDays { date contributionCount } }
            }
          }
        }
      }
    """
    data = graphql(query, {"login": USER})
    collection = (data.get("user") or {}).get("contributionsCollection") or {}
    calendar = collection.get("contributionCalendar") or {}
    days = [day for week in calendar.get("weeks", []) for day in week["contributionDays"]]
    return calendar.get("totalContributions", 0), days


def fetch_commits():
    """Newest commits across the public repositories, one row per commit."""
    rows = []
    repos = api(f"/users/{USER}/repos?per_page=100&sort=updated")
    for repo in repos:
        if repo.get("fork"):
            continue
        name = repo["name"]
        try:
            commits = api(f"/repos/{USER}/{name}/commits?author={USER}&per_page=3")
        except Exception as problem:  # an empty repo has no commits endpoint result
            print(f"  skipped {name}: {problem}")
            continue
        for commit in commits:
            message = (commit["commit"]["message"] or "").splitlines()[0]
            when = commit["commit"]["author"]["date"]
            rows.append((when, name, message))
    rows.sort(key=lambda row: row[0], reverse=True)
    return rows[:6]


def level(count: int) -> int:
    if count == 0:
        return 0
    if count < 3:
        return 1
    if count < 6:
        return 2
    if count < 10:
        return 3
    return 4


def streaks(counts: dict[dt.date, int], today: dt.date):
    """Longest run of days with contributions, and the run ending today."""
    longest = current = 0
    for day in sorted(counts):
        if counts[day] > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    run = 0
    day = today
    if counts.get(today, 0) == 0:
        day -= dt.timedelta(days=1)  # today may simply not be over yet
    while counts.get(day, 0) > 0:
        run += 1
        day -= dt.timedelta(days=1)
    return longest, run


def render_heatmap(total: int, days: list[dict]) -> str:
    cell, gap, left, top = 12, 3, 56, 84
    step = cell + gap

    # One column per week, rows Sunday..Saturday, like a calendar.
    cells = []
    column = 0
    previous_row = None
    for day in days:
        date = dt.date.fromisoformat(day["date"])
        row = (date.weekday() + 1) % 7  # Sunday = 0
        if previous_row is not None and row == 0:
            column += 1
        previous_row = row
        cells.append((column, row, day, date))

    width = max(920, left + (column + 1) * step + 40)
    height = top + 7 * step + 70

    counts = {dt.date.fromisoformat(d["date"]): d["contributionCount"] for d in days}
    longest, current = streaks(counts, dt.date.today())

    parts = []
    month_seen = None
    for col, row, day, date in cells:
        month = date.strftime("%Y-%m")
        if month != month_seen:
            month_seen = month
            parts.append(
                f'<text x="{left + col * step}" y="{top - 14}" font-family="\'Courier New\', monospace" '
                f'font-size="11" fill="{SEPIA}">{date.strftime("%b")}</text>'
            )
        colour = LEVELS[level(day["contributionCount"])]
        x, y = left + col * step, top + row * step
        parts.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{colour}" '
            f'stroke="{INK}" stroke-opacity="0.18" stroke-width="0.6">'
            f'<title>{day["date"]}: {day["contributionCount"]} contributions</title></rect>'
        )

    for d, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        parts.append(
            f'<text x="{left - 10}" y="{top + d * step + 10}" text-anchor="end" '
            f'font-family="\'Courier New\', monospace" font-size="10" fill="{SEPIA}">{name}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Contribution trail of {USER}">
  <rect width="{width}" height="{height}" fill="{PAPER}"/>
  <rect x="6" y="6" width="{width - 12}" height="{height - 12}" fill="none" stroke="{INK}" stroke-width="2"/>
  <text x="{left}" y="46" font-family="'Rye', 'Bookman Old Style', Georgia, serif" font-size="22" letter-spacing="4" fill="{INK}">THE TRAIL SO FAR</text>
  <text x="{width - left}" y="46" text-anchor="end" font-family="'Courier New', monospace" font-size="12" letter-spacing="2" fill="{SEPIA}">{total} CONTRIBUTIONS &#183; LAST 12 MONTHS</text>
  <line x1="{left}" y1="58" x2="{width - left}" y2="58" stroke="{SEPIA}" stroke-width="1"/>
  {"".join(parts)}
  <text x="{left}" y="{height - 24}" font-family="Georgia, 'Times New Roman', serif" font-style="italic" font-size="14" fill="{INK}">Longest ride: {longest} days &#183; current streak: {current} days</text>
</svg>
"""


def shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def render_activity(rows: list[tuple[str, str, str]]) -> str:
    width, top, row_h = 920, 84, 34
    height = top + max(len(rows), 1) * row_h + 30

    parts = []
    if not rows:
        parts.append(
            f'<text x="48" y="{top + 20}" font-family="Georgia, serif" font-style="italic" '
            f'font-size="15" fill="{SEPIA}">The camp is quiet. No public commits on the trail yet.</text>'
        )
    for i, (when, repo, message) in enumerate(rows):
        y = top + i * row_h + 20
        day = dt.datetime.fromisoformat(when.replace("Z", "+00:00")).strftime("%b %d")
        parts.append(
            f'<text x="48" y="{y}" font-family="\'Courier New\', monospace" font-size="11" fill="{SEPIA}">{day}</text>'
            f'<text x="150" y="{y}" font-family="Georgia, \'Times New Roman\', serif" font-size="14" '
            f'font-weight="bold" fill="{RED}">{html.escape(shorten(repo, 22))}</text>'
            f'<text x="400" y="{y}" font-family="Georgia, \'Times New Roman\', serif" font-size="14" '
            f'fill="{INK}">{html.escape(shorten(message, 58))}</text>'
        )
        parts.append(f'<circle cx="382" cy="{y - 5}" r="2" fill="{SEPIA}"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Latest commits of {USER}">
  <rect width="{width}" height="{height}" fill="{PAPER}"/>
  <rect x="6" y="6" width="{width - 12}" height="{height - 12}" fill="none" stroke="{INK}" stroke-width="2"/>
  <text x="48" y="46" font-family="'Rye', 'Bookman Old Style', Georgia, serif" font-size="22" letter-spacing="4" fill="{INK}">LATEST FROM THE CAMP</text>
  <text x="{width - 48}" y="46" text-anchor="end" font-family="'Courier New', monospace" font-size="12" letter-spacing="2" fill="{SEPIA}">RECENT PUBLIC COMMITS</text>
  <line x1="48" y1="58" x2="{width - 48}" y2="58" stroke="{SEPIA}" stroke-width="1"/>
  {"".join(parts)}
</svg>
"""


def main() -> None:
    if not TOKEN:
        raise SystemExit("No token: set GH_TOKEN (or GITHUB_TOKEN) before running this.")
    CARDS.mkdir(exist_ok=True)

    total, days = fetch_calendar()
    (CARDS / "heatmap.svg").write_text(render_heatmap(total, days), encoding="utf-8")
    print(f"heatmap.svg: {total} contributions over {len(days)} days")

    pushes = fetch_commits()
    (CARDS / "activity.svg").write_text(render_activity(pushes), encoding="utf-8")
    print(f"activity.svg: {len(pushes)} recent commits")


if __name__ == "__main__":
    main()
