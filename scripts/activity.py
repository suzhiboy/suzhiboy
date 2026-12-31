"""Render public GitHub activity and a looping contribution snake. Standard library only."""
import calendar
import json
import os
import re
from collections import Counter, deque
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree

OWNER = "suzhiboy"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
TAIL = 7


def repositories():
    """Only public repos. Limit the workflow token to GitHub's REST API."""
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    result = []
    for page in range(1, 101):
        url = f"https://api.github.com/users/{OWNER}/repos?type=owner&per_page=100&page={page}"
        with urlopen(Request(url, headers=headers), timeout=30) as r:
            rows = json.load(r)
        result.extend(row for row in rows if not row["private"])
        if len(rows) < 100:
            if not result:
                raise ValueError("No public repositories returned")
            return result
    raise ValueError("Repository pagination exceeded limit")


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-date" in a and "data-level" in a:
            self.days[date.fromisoformat(a["data-date"])] = int(a["data-level"])


def parse_grid(page):
    parser = Calendar()
    parser.feed(page)
    days = parser.days
    heading = re.search(r'([\d,]+)\s+contributions?\s+in the last year', page, re.I)
    if not heading or not 365 <= len(days) <= 372:
        raise ValueError("Incomplete public calendar. Keeping the previous images.")
    start = min(days)
    sunday = start - timedelta(days=(start.weekday() + 1) % 7)
    grid, months = {}, []
    for i, (day, level) in enumerate(sorted(days.items())):
        if day != start + timedelta(days=i) or not 0 <= level <= 4:
            raise ValueError("Invalid contribution day")
        col, row = divmod((day - sunday).days, 7)
        grid[col, row] = level
        if day.day == 1:
            months.append((col, calendar.month_abbr[day.month]))
    total = int(heading[1].replace(",", ""))
    if bool(total) != any(grid.values()):
        raise ValueError("Calendar totals do not match the grid")
    return total, grid, months


def snake_route(grid):
    """Chase the nearest remaining active cell without crossing the snake's body."""
    food = {p for p in grid if grid[p]}
    width = max(x for x, y in grid) + 1
    def sweep():
        return ([(x, 0) for x in range(-TAIL, 0)] +
                [(col, row if col % 2 == 0 else 6-row)
                 for col in range(width) for row in range(7)])

    route = [(x, 3) for x in range(-TAIL, 1)]
    food.difference_update(route)
    while food:
        head = route[-1]
        blocked = set(route[-TAIL:])
        queue = deque([head])
        previous = {head: None}
        while queue:
            x, y = cell = queue.popleft()
            if cell in food:
                break
            for p in [(x+1, y), (x, y-1), (x, y+1), (x-1, y)]:
                if p in previous or p in blocked:
                    continue
                if p in grid:
                    queue.append(p)
                    previous[p] = cell
        else:
            # Guaranteed non-intersecting fallback in case the head gets boxed in.
            return sweep()
        segment = []
        food.remove(cell)
        while cell != head:
            segment.append(cell)
            cell = previous[cell]
        route.extend(reversed(segment))
    if len(route) <= TAIL + 9:
        # Keep enough steps for the initial preview even on a nearly blank calendar.
        return sweep()
    return route


def motion(grid, route, step):
    """Synchronize the head, trailing segments and one-time cell fades."""
    end = len(route) - 1
    length = end + 28
    sec = min(.159, 40 / length)
    duration = sec * length
    def percent(tick):
        return f"{100 * tick / length:.4f}%"

    css = ['@media (prefers-reduced-motion:no-preference){',
           f'.segment{{animation:move {duration:.4f}s linear infinite}}',
           f'.snake{{animation:reset {duration:.4f}s linear infinite}}',
           '@keyframes move{']
    for i, (x, y) in enumerate(route):
        if 0 < i < end and all(2 * route[i][j] == route[i-1][j] + route[i+1][j]
                               for j in (0, 1)):
            continue
        css.append(f'{percent(i)}{{transform:translate({x*step:.2f}px,{y*step:.2f}px)}}')
    x, y = route[-1]
    css += [f'100%{{transform:translate({x*step:.2f}px,{y*step:.2f}px)}}}}',
            '@keyframes reset{0%,100%{opacity:0}',
            f'{percent(3)},{percent(end-TAIL)}{{opacity:1}}',
            f'{percent(end-TAIL+4)}{{opacity:0}}}}']
    for (x, y), level in grid.items():
        if not level:
            continue
        tick = max(.4, route.index((x, y)) - TAIL)
        name = f'e{x}_{y}'
        css += [f'#{name}{{animation:{name} {duration:.4f}s linear {-sec*9:.4f}s infinite}}',
                f'@keyframes {name}{{0%,{percent(tick-.4)}{{opacity:1}}'
                f'{percent(tick+.4)},{percent(length-10)}{{opacity:0}}100%{{opacity:1}}}}']
    # Start part-way across the board, including on cached/static previews.
    css.append(f' .snake{{animation-delay:{-sec*9:.4f}s}}')
    css.append('}')
    segments = ['<g class="snake">']
    for i, color in enumerate(['945962','b56762','d77b67','f48f6b','ffa26e','ffb375','ffca91','ffe3b6']):
        size = 10 + i * 1.1
        x, y = route[i + 9]
        segments.append(f'<g class="segment" style="animation-delay:{-sec*(i+9):.4f}s" '
                        f'transform="translate({x*step:.2f} {y*step:.2f})">'
                        f'<rect x="{-size/2:.2f}" y="{-size/2:.2f}" width="{size:.2f}" '
                        f'height="{size:.2f}" rx="5" fill="#{color}"/>')
        if i == TAIL:
            segments.append('<path d="M-3 -2v1m6 -1v1" stroke="#172142" stroke-linecap="round" stroke-width="3"/>')
        segments.append('</g>')
    segments.append('</g>')
    return '\n'.join(css), ''.join(segments)


