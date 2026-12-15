"""Customer Signal demo: builds index.html, one static page.

The app itself (Overview, Requests, Shipped, Sources, Request detail) is rendered by
visibility/scripts/voc_app.py from the computed aggregates; this script only supplies the
weekly reports for the Sources tab (markdown from reports/ -> HTML) and writes the file.
No server, no dependencies beyond PyYAML. Rebuild after any data change:

    python3 visibility/scripts/aggregate.py && python3 build_site.py

This is a sanitized demo mirror; see README.md for what that means and its limits.
"""
import html
import importlib.util
import json
import os
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "index.html"
GATE_PASSWORD = "Broken$Record"   # client-side gate in a public repo: a casual lock, not security

STREAMS = [
    ("commercial-engine", "Commercial Engine"),
    ("mobile", "Mobile"),
    ("pre-sales", "Pre-sales"),
]
PERIODS = [("weekly", "Weekly")]

META_RE = re.compile(
    r"<!--\s*feedback-intel:\s*audience=(?P<audience>\S+)\s+period=(?P<period>\S+)\s+"
    r"label=(?P<label>\S+)\s+window_from=(?P<wf>\S+)\s+window_to=(?P<wt>\S+)\s*-->"
)

SENT = {"positive": "pos", "negative": "neg", "neutral": "neu"}
INT = {"churn-threatening": "churn", "strong": "strong", "mild": "mild", "unknown": "unknown"}