def render(repos, page, compact=False):
    total, grid, months = parse_grid(page)
    own = [r for r in repos if not r["fork"] and r["name"].lower() != OWNER.lower()]
    stars = sum(r["stargazers_count"] for r in own)
    counts = Counter(r["language"] for r in own if r["language"])
    ranking = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    langs = ranking[:4]
    if len(ranking) > 4:
        langs.append(("Other", sum(n for _, n in ranking[4:])))
    if not langs:
        raise ValueError("No language data")
    width = max(x for x, y in grid) + 1
    step = 1120 / width
    grid_y = 380 if compact else 208
    height = grid_y + 181
    css, snake = motion(grid, snake_route(grid), step)
    title = f'{total:,} contributions in the last year, {len(repos)} public repositories, {stars:,} stars'
    desc = ', '.join(f'{escape(lang)} {n}' for lang, n in langs)
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" viewBox="0 0 1200 {height}" role="img">
<title>{title}</title>
<desc>Primary languages by public project, excluding forks and this profile: {desc}. A snake eats the public contribution calendar.</desc>
<defs>
 <linearGradient id="night" x2="1" y2=".3"><stop stop-color="#0b152e"/><stop offset="1" stop-color="#172548"/></linearGradient>
 <rect id="cell" x="-8.5" y="-8.5" width="17" height="17" rx="4"/>
 <clipPath id="board"><rect x="-30" y="-20" width="1160" height="169"/></clipPath>
</defs>
<style>
text{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif}}
{css}
</style>
<rect x=".8" y=".8" width="1198.4" height="{height-1.6}" rx="23" fill="url(#night)" stroke="#2b3d62" stroke-width="1.6"/>''']

    def text(x, y, string, size, color="c2d0eb", weight=500, anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size}" '
                     f'font-weight="{weight}" fill="#{color}">{escape(str(string))}</text>')

    def line(d):
        parts.append(f'<path d="{d}" stroke="#354568" stroke-width="1.5"/>')

    if compact:
        line("M40 167H1160")
        positions = [211, 606, 991]
    else:
        line("M551 34V124")
        positions = [120, 310, 470]
    for i, (number, label) in enumerate([(total, "Contributions"), (len(repos), "Public repos"), (stars, "Stars")]):
        text(positions[i], 84 if compact else 77, f'{number:,}', 65 if compact else 48,
             "ffbf92" if i == 0 else "f5f8ff", 650, "middle")
        text(positions[i], 134 if compact else 114, label, 36 if compact else 22, anchor="middle")

    lx, ly, span = (48, 215, 1104) if compact else (600, 57, 554)
    text(lx, ly, "Top languages", 35 if compact else 23, "f5f8ff", 600)
    text(lx + span, ly, "by repository", 30 if compact else 19, "b0c2df", anchor="end")
    palette = ["8cbaff", "a59fea", "ffb489", "84d7d2", "657da4"]
    offset = lx
    weights = [len(lang) + 3.6 for lang, _ in langs]
    for i, (lang, n) in enumerate(langs):
        color = palette[i]
        line_width = span * n / sum(counts.values())
        parts.append(f'<rect x="{offset:.2f}" y="{ly + (21 if compact else 16)}" '
                     f'width="{max(1,line_width-3):.2f}" height="{15 if compact else 10}" '
                     f'rx="4" fill="#{color}"><title>{escape(lang)} · {n}</title></rect>')
        offset += line_width
        x = lx + span * sum(weights[:i])/sum(weights)
        y = ly + (85 if compact else 60)
        parts.append(f'<circle cx="{x+6:.2f}" cy="{y-(11 if compact else 6)}" '
                     f'r="{9 if compact else 5.7}" fill="#{color}"/>')
        text(x+(27 if compact else 19), y, lang, 33 if compact else 19, "dfebff")
    if not compact:
        line("M40 150H1160")
    for col, month in months:
        if col <= width-2:
            text(40+col*step, grid_y-22, month, 23 if compact else 18, "a1b5d9")

    parts.append(f'<g transform="translate({40+step/2:.2f} {grid_y})" clip-path="url(#board)">')
    levels = ["26385b","4468a6","608bda","8eb5ff","c7e3ff"]
    for (x, y), level in grid.items():
        pos = f'x="{x*step:.2f}" y="{y*step:.2f}"'
        parts.append(f'<use href="#cell" {pos} fill="#{levels[0]}"/>')
        if level:
            parts.append(f'<use id="e{x}_{y}" href="#cell" {pos} fill="#{levels[level]}"/>')
    parts.extend([snake, '</g>', '</svg>'])
    svg = '\n'.join(parts) + '\n'
    ElementTree.fromstring(svg)
    return svg


def publish(repos, page):
    files = {"activity.svg": render(repos, page), "activity-mobile.svg": render(repos, page, True)}
    for name, data in files.items():
        (ASSETS / name).write_bytes(data.encode("utf-8"))


if __name__ == "__main__":
    with urlopen(f"https://github.com/users/{OWNER}/contributions", timeout=30) as response:
        calendar_html = response.read().decode("utf-8")
    publish(repositories(), calendar_html)