# ── markdown → HTML (faithful to the .md, not a general-purpose parser) ────────────────────
def inline(t: str) -> str:
    t = html.escape(t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*(?!\*)([^*\n]+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", t)
    return t


def sent_int_cell(raw: str) -> str:
    parts = [p.strip() for p in raw.split("·")]
    out = []
    for p in parts:
        word = re.sub(r"[*]", "", p).strip()
        if word in SENT:
            out.append(f'<span class="sent sent-{SENT[word]}">{html.escape(word)}</span>')
        elif word in INT:
            out.append(f'<span class="chip int-{INT[word]}">{html.escape(word)}</span>')
        else:
            out.append(inline(p))
    return " ".join(out)


def render_table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    header = cells[0]
    body = cells[2:]  # skip the separator row
    seg_i = header.index("Segment") if "Segment" in header else -1
    si_i = header.index("Sentiment · Intensity") if "Sentiment · Intensity" in header else -1
    co_i = header.index("Company") if "Company" in header else -1
    who_i = header.index("Who") if "Who" in header else -1
    rank = header[0] == "#"
    th = "".join(f"<th>{inline(h)}</th>" for h in header)
    trs = []
    for r in body:
        # An unresolved company has no reliable identity attached — the literal word "unknown"
        # next to a contact name reads like a bug, not a fact. Blank both rather than assert
        # an identity the pipeline itself couldn't resolve.
        unresolved = co_i != -1 and r[co_i] == "unknown"
        tds = []
        for i, c in enumerate(r):
            if i == 0 and rank:
                tds.append(f'<td class="rank"><span>{html.escape(c)}</span></td>')
            elif i == co_i and unresolved:
                tds.append('<td class="co">—</td>')
            elif i == who_i and unresolved:
                tds.append('<td>—</td>')
            elif i == seg_i:
                tds.append(f'<td><span class="chip seg">{html.escape(c)}</span></td>')
            elif i == si_i:
                tds.append(f'<td class="si-cell">{sent_int_cell(c)}</td>')
            else:
                cls = ' class="co"' if i == co_i else ""
                tds.append(f"<td{cls}>{inline(c)}</td>")
        trs.append("<tr>" + "".join(tds) + "</tr>")
    return (f'<div class="tbl-wrap"><table><thead><tr>{th}</tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></div>')


def render_body(md: str) -> str:
    lines = md.splitlines()
    out, i, n = [], 0, len(lines)
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith("#### "):
            out.append(f"<h4>{inline(s[5:])}</h4>")
            i += 1
            continue
        if s.startswith("### "):
            out.append(f"<h3>{inline(s[4:])}</h3>")
            i += 1
            continue
        if s.startswith("## "):
            out.append(f"<h2>{inline(s[3:])}</h2>")
            i += 1
            continue
        if s.startswith("# "):
            out.append(f'<h1 class="rpt-title">{inline(s[2:])}</h1>')
            i += 1
            continue
        if s == "---":
            out.append('<hr class="foot-rule">')
            i += 1
            continue
        if s.startswith("**The week in one line:**"):
            rest = s[len("**The week in one line:**"):].strip()
            out.append(f'<div class="verdict"><span class="verdict-k">The week in one line</span>'
                       f'<p>{inline(rest)}</p></div>')
            i += 1
            continue
        if s.startswith(">"):
            out.append(f'<blockquote>{inline(s.lstrip("> "))}</blockquote>')
            i += 1
            continue
        if s.startswith("|"):
            blk = []
            while i < n and lines[i].strip().startswith("|"):
                blk.append(lines[i])
                i += 1
            out.append(render_table(blk))
            continue
        if re.match(r"^\d+\.\s", s):
            items = []
            while i < n and re.match(r"^\d+\.\s", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s", "", lines[i].strip())
                items.append(f"<li>{inline(item_text)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue
        if s.startswith("- "):
            items = []
            while i < n and lines[i].strip().startswith("- "):
                items.append(f"<li>{inline(lines[i].strip()[2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue
        cls = ' class="note"' if s.startswith("*") and s.endswith("*") and not s.startswith("**") else ""
        out.append(f"<p{cls}>{inline(s)}</p>")
        i += 1
    return "\n".join(out)


# ── the weekly reports (Sources tab) ──────────────────────────────────────────────────────
reports = []
for slug, _disp in STREAMS:
    for pkey, _pdisp in PERIODS:
        d = ROOT / "reports" / slug / pkey
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            text = p.read_text(encoding="utf-8")
            m = META_RE.search(text)
            meta = m.groupdict() if m else {}
            label = meta.get("label", p.stem)
            lines = text.splitlines()
            start = next((i for i, ln in enumerate(lines) if ln.strip().startswith("# ")), 0)
            reports.append({
                "id": f"{slug}-{pkey}-{label}".replace(".", "-"),
                "stream": slug, "label": label, "wf": meta.get("wf", ""),
                "html": render_body("\n".join(lines[start:])),
            })

_spec = importlib.util.spec_from_file_location("voc_app", ROOT / "visibility" / "scripts" / "voc_app.py")
voc_app = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(voc_app)

data = ROOT / "visibility" / "data"
agg = json.loads((data / "aggregates.json").read_text(encoding="utf-8"))
state = yaml.safe_load((data / "request_state.yaml").read_text(encoding="utf-8"))
sources = yaml.safe_load((data / "sources.yaml").read_text(encoding="utf-8"))

ranking = yaml.safe_load((ROOT / "visibility" / "taxonomy" / "ranking.yaml").read_text(encoding="utf-8"))

value = yaml.safe_load((ROOT / "visibility" / "taxonomy" / "value.yaml").read_text(encoding="utf-8"))
definitions = yaml.safe_load((ROOT / "visibility" / "taxonomy" / "definitions.yaml").read_text(encoding="utf-8"))

# Klim test fonts are licensed for use inside Ninety only, so they are never in git (see .gitignore).
# With the files present locally the build uses them; without them (the public deploy) it falls back.
# Build with PUBLIC_BUILD=1 before committing so index.html never references the font files.
KLIM_FONTS = (ROOT / "assets" / "fonts" / "klim-test" / "test-soehne-vf-roman.woff2").exists() and not os.environ.get("PUBLIC_BUILD")

OUT.write_text(voc_app.render_app(agg, state, sources, reports, gate_password=GATE_PASSWORD, ranking=ranking,
                                  definitions=definitions, value=value, klim_fonts=KLIM_FONTS), encoding="utf-8")
print(f"wrote {OUT} ({OUT.stat().st_size} bytes, {len(reports)} reports, "
      f"{len(agg['ranked'])} ranked requests)")
