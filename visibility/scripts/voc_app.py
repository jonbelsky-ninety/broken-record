"""The Customer Signal demo app, built to the Riff design (Overview and Request detail).

One static page, no server, no build tooling. `render_app` takes the computed aggregates
(aggregate.py), the loop state (data/request_state.yaml), the source registry
(data/sources.yaml) and the rendered weekly reports, and returns the whole HTML document.
Views are plain sections switched by the URL hash: #overview, #requests, #shipped, #sources
and #req-<request id>.

What is computed and what is illustrative:
  - computed from notes: rank, score, companies, weekly series, intensity, 3-week move,
    per-stage ranks, area totals, climbing.
  - illustrative inputs: status and loop dates (request_state.yaml), the source registry.
  - placeholders kept from the design because there is no data yet: seats affected, owner pod.
  - demo approximation: customer stage, derived from the report Segment column (see
    extract_md.derive_stage); the real rules are Lis's HubSpot segmentation.
"""
from __future__ import annotations

import html as H
from datetime import date

STAGES = ("all", "trial", "new", "existing", "coach")
STAGE_LABEL = {"all": "All", "trial": "Trials", "new": "New", "existing": "Existing", "coach": "Coaches"}
STREAM_CODE = {"commercial-engine": "CE", "mobile": "MO", "pre-sales": "PS"}
STREAM_NAME = {"commercial-engine": "Commercial Engine", "mobile": "Mobile", "pre-sales": "Pre-sales"}
SOURCE_LABEL = {"gong": "Gong", "intercom": "Intercom", "in-app": "In-app", "manual": "Manual note"}
KIND_LABEL = {"defect": "Defect", "gap": "Gap", "confusion": "Confusion", "pricing": "Pricing",
              "integration": "Integration", "adoption": "Adoption"}
TYPE_STYLE = {"confusion": ("#FFF1E6", "#9A4A12"), "pricing": ("#EAF3F6", "#1F6177"),
              "defect": ("#FCE8E8", "#A12B2B"), "adoption": ("#F3F3F4", "#3A3B3D"),
              "gap": ("#F3F3F4", "#3A3B3D"), "integration": ("#EEF0F8", "#3B4A8C")}
STATUS = {"released": ("Released", "#E3F2E8", "#1F5E39"), "being_built": ("Being built", "#E4F1F6", "#1F6177"),
          "wip": ("WIP", "#FBF0DC", "#7A5210"), "not_started": ("Not started", "#F3F3F4", "#58595B")}
ACTED_ON = ("released", "being_built", "wip")
SEVERITY = {"churn-threatening": 3, "strong": 2, "mild": 1}


def esc(s) -> str:
    return H.escape("" if s is None else str(s))


def chip(text: str, bg: str, fg: str, extra: str = "") -> str:
    return f'<span class="chip" style="background:{bg};color:{fg}{extra}">{esc(text)}</span>'


def type_chip(kind: str, prefix: str = "") -> str:
    bg, fg = TYPE_STYLE.get(kind, ("#F3F3F4", "#3A3B3D"))
    return chip(prefix + KIND_LABEL.get(kind, kind), bg, fg)


def status_chip(status: str, prefix: str = "") -> str:
    label, bg, fg = STATUS.get(status, STATUS["not_started"])
    return chip(prefix + label, bg, fg)


def short_date(iso: str) -> str:
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return date(y, m, d).strftime("%b ") + str(d)


def week_short(label: str) -> str:
    return label.split("-W")[-1].lstrip("0") or label


def intensity_counts(evidence: list, stage: str = "all") -> dict:
    c = {"mild": 0, "strong": 0, "churn": 0}
    for e in evidence:
        if stage != "all" and e.get("stage") != stage:
            continue
        i = e.get("intensity")
        if i == "churn-threatening":
            c["churn"] += 1
        elif i == "strong":
            c["strong"] += 1
        else:
            c["mild"] += 1
    return c


def intensity_cell(c: dict) -> str:
    strong, mild = c["strong"] + c["churn"], c["mild"]
    tot = strong + mild
    parts = []
    if c["churn"]:
        parts.append(f'<b class="churn">{c["churn"]} churn</b>')
    if c["strong"]:
        parts.append(f'{c["strong"]} strong')
    if mild:
        parts.append(f"{mild} mild")
    label = " · ".join(parts) or "no notes"
    sw = (strong / tot * 100) if tot else 0
    return (f'<span class="ibar"><span style="width:{sw:.0f}%;background:#262626"></span>'
            f'<span style="width:{100 - sw:.0f}%;background:#BFC4CE"></span></span>'
            f'<span class="isub">{label}</span>')


def move_cell(r: dict, avail: bool) -> str:
    if not avail or r.get("rank") is None:
        return '<span class="mv flat">—</span>'
    t = r["trend"].get("3w")
    if t is None:
        return '<span class="mv new">New</span>'
    if r["rank"] < t:
        return f'<span class="mv up">▲ from {t}</span>'
    if r["rank"] > t:
        return f'<span class="mv down">▼ from {t}</span>'
    return '<span class="mv flat">Held</span>'


def summary_text(summary: dict) -> str:
    """One readable line per note: prefer a stream's sentence over the pre-sales
    WANTS/BLOCKER/ENTHUSIASM template, and drop the empty (—) parts of that template."""
    sentence = next((v for k, v in summary.items() if k != "pre-sales" and v), None)
    if sentence:
        return sentence
    ps = summary.get("pre-sales", "")
    parts = []
    for chunk in ps.split(" | "):
        key, _, val = chunk.partition(": ")
        val = val.strip()
        if val and val != "—":
            parts.append({"WANTS": "Wants", "BLOCKER": "Blocker", "ENTHUSIASM": "Likes"}.get(key, key) + ": " + val)
    return " · ".join(parts)


def build_context(agg: dict, state_doc: dict, sources_doc: dict) -> dict:
    state = (state_doc or {}).get("requests", {}) or {}

    def st(rid):
        s = dict(state.get(rid) or {})
        s.setdefault("status", "not_started")
        return s

    ranked, emerging = agg["ranked"], agg["emerging"]
    everyone = ranked + emerging
    top10 = ranked[:10]
    acted = [r for r in top10 if st(r["id"])["status"] in ACTED_ON]
    released = [r for r in everyone if st(r["id"])["status"] == "released"]
    told = [r for r in released if st(r["id"]).get("told_at")]
    sources = (sources_doc or {}).get("sources", [])
    live = [s for s in sources if s.get("status") == "live"]
    return {"agg": agg, "st": st, "ranked": ranked, "emerging": emerging, "everyone": everyone,
            "top10": top10, "acted": acted, "released": released, "told": told,
            "sources": sources, "live": live,
            "avail3": agg.get("trend_availability", {}).get("3w", False)}


def req_row(ctx: dict, r: dict, stage: str = "all") -> str:
    st = ctx["st"](r["id"])
    if stage == "all":
        rank, cos = r.get("rank"), r["companies"]
        move = move_cell(r, ctx["avail3"])
    else:
        cut = r["by_stage"][stage]
        rank, cos = cut["rank"], cut["companies"]
        move = '<span class="mv flat">—</span>'
    return (
        f'<a class="row" href="#req-{esc(r["id"])}" data-type="{esc(r["kind"])}" data-area="{esc(r["area_name"])}" '
        f'data-name="{esc(r["name"].lower())}">'
        f'<span class="rk">{rank if rank is not None else "—"}</span>'
        f'<span class="nm"><b>{esc(r["name"])}</b><i>{esc(r["area_name"])}</i></span>'
        f'<span>{type_chip(r["kind"])}</span>'
        f'<span class="cos">{cos}</span>'
        f'<span>{move}</span>'
        f'<span class="int">{intensity_cell(intensity_counts(r["evidence"], stage))}</span>'
        f'<span class="stc" data-rid="{esc(r["id"])}">{status_chip(st["status"])}</span>'
        f'</a>')


ROW_HEAD = ('<div class="row head"><span>#</span><span>Request</span><span>Type</span><span>Companies</span>'
            '<span>3-week move</span><span>Intensity</span><span>Status</span></div>')


def stage_tables(ctx: dict) -> str:
    agg, out = ctx["agg"], []
    everyone = ctx["everyone"]
    for stage in STAGES:
        if stage == "all":
            rows = ctx["top10"]
        else:
            rows = sorted((r for r in everyone if r["by_stage"][stage]["rank"] is not None),
                          key=lambda r: r["by_stage"][stage]["rank"])[:10]
        n_notes = agg["coverage"]["stage_notes"].get(stage) if stage != "all" else agg["coverage"]["notes"]
        body = "".join(req_row(ctx, r, stage) for r in rows)
        if stage != "all":
            if not rows:
                body = f'<div class="empty">Not enough notes in this stage yet ({n_notes} so far).</div>'
            elif len(rows) < 10:
                body += (f'<div class="empty">Only {len(rows)} requests have two or more companies in this stage '
                         f'({n_notes} notes so far).</div>')
        out.append(f'<div class="stage-body" data-stage="{stage}"{"" if stage == "all" else " hidden"}>{body}</div>')
    return "".join(out)


def kpis(ctx: dict) -> str:
    agg, st = ctx["agg"], ctx["st"]
    top10, acted = ctx["top10"], ctx["acted"]
    counts = {k: sum(1 for r in top10 if st(r["id"])["status"] == k) for k in ACTED_ON}
    seg = "".join(f'<div style="width:{counts[k] * 10}%;background:{c}"></div>'
                  for k, c in (("released", "#2E7D4F"), ("being_built", "#2F8BAA"), ("wip", "#C98A1B")))
    cap = f'{counts["released"]} released · {counts["being_built"]} being built · {counts["wip"]} WIP'
    live = ctx["live"]
    return f"""
<section class="kpis" aria-label="Loop health">
  <div class="card kpi"><div class="eyebrow">Requests tracked</div><div class="big">{len(ctx["ranked"])}</div>
    <div class="sub">across {len(agg["areas"])} product areas</div></div>
  <div class="card kpi"><div class="eyebrow">Top 10 acted on</div><div class="big accent" id="k-acted">{len(acted)} of 10</div>
    <div class="segbar" id="k-seg">{seg}</div><div class="sub" id="k-cap">{cap}</div></div>
  <div class="card kpi"><div class="eyebrow">Loop closed</div>
    <div class="big" id="k-closed">{len(ctx["told"])} of {len(ctx["released"])}</div>
    <div class="sub">released fixes told to customers</div></div>
  <div class="card kpi"><div class="eyebrow">Sources listening</div>
    <div class="big">{len(live)} <span class="of">of {len(ctx["sources"])}</span></div>
    <div class="sub">{esc(", ".join(s["name"].replace(" calls", "").replace(" conversations", "").replace(" notes", "") for s in live))}</div></div>
</section>"""


def side_panels(ctx: dict) -> str:
    agg, st = ctx["agg"], ctx["st"]
    top10 = ctx["top10"]
    heard = len(top10)
    prioritized = len(ctx["acted"])
    shipped = sum(1 for r in top10 if st(r["id"])["status"] == "released")
    told = sum(1 for r in top10 if st(r["id"]).get("told_at"))
    loop = "".join(
        f'<div class="lrow" data-loop="{lab.lower()}"><span>{lab}</span><span class="trk"><span style="width:{n * 10}%;'
        f'background:{"#C98A1B" if lab == "Told" else "#2F8BAA"}"></span></span><b>{n}</b></div>'
        for lab, n in (("Heard", heard), ("Prioritized", prioritized), ("Shipped", shipped), ("Told", told)))
    areas = agg["areas"][:6]
    amax = areas[0]["score_total"] if areas else 1
    area_rows = "".join(
        f'<div class="arow"><div><span>{esc(a["name"])}</span><b>{a["score_total"]}</b></div>'
        f'<span class="trk thin"><span style="width:{a["score_total"] / amax * 100:.0f}%;background:#2F8BAA"></span></span></div>'
        for a in areas)
    rising = "".join(
        f'<a class="crow" href="#req-{esc(c["id"])}"><span>{esc(c["name"])}</span>'
        f'<b>#{c["from_rank"]} → #{c["to_rank"]}</b></a>' for c in agg["climbing"]) \
        or '<div class="empty">Nothing has climbed yet.</div>'
    return f"""
<aside class="side">
  <section class="card pad"><h2>The loop this quarter</h2><p class="sub">Top 10 requests, from heard to told</p>{loop}
    <p class="fine">Told counts what PMM's What's New newsletter has covered.</p></section>
  <section class="card pad"><h2>Where friction clusters</h2><p class="sub">Total score of every request in each area</p>{area_rows}</section>
  <section class="card pad"><h2>Climbing fastest</h2><div class="clist">{rising}</div></section>
</aside>"""


def overview_view(ctx: dict) -> str:
    agg = ctx["agg"]
    cov = agg["coverage"]
    demo_title = ' title="Demo rule from report segments, not the real HubSpot rules"'
    stage_btns = "".join(
        f'<button type="button" class="seg{" on" if s == "all" else ""}" data-stage="{s}"'
        f'{"" if s == "all" else demo_title}>{STAGE_LABEL[s]}</button>'
        for s in STAGES)
    return f"""
<div class="hero">
  <div><div class="eyebrow">What customers are telling us</div>
    <h1>Every request, ranked by who's feeling it</h1></div>
  <div class="segs" role="group" aria-label="Customer stage">{stage_btns}</div>
</div>
<div class="cutby"><span>Cut by</span>
  <a class="pillbtn" href="#requests">Tool: All</a><a class="pillbtn" href="#requests">Type: All</a>
  <a class="pillbtn" href="#sources">Source: {len(ctx["live"])} live</a>
  <span>Ranked by companies, weighted by intensity</span></div>
{kpis(ctx)}
<div class="cols">
  <section class="card main-card" aria-label="Ranked requests">
    <div class="cardhead"><h2>Top requests</h2><a href="#requests">See all {len(ctx["ranked"])}</a></div>
    <div class="scroll"><div class="tbl">{ROW_HEAD}{stage_tables(ctx)}</div></div>
  </section>
  {side_panels(ctx)}
</div>"""


def requests_view(ctx: dict) -> str:
    kinds = sorted({r["kind"] for r in ctx["everyone"]})
    areas = sorted({r["area_name"] for r in ctx["everyone"]})
    rows = "".join(req_row(ctx, r) for r in ctx["ranked"])
    em = "".join(req_row(ctx, r) for r in ctx["emerging"])
    kopts = "".join(f'<option value="{esc(k)}">{esc(KIND_LABEL.get(k, k))}</option>' for k in kinds)
    aopts = "".join(f'<option value="{esc(a)}">{esc(a)}</option>' for a in areas)
    em_block = (f'<h3 class="subhead">Emerging: fewer than 3 companies, not yet ranked</h3>'
                f'<div class="scroll"><div class="tbl filterable">{ROW_HEAD}{em}</div></div>') if em else ""
    return f"""
<div class="hero"><div><div class="eyebrow">All requests</div><h1>{len(ctx["ranked"])} ranked requests</h1></div></div>
<div class="filters">
  <input id="f-q" type="search" placeholder="Search requests" aria-label="Search requests">
  <select id="f-type" aria-label="Type"><option value="">Type: All</option>{kopts}</select>
  <select id="f-area" aria-label="Tool"><option value="">Tool: All</option>{aopts}</select>
  <span id="f-count" class="sub"></span>
</div>
<section class="card"><div class="scroll"><div class="tbl filterable">{ROW_HEAD}{rows}</div></div></section>
{em_block}"""


def stage_mix(r: dict) -> str:
    """The Stage chip text, from the companies in each customer stage."""
    cuts = {s: r["by_stage"][s]["companies"] for s in ("trial", "new", "existing", "coach")}
    tot = sum(cuts.values())
    if not tot:
        return "Stage: no stage data"
    top = max(cuts, key=cuts.get)
    return f"Stage: mostly {STAGE_LABEL[top]}" if cuts[top] / tot >= 0.5 else "Stage: mixed"


def detail_view(ctx: dict, r: dict) -> str:
    agg, st = ctx["agg"], ctx["st"](r["id"])
    status = st["status"]
    rank = r.get("rank")
    eyebrow = (f"Rank #{rank}" if rank else "Emerging") + f" · {esc(r['area_name'])}"
    stage_chip_text = stage_mix(r)
    # loop stepper
    steps = [("Heard", f"Since week {week_short(next((s['week'] for s in r['series'] if s['companies']), agg['coverage']['weeks'][0]))}", "done")]
    if status == "not_started":
        steps += [("Prioritized", "Not yet", "active"), ("Shipped", "After it is built", "todo"), ("Told", "After release", "todo")]
    elif status in ("wip", "being_built"):
        steps += [("Prioritized", "In the plan", "done"), ("Shipped", "In progress", "active"), ("Told", "After release", "todo")]
    else:
        shipped = f"Shipped {short_date(st['shipped_at'])}" if st.get("shipped_at") else "Shipped"
        told_done = bool(st.get("told_at"))
        steps += [("Prioritized", "In the plan", "done"), ("Shipped", shipped, "done"),
                  ("Told", f"Told {short_date(st['told_at'])}" if told_done else "Not told yet", "done" if told_done else "active")]
    step_html = ""
    for i, (label, note, s) in enumerate(steps, 1):
        mark = "✓" if s == "done" else str(i)
        step_html += (f'<div class="step"><span class="dot {s}">{mark}</span><div><b>{label}</b>'
                      f'<span>{esc(note)}</span></div></div>')
    # weekly chart
    series = r["series"]
    peak = max((s["companies"] for s in series), default=0) or 1
    def bar(n: int) -> str:
        if not n:
            return '<div class="gap"></div>'
        return f'<div class="bar" style="height:{max(round(n / peak * 100), 3)}%"></div>'
    bars = "".join(
        f'<div class="wk" title="{esc(s["week"])}: {s["companies"]} {"company" if s["companies"] == 1 else "companies"}">'
        f'<div class="track">{bar(s["companies"])}</div><span>{week_short(s["week"])}</span></div>'
        for s in series)
    t = r["trend"].get("3w") if ctx["avail3"] else None
    if rank and t and t != rank:
        move = f"Rank moved #{t} → #{rank} over 3 reports"
    elif rank and t:
        move = f"Rank held at #{rank} over 3 reports"
    else:
        move = "New to the ranked list" if rank else "Under 3 companies, not ranked yet"
    # evidence
    ev = sorted(r["evidence"], key=lambda e: (SEVERITY.get(e.get("intensity"), 1), e["week"]), reverse=True)
    c = intensity_counts(r["evidence"])
    ev_sum = f'{len(ev)} notes · ' + (" · ".join(x for x in (
        f'{c["churn"]} churn' if c["churn"] else "", f'{c["strong"]} strong' if c["strong"] else "",
        f'{c["mild"]} mild' if c["mild"] else "") if x) or "no intensity data")
    def ev_item(e):
        text = summary_text(e.get("summary", {}))
        streams = "".join(f'<span class="chip tiny">{STREAM_CODE.get(s, s)}</span>' for s in e.get("streams", []))
        src = SOURCE_LABEL.get(e.get("source"), e.get("source") or "Unknown source")
        stage = STAGE_LABEL.get(e.get("stage"), "No stage") if e.get("stage") else "No stage"
        return (f'<div class="quote"><p>{esc(text)}</p><div class="qmeta">{streams}<span>{esc(src)}</span>'
                f'<span>·</span><span>{esc(stage)}</span><span>·</span><span>{esc(e["week"])}</span></div></div>')
    shown, rest = ev[:6], ev[6:]
    ev_html = "".join(ev_item(e) for e in shown)
    if rest:
        ev_html += (f'<div class="more" hidden>{"".join(ev_item(e) for e in rest)}</div>'
                    f'<button type="button" class="linkbtn" data-more>Show all {len(ev)} notes</button>')
    # sidebar
    streams = r["streams_present"]
    heard_in = "".join(f'<div class="kv"><span>{esc(STREAM_NAME.get(s, s))}</span><b>{STREAM_CODE.get(s, s)}</b></div>'
                       for s in streams)
    heard_note = ("Heard in all three live streams, so it isn't one team's echo." if len(streams) == 3
                  else f"Heard in {len(streams)} of 3 live streams.")
    cuts = {s: r["by_stage"][s]["companies"] for s in ("trial", "new", "existing", "coach")}
    cmax = max(cuts.values()) or 1
    stage_rows = "".join(
        f'<div class="srow"><span>{STAGE_LABEL[s]}</span><span class="trk thin"><span style="width:{n / cmax * 100:.0f}%;'
        f'background:#2F8BAA"></span></span><b>{n}</b></div>' for s, n in cuts.items())
    owner = esc(st.get("owner")) if st.get("owner") else '<span class="ph">[Pod / owner]</span>'
    route = esc(st.get("route") or "Product project")
    return f"""
<a class="back" href="#requests">← All requests</a>
<div class="hero top">
  <div class="grow"><div class="eyebrow">{eyebrow}</div><h1>{esc(r["name"])}</h1>
    <div class="chips">{type_chip(r["kind"], "Type: ")}{chip("Tool: " + r["area_name"], "#F3F3F4", "#3A3B3D")}
      {chip(stage_chip_text, "#F3F3F4", "#3A3B3D")}<span class="stc" data-rid="{esc(r["id"])}" data-prefix="Status: ">{status_chip(status, "Status: ")}</span></div></div>
  <div class="btns">
<div class="menuwrap" data-status-wrap data-rid="{esc(r["id"])}">
      <button type="button" class="btn statebtn" data-menu aria-haspopup="menu" aria-expanded="false" aria-label="Status">
        <span class="sbl" data-status-label>Not started</span><svg width="12" height="8" viewBox="0 0 12 8" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M1 1.5l5 5 5-5"/></svg></button>
      <div class="menu" role="menu" hidden>
        <button type="button" role="menuitemradio" data-status-opt="not_started"><i class="sd" style="background:#BFC4CE"></i>Not started<em></em></button>
        <button type="button" role="menuitemradio" data-status-opt="wip"><i class="sd" style="background:#C98A1B"></i>WIP<em></em></button>
        <button type="button" role="menuitemradio" data-status-opt="being_built"><i class="sd" style="background:#2F8BAA"></i>Being built<em></em></button>
        <button type="button" role="menuitemradio" data-status-opt="released"><i class="sd" style="background:#2E7D4F"></i>Released<em></em></button></div></div>
    <div class="menuwrap">
      <button type="button" class="btn ghost dots" data-menu aria-haspopup="menu" aria-expanded="false" aria-label="More actions">⋯</button>
      <div class="menu" role="menu" hidden>
        <button type="button" role="menuitem" data-demo>Merge request</button>
        <button type="button" role="menuitem" data-told-toggle data-rid="{esc(r["id"])}">Mark customers told</button></div></div>
  </div>
</div>
<section class="card pad steps" aria-label="Loop status" data-steps="{esc(r["id"])}" data-heard="{esc(steps[0][1])}">{step_html}</section>
<p class="fine stepnote">Set by hand for now: pick the status above. Heard is automatic. Later, Being built and Released can follow the ticket status and Told can follow the newsletter. Saved in this browser only.</p>
<div class="cols">
  <div class="stack">
    <section class="signals" aria-label="Signal">
      <div class="card sig"><div class="eyebrow">Companies</div><div class="big">{r["companies"]}</div></div>
      <div class="card sig"><div class="eyebrow">Weeks heard</div><div class="big">{r["weeks_present"]} <span class="of">of {r["weeks_in_range"]}</span></div></div>
      <div class="card sig"><div class="eyebrow">Score</div><div class="big">{r["friction_score"]:.2f}</div></div>
      <div class="card sig"><div class="eyebrow">Seats affected</div><div class="big ph" title="No per-company seat count in the data yet">[SEATS]</div></div>
    </section>
    <section class="card pad" aria-label="Weekly trend">
      <div class="cardhead tight"><h2>Companies raising it, week by week</h2><span class="sub">{move}</span></div>
      <div class="chart" role="img" aria-label="Companies per reported week">{bars}</div>
      <p class="fine">Bars are distinct companies per reported week. Weeks with no bar had no notes on this request.</p>
    </section>
    <section class="card pad" aria-label="Evidence">
      <div class="cardhead tight"><h2>What customers said</h2><span class="sub">{ev_sum}</span></div>
      <p class="fine">One-line summaries of each note, most severe first.</p>
      {ev_html}
    </section>
  </div>
  <aside class="side">
    <section class="card pad"><h2>Heard in</h2>{heard_in}<p class="fine">{heard_note}</p></section>
    <section class="card pad"><h2>By customer stage</h2><p class="sub">Companies per stage (demo rule from report segments)</p>{stage_rows}
      <p class="fine">Tells us if this blocks conversion or drives churn.</p></section>
    <section class="card pad"><h2>Owner and comms</h2>
      <div class="dl"><span>Building</span><span>{owner}</span><span>Route</span><span>{route}</span>
        <span>Tell</span><span>What's New + direct email to {r["companies"]} accounts</span></div></section>
  </aside>
</div>"""


def shipped_view(ctx: dict) -> str:
    return """
<div class="hero"><div><div class="eyebrow">Fixes that came from customer feedback</div><h1>Shipped</h1></div></div>
<section class="card"><div class="scroll"><div class="tbl" id="ship-body"></div></div></section>
<p class="fine">Requests marked Released, with whether the customers who raised them have been told.
Change a request's status on its own page. The Shipped screen is not designed yet; this is a placeholder.</p>"""


def sources_view(ctx: dict, reports: list[dict]) -> str:
    cards = ""
    for s in ctx["sources"]:
        live = s.get("status") == "live"
        via = s.get("via")
        detail = s.get("detail") or ("Direct connection" if via == "direct" else f"via {via}" if via else "")
        cards += (f'<div class="card pad src"><div class="srchead"><b>{esc(s["name"])}</b>'
                  f'{chip("Live", "#E3F2E8", "#1F5E39") if live else chip("Pending", "#F3F3F4", "#58595B")}</div>'
                  f'<span class="sub">{esc(detail) if detail else "&nbsp;"}</span></div>')
    opts, arts = "", ""
    by_stream: dict[str, list] = {}
    for rp in reports:
        by_stream.setdefault(rp["stream"], []).append(rp)
    for stream, items in by_stream.items():
        items.sort(key=lambda x: x["label"], reverse=True)
        opts += f'<optgroup label="{esc(STREAM_NAME.get(stream, stream))}">' + "".join(
            f'<option value="{esc(i["id"])}">{esc(i["label"].replace("2026-", ""))} · {esc(i["wf"][:10])}</option>'
            for i in items) + "</optgroup>"
    first = True
    for stream, items in by_stream.items():
        for i in items:
            arts += f'<article class="rpt" id="rp-{esc(i["id"])}" hidden>{i["html"]}</article>'
    return f"""
<div class="hero"><div><div class="eyebrow">Where we listen</div><h1>{len(ctx["live"])} of {len(ctx["sources"])} sources listening</h1></div>
  <button type="button" class="btn solid" id="add-src-open">Add a source</button></div>
<div class="srcgrid" id="srcgrid">{cards}</div>
<dialog id="add-src" aria-labelledby="add-src-title">
  <form method="dialog" id="add-src-form">
    <h2 id="add-src-title">Add a source</h2>
    <p class="sub">Tell us where the feedback lives. The owner sets up the connection and the source shows here as Requested until it is live.</p>
    <label>Source name<input name="name" required maxlength="60" placeholder="e.g. G2 reviews"></label>
    <label>What kind is it
      <select name="kind"><option>Survey or form</option><option>Calls or meetings</option><option>Support or chat</option>
        <option>Product usage data</option><option>Reviews or community</option><option>Other</option></select></label>
    <label>Where does it live <span class="opt">(tool, link or folder)</span><input name="where" maxlength="120" placeholder="e.g. a Gainsight export, or a shared drive link"></label>
    <label>What would we learn from it <span class="opt">(optional)</span><textarea name="why" rows="2" maxlength="240"></textarea></label>
    <label>Owner <span class="opt">(connects it to the pipeline)</span><input name="owner" value="Jon Utter" maxlength="40" required></label>
    <div class="dlg-btns"><button type="button" class="btn ghost" id="add-src-cancel">Cancel</button>
      <button type="submit" class="btn solid">Request source</button></div>
  </form>
</dialog>
<h2 class="subhead">Weekly reports</h2>
<p class="fine">The feedback from the live sources, summarised each week by stream. Pick a stream and week.</p>
<div class="filters"><select id="rp-pick" aria-label="Report">{opts}</select></div>
<section class="card pad">{arts or '<div class="empty">No reports in this build.</div>'}</section>"""


def gate_parts(password: str) -> tuple[str, str, str]:
    markup = """
<div id="pw-gate"><form id="pw-form">
  <div class="mark">90</div><h1>Customer Signal</h1>
  <p>Concept demo. Enter the password to continue.</p>
  <input id="pw-input" type="password" autocomplete="off" placeholder="Password" autofocus>
  <button type="submit">Enter</button><p id="pw-error">Wrong password.</p>
</form></div>"""
    css = """
#pw-gate{position:fixed;inset:0;z-index:100;background:#F7F8FB;display:flex;align-items:center;justify-content:center;padding:20px}
#pw-form{background:#fff;border:1px solid #DDDFE7;border-radius:12px;box-shadow:0 10px 20px rgba(0,0,0,.08);padding:34px 30px;max-width:340px;width:100%;text-align:center}
#pw-form .mark{font-weight:800;font-size:30px;margin-bottom:6px}
#pw-form h1{font-size:20px;margin:0 0 6px}
#pw-form p{font-size:13px;color:#58595B;margin:0 0 16px}
#pw-input{width:100%;padding:11px 12px;border:1px solid #BFC4CE;border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;margin-bottom:12px}
#pw-input:focus{outline:2px solid #2F8BAA;outline-offset:1px}
#pw-form button{width:100%;padding:11px;border:0;border-radius:8px;background:#2F8BAA;color:#fff;font:600 14px Poppins,system-ui,sans-serif;cursor:pointer}
#pw-error{display:none;color:#A12B2B;margin:12px 0 0!important;font-size:13px}
#pw-error.show{display:block}
body.pw-locked #app{display:none}
body:not(.pw-locked) #pw-gate{display:none}
"""
    script = """
(function(){
  var KEY='voc-dashboard-unlocked', ok=false;
  try{ ok = localStorage.getItem(KEY)==='1'; }catch(e){}
  document.body.classList.toggle('pw-locked', !ok);
  document.getElementById('pw-form').addEventListener('submit', function(ev){
    ev.preventDefault();
    if (document.getElementById('pw-input').value === %r) {
      try{ localStorage.setItem(KEY,'1'); }catch(e){}
      document.body.classList.remove('pw-locked');
    } else { document.getElementById('pw-error').classList.add('show'); }
  });
})();
""" % password
    return markup, css, script


CSS = """
:root{--ink:#262626;--muted:#58595B;--line:#DDDFE7;--slate:#BFC4CE;--mist:#F3F3F4;--ice:#F7F8FB;--blue:#2F8BAA;--blue-ink:#226a83;--green:#2E7D4F;--red:#A12B2B;--amber:#C98A1B}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{background:var(--ice)}
body{margin:0;background:var(--ice);color:var(--ink);font:400 14px/1.5 Poppins,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--blue)}a:hover{color:var(--blue-ink)}
a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
h1,h2,h3{margin:0;text-wrap:balance}
h1{font-size:34px;line-height:1.2;font-weight:700;margin-top:8px}
h2{font-size:18px;font-weight:600}
.eyebrow{font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.sub{font-size:13px;color:var(--muted)}
.fine{font-size:12px;color:var(--muted);margin:10px 0 0}
.page{max-width:1360px;margin:0 auto;padding:0 32px}
header.top-bar{background:var(--ink);color:#fff}
header.top-bar .page{display:flex;flex-wrap:wrap;align-items:center;gap:24px;min-height:64px}
.brand{display:flex;align-items:center;gap:10px;font-weight:600;font-size:18px}
.brand img{height:24px;width:auto;display:block;filter:brightness(0) invert(1)}
nav.tabs{display:flex;gap:4px;flex-wrap:wrap;flex-grow:1}
nav.tabs a{color:var(--slate);padding:8px 14px;border-radius:8px;text-decoration:none;font-size:14px;font-weight:400}
nav.tabs a.on{color:#fff;background:rgba(255,255,255,.12);font-weight:500}
nav.tabs a:hover{color:#fff}
.upd{display:inline-flex;align-items:center;gap:8px;font-size:14px;font-weight:500;color:#fff;background:rgba(255,255,255,.12);border-radius:16px;padding:6px 14px}
.upd i{width:8px;height:8px;border-radius:4px;background:#5BC184}
main.page{padding-top:40px;padding-bottom:64px;display:flex;flex-direction:column;gap:28px}
[data-view][hidden]{display:none}
[data-view]{display:flex;flex-direction:column;gap:28px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px}
.pad{padding:20px}
.hero{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:20px}
.hero.top{align-items:flex-start}.grow{min-width:0}
.segs{display:flex;flex-wrap:wrap;gap:6px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:4px}
.seg{border:0;border-radius:7px;padding:8px 14px;font:500 13px Poppins,system-ui,sans-serif;cursor:pointer;min-height:36px;background:transparent;color:var(--ink)}
.seg.on{background:var(--ink);color:#fff}
.seg:not(.on):hover{background:var(--mist)}
.cutby{display:flex;flex-wrap:wrap;gap:10px;align-items:center;font-size:13px;color:var(--muted)}
.pillbtn{display:inline-flex;align-items:center;height:34px;padding:0 14px;border-radius:17px;background:#fff;border:1px solid var(--slate);color:var(--ink);text-decoration:none;font-size:12px;font-weight:500}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
.kpi{padding:20px}
.big{font-size:36px;font-weight:700;margin-top:6px;line-height:1.15}
.big.accent{color:var(--blue)}.of{font-size:18px;color:var(--muted);font-weight:500}
.ph{color:var(--muted);font-weight:500}
.segbar{height:8px;border-radius:4px;background:var(--mist);margin:8px 0 6px;display:flex;overflow:hidden}
.cols{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}
.main-card{flex:999 1 760px;min-width:0;overflow:hidden}
.stack{flex:999 1 680px;min-width:0;display:flex;flex-direction:column;gap:24px}
.side{flex:1 1 320px;min-width:0;display:flex;flex-direction:column;gap:24px}
.cardhead{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:18px 20px;flex-wrap:wrap}
.cardhead.tight{padding:0;margin-bottom:8px;align-items:baseline}
.cardhead a{font-size:14px;font-weight:500}
.scroll{overflow-x:auto}
.tbl{min-width:900px}
.row{display:grid;grid-template-columns:40px minmax(220px,2.4fr) 110px 90px 110px 130px 120px;gap:16px;align-items:center;padding:14px 20px;border-top:1px solid var(--mist);text-decoration:none;color:var(--ink)}
a.row:hover{background:var(--ice)}
.row.head{border-top:1px solid var(--line);background:var(--ice);font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding-top:10px;padding-bottom:10px}
.row.ship{grid-template-columns:minmax(220px,2.4fr) 110px 100px 110px 140px}
.rk{font-weight:600;color:var(--muted)}
.nm{min-width:0}.nm b{display:block;font-weight:500;font-size:15px}.nm i{display:block;font-style:normal;font-size:12px;color:var(--muted)}
.cos{font-weight:600;font-size:15px}
.mv{font-size:13px;font-weight:500}.mv.up{color:var(--green)}.mv.down{color:var(--red)}.mv.flat{color:var(--muted)}.mv.new{color:var(--blue-ink)}
.int{display:flex;flex-direction:column;gap:4px}
.ibar{display:flex;height:6px;border-radius:3px;background:var(--mist);overflow:hidden}
.isub{font-size:11px;color:var(--muted)}.isub .churn,b.churn{color:var(--red);font-weight:600}
.chip{display:inline-flex;align-items:center;height:26px;padding:0 10px;border-radius:13px;font-size:12px;font-weight:500;white-space:nowrap}
.chip.tiny{height:22px;background:var(--ice);color:#3A3B3D;font-size:11px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.empty{padding:18px 20px;color:var(--muted);font-size:13px;border-top:1px solid var(--mist)}
.lrow{display:grid;grid-template-columns:110px 1fr 36px;gap:12px;align-items:center;margin-bottom:12px;font-size:13px}
.lrow b{text-align:right;font-size:14px}.lrow span:first-child{font-weight:500}
.trk{height:10px;border-radius:5px;background:var(--mist);overflow:hidden;display:block}
.trk.thin{height:8px;border-radius:4px}.trk>span{display:block;height:100%}
.arow{margin-bottom:12px}.arow>div{display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px}
.crow{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--mist);font-size:14px;text-decoration:none;color:var(--ink)}
.crow b{color:var(--green);font-weight:600;white-space:nowrap}
.clist .crow:first-child{border-top:0;padding-top:0}
.side h2{margin-bottom:4px}.side .sub{margin:0 0 14px}
.back{font-size:14px;font-weight:500;text-decoration:none}
.btns{display:flex;gap:10px;flex-wrap:wrap}
.btn{height:44px;padding:0 18px;border-radius:8px;font:500 14px Poppins,system-ui,sans-serif;cursor:pointer}
.btn.ghost{border:1px solid var(--slate);background:#fff;color:var(--ink)}.btn.solid{border:0;background:var(--blue);color:#fff}
.btn.solid:hover{background:var(--blue-ink)}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.step{display:flex;gap:12px;align-items:flex-start}.step b{display:block;font-size:15px;font-weight:600}.step span:not(.dot){font-size:13px;color:var(--muted)}
.dot{flex:none;width:32px;height:32px;border-radius:16px;display:flex;align-items:center;justify-content:center;font-weight:600;font-size:14px}
.dot.done{background:var(--blue);color:#fff}.dot.active{background:#fff;color:var(--blue);border:2px solid var(--blue)}.dot.todo{background:var(--mist);color:var(--muted)}
.signals{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px}
.sig{padding:18px}.sig .big{font-size:30px;margin-top:4px}
.chart{display:flex;align-items:flex-end;gap:10px;margin-top:18px;border-bottom:1px solid var(--line);padding-bottom:0}
.wk{flex:1;min-width:0;display:flex;flex-direction:column;align-items:stretch}
.track{height:160px;display:flex;align-items:flex-end}
.bar{width:100%;background:var(--blue);border-radius:4px 4px 0 0}
.gap{width:100%;height:2px;border-top:2px dashed var(--slate)}
.wk span{font-size:11px;color:var(--muted);text-align:center;margin-top:6px;padding-bottom:6px}
.quote{padding:16px 0;border-top:1px solid var(--mist);display:flex;flex-direction:column;gap:6px}
.quote p{margin:0;font-size:15px;line-height:1.55}
.qmeta{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:12px;color:var(--muted)}
.linkbtn{margin-top:8px;background:none;border:0;color:var(--blue);font:500 14px Poppins,system-ui,sans-serif;cursor:pointer;padding:6px 0;text-align:left}
.kv{display:flex;justify-content:space-between;margin-top:10px;font-size:14px}
.srow{display:grid;grid-template-columns:90px 1fr 40px;gap:10px;align-items:center;margin-bottom:10px;font-size:13px}.srow b{text-align:right;color:var(--muted);font-weight:500}
.dl{display:grid;grid-template-columns:90px 1fr;gap:10px;font-size:14px;margin-top:12px}.dl span:nth-child(odd){color:var(--muted)}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.filters input,.filters select{height:40px;padding:0 12px;border:1px solid var(--slate);border-radius:8px;background:#fff;font:400 14px Poppins,system-ui,sans-serif;color:var(--ink)}
.filters input{min-width:240px}
.subhead{font-size:18px;font-weight:600}
.srcgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.src{display:flex;flex-direction:column;gap:6px}.srchead{display:flex;justify-content:space-between;align-items:center;gap:8px}
#toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--ink);color:#fff;padding:12px 18px;border-radius:10px;font-size:13px;max-width:90vw;z-index:50}
#toast[hidden]{display:none}
footer.foot{border-top:1px solid var(--line);padding-top:16px;font-size:12px;color:var(--muted);max-width:90ch}
/* weekly report content, scoped */
.rpt h1{font-size:22px;margin:0 0 14px}.rpt h2{font-size:18px;margin:26px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.rpt h3{font-size:15px;margin:20px 0 8px}.rpt p{margin:0 0 12px;max-width:76ch}
.rpt ul,.rpt ol{margin:0 0 12px;padding-left:20px;display:flex;flex-direction:column;gap:6px}
.rpt .verdict{background:var(--ice);border:1px solid var(--line);border-left:3px solid var(--blue);border-radius:8px;padding:14px 18px;margin:0 0 20px}
.rpt .verdict-k{display:block;font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin-bottom:4px}
.rpt .verdict p{margin:0;font-size:17px;line-height:1.45}
.rpt .tbl-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:8px;margin:6px 0 16px}
.rpt table{border-collapse:collapse;width:100%;min-width:560px;font-size:13px}
.rpt th{text-align:left;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding:9px 12px;background:var(--ice);border-bottom:1px solid var(--line)}
.rpt td{padding:10px 12px;border-top:1px solid var(--mist);vertical-align:top}
.rpt td.rank span{display:inline-flex;width:22px;height:22px;border-radius:4px;background:#E4F1F6;color:#1F6177;align-items:center;justify-content:center;font-weight:600;font-size:12px}
.rpt .chip{height:22px;font-size:11px;padding:0 8px}.rpt .chip.seg{background:var(--mist);color:#3A3B3D}
.rpt .sent-pos{color:var(--green)}.rpt .sent-neg{color:var(--red)}.rpt .sent-neu{color:var(--muted)}
.rpt .int-churn{background:#FCE8E8;color:#A12B2B;font-weight:600}.rpt .int-strong{background:#FFF1E6;color:#9A4A12}.rpt .int-mild{background:var(--mist);color:var(--muted)}
.rpt .note{font-size:12px;color:var(--muted)}.rpt hr{border:0;border-top:1px solid var(--line);margin:22px 0}
.rpt code{font-size:.9em;background:var(--mist);padding:1px 5px;border-radius:4px}

dialog#add-src{border:1px solid var(--line);border-radius:12px;padding:24px;width:min(480px,92vw);box-shadow:0 20px 40px rgba(0,0,0,.18);font:inherit;color:var(--ink)}
dialog#add-src::backdrop{background:rgba(38,38,38,.45)}
#add-src-form{display:flex;flex-direction:column;gap:14px}
#add-src-form label{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:500}
#add-src-form .opt{font-weight:400;color:var(--muted)}
#add-src-form input,#add-src-form select,#add-src-form textarea{padding:10px 12px;border:1px solid var(--slate);border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;color:var(--ink);background:#fff}
.dlg-btns{display:flex;justify-content:flex-end;gap:10px;margin-top:4px}

.stepnote{margin:-12px 0 0}
.statebtn{display:inline-flex;align-items:center;justify-content:space-between;gap:12px;min-width:160px;padding:0 16px 0 18px;cursor:pointer;border:1px solid currentColor;background:#F3F3F4;color:#58595B;font-weight:600}
.statebtn:hover{filter:brightness(.97)}
.statebtn:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.dots{width:44px;padding:0;font-size:22px;line-height:1}
.menuwrap{position:relative}
.menu{position:absolute;right:0;top:50px;z-index:20;min-width:200px;background:#fff;border-radius:12px;box-shadow:0 8px 24px rgba(38,38,38,.16),0 2px 6px rgba(38,38,38,.08);padding:8px;display:flex;flex-direction:column;gap:2px}
.menu button{display:flex;align-items:center;gap:10px;min-height:40px;border:0;background:none;text-align:left;padding:2px 10px;border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;color:var(--ink);cursor:pointer;width:100%}
.menu button:hover:not(:disabled),.menu button:focus-visible{background:var(--mist)}
.menu button[aria-checked=true]{background:#E4F1F6;font-weight:500}
.menu button:disabled{color:var(--slate);cursor:not-allowed}
.menu .sd{width:10px;height:10px;border-radius:5px;flex:none}
.menu em{margin-left:auto;font-style:normal;color:var(--blue)}
.menu button[aria-checked=true] em::before{content:"✓"}
@media (max-width:700px){.page{padding:0 16px}h1{font-size:26px}}
"""

JS = """
(function(){
  var views=document.querySelectorAll('[data-view]'), tabs=document.querySelectorAll('nav.tabs a');
  function show(){
    var id=(location.hash||'#overview').slice(1);
    if(!document.getElementById('v-'+id)) id='overview';
    views.forEach(function(v){ v.hidden = v.id!=='v-'+id; });
    var top = id.indexOf('req-')===0 ? 'requests' : id;
    tabs.forEach(function(a){ a.classList.toggle('on', a.getAttribute('href')==='#'+top); });
    window.scrollTo(0,0);
  }
  window.addEventListener('hashchange',show); show();

  // stage toggle: five precomputed tables, only one visible
  var segs=document.querySelectorAll('.seg');
  segs.forEach(function(b){ b.addEventListener('click',function(){
    segs.forEach(function(x){ x.classList.toggle('on', x===b); });
    document.querySelectorAll('.stage-body').forEach(function(t){ t.hidden = t.dataset.stage!==b.dataset.stage; });
  });});

  // requests filters
  var q=document.getElementById('f-q'), ft=document.getElementById('f-type'), fa=document.getElementById('f-area'), cnt=document.getElementById('f-count');
  function filt(){
    var s=(q.value||'').toLowerCase(), t=ft.value, a=fa.value, n=0;
    document.querySelectorAll('.filterable a.row').forEach(function(r){
      var ok=(!s||r.dataset.name.indexOf(s)>-1)&&(!t||r.dataset.type===t)&&(!a||r.dataset.area===a);
      r.hidden=!ok; if(ok) n++;
    });
    cnt.textContent=n+' shown';
  }
  if(q){ [q,ft,fa].forEach(function(el){ el.addEventListener('input',filt); }); filt(); }

  // evidence: show all
  document.querySelectorAll('[data-more]').forEach(function(b){ b.addEventListener('click',function(){
    var m=b.previousElementSibling; m.hidden=false; b.hidden=true; }); });


  // loop state: baked-in sample values, overridden by hand and kept in this browser
  var V=window.VOC, SKEY='voc-state-v1', over={};
  try{ over=JSON.parse(localStorage.getItem(SKEY)||'{}'); }catch(e){}
  var ST={released:['Released','#E3F2E8','#1F5E39'],being_built:['Being built','#E4F1F6','#1F6177'],wip:['WIP','#FBF0DC','#7A5210'],not_started:['Not started','#F3F3F4','#58595B']};
  function cur(id){ return Object.assign({status:'not_started'}, V.state[id]||{}, over[id]||{}); }
  function setState(id,patch){ over[id]=Object.assign({}, over[id]||{}, patch);
    try{ localStorage.setItem(SKEY,JSON.stringify(over)); }catch(e){} paint(); }
  function fmt(iso){ return iso? new Date(iso+'T00:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric'}) : ''; }
  function mk(tag,cls,txt){ var e=document.createElement(tag); if(cls) e.className=cls; if(txt!=null) e.textContent=txt; return e; }
  function chipEl(bg,fg,txt){ var c=mk('span','chip',txt); c.style.background=bg; c.style.color=fg; return c; }
  function steps(id){
    var s=cur(id), heard=document.querySelector('[data-steps="'+id+'"]').dataset.heard, out=[['Heard',heard,'done']];
    if(s.status==='not_started') out.push(['Prioritized','Not yet','active'],['Shipped','After it is built','todo'],['Told','After release','todo']);
    else if(s.status==='wip'||s.status==='being_built') out.push(['Prioritized','In the plan','done'],['Shipped','In progress','active'],['Told','After release','todo']);
    else out.push(['Prioritized','In the plan','done'],['Shipped',s.shipped_at?'Shipped '+fmt(s.shipped_at):'Shipped','done'],
      ['Told',s.told_at?'Told '+fmt(s.told_at):'Not told yet',s.told_at?'done':'active']);
    return out;
  }
  function paint(){
    document.querySelectorAll('.stc').forEach(function(el){ var s=ST[cur(el.dataset.rid).status];
      el.replaceChildren(chipEl(s[1],s[2],(el.dataset.prefix||'')+s[0])); });
    document.querySelectorAll('[data-steps]').forEach(function(box){
      var id=box.dataset.steps; box.replaceChildren();
      steps(id).forEach(function(st,i){ var row=mk('div','step'), d=mk('span','dot '+st[2], st[2]==='done'?'✓':String(i+1)), w=mk('div');
        w.appendChild(mk('b',null,st[0])); w.appendChild(mk('span',null,st[1])); row.appendChild(d); row.appendChild(w); box.appendChild(row); });
    });
    document.querySelectorAll('[data-status-wrap]').forEach(function(w){ var s=cur(w.dataset.rid).status;
      w.querySelector('[data-status-label]').textContent=ST[s][0];
      var tb=w.querySelector('.statebtn'); tb.style.background=ST[s][1]; tb.style.color=ST[s][2];
      w.querySelectorAll('[data-status-opt]').forEach(function(o){ o.setAttribute('aria-checked',String(o.dataset.statusOpt===s)); }); });
    document.querySelectorAll('[data-told-toggle]').forEach(function(btn){ var s=cur(btn.dataset.rid);
      btn.disabled=s.status!=='released'; btn.title=btn.disabled?'Available once the request is Released':'';
      btn.textContent=s.told_at?'Undo customers told':'Mark customers told'; });
    var top=V.top10, n={released:0,being_built:0,wip:0}, told10=0;
    top.forEach(function(id){ var s=cur(id); if(n[s.status]!==undefined) n[s.status]++; if(s.status==='released'&&s.told_at) told10++; });
    var acted=n.released+n.being_built+n.wip, k;
    if((k=document.getElementById('k-acted'))) k.textContent=acted+' of 10';
    if((k=document.getElementById('k-cap'))) k.textContent=n.released+' released · '+n.being_built+' being built · '+n.wip+' WIP';
    if((k=document.getElementById('k-seg'))){ var cols=[['released','#2E7D4F'],['being_built','#2F8BAA'],['wip','#C98A1B']]; k.replaceChildren();
      cols.forEach(function(c){ var d=mk('div'); d.style.width=(n[c[0]]*10)+'%'; d.style.background=c[1]; k.appendChild(d); }); }
    var all=Object.keys(V.reqs), rel=0, told=0;
    all.forEach(function(id){ var s=cur(id); if(s.status==='released'){ rel++; if(s.told_at) told++; } });
    if((k=document.getElementById('k-closed'))) k.textContent=told+' of '+rel;
    var loop={heard:top.length,prioritized:acted,shipped:n.released,told:told10};
    Object.keys(loop).forEach(function(key){ var row=document.querySelector('[data-loop="'+key+'"]'); if(!row) return;
      row.querySelector('b').textContent=loop[key]; row.querySelector('.trk span').style.width=(loop[key]*10)+'%'; });
    var sb=document.getElementById('ship-body');
    if(sb){ sb.replaceChildren();
      var ids=all.filter(function(id){ return cur(id).status==='released'; })
        .sort(function(a,b){ return (cur(b).shipped_at||'').localeCompare(cur(a).shipped_at||''); });
      if(!ids.length){ sb.appendChild(mk('div','empty','Nothing has been marked Released yet.')); }
      else{
        var h=mk('div','row ship head'); ['Request','Type','Companies','Shipped','Loop'].forEach(function(x){ h.appendChild(mk('span',null,x)); }); sb.appendChild(h);
        ids.forEach(function(id){ var r=V.reqs[id], s=cur(id), a=mk('a','row ship'); a.href='#req-'+id;
          var nm=mk('span','nm'); nm.appendChild(mk('b',null,r.name)); nm.appendChild(mk('i',null,r.area)); a.appendChild(nm);
          var ty=mk('span'); ty.appendChild(chipEl(r.kbg,r.kfg,r.klabel)); a.appendChild(ty);
          a.appendChild(mk('span','cos',String(r.companies))); a.appendChild(mk('span',null,s.shipped_at?fmt(s.shipped_at):'—'));
          var lp=mk('span'); lp.appendChild(s.told_at?chipEl('#E3F2E8','#1F5E39','Told '+fmt(s.told_at)):chipEl('#FBF0DC','#7A5210','Not told yet')); a.appendChild(lp);
          sb.appendChild(a); });
      }
    }
  }
  function today(){ return new Date().toISOString().slice(0,10); }
  function applyStatus(id,status){
    var s=cur(id);
    if(status==='released') setState(id,{status:status, shipped_at:s.shipped_at||today()});
    else setState(id,{status:status, shipped_at:null, told_at:null});
  }
  function closeMenus(){ document.querySelectorAll('.menu').forEach(function(m){ m.hidden=true; });
    document.querySelectorAll('[data-menu]').forEach(function(b){ b.setAttribute('aria-expanded','false'); }); }
  document.addEventListener('click',function(ev){
    var mb=ev.target.closest('[data-menu]');
    if(mb){ var m=mb.nextElementSibling, open=m.hidden; closeMenus(); m.hidden=!open; mb.setAttribute('aria-expanded',String(open)); return; }
    var so=ev.target.closest('[data-status-opt]');
    if(so){ applyStatus(so.closest('[data-status-wrap]').dataset.rid, so.dataset.statusOpt); closeMenus(); return; }
    var tt=ev.target.closest('[data-told-toggle]');
    if(tt&&!tt.disabled){ var id=tt.dataset.rid; setState(id,{told_at:cur(id).told_at?null:today()}); }
    closeMenus();
  });
  document.addEventListener('keydown',function(ev){ if(ev.key==='Escape') closeMenus(); });
  paint();

  // demo-only write buttons
  var toast=document.getElementById('toast'), tt;
  document.querySelectorAll('[data-demo]').forEach(function(b){ b.addEventListener('click',function(){
    toast.textContent='Demo only. In the live version this changes the request state file.'; toast.hidden=false;
    clearTimeout(tt); tt=setTimeout(function(){ toast.hidden=true; },3200); }); });


  // add-a-source (demo): adds a Requested card in the page only
  var dlg=document.getElementById('add-src'), openBtn=document.getElementById('add-src-open');
  if(dlg&&openBtn){
    var form=document.getElementById('add-src-form');
    openBtn.addEventListener('click',function(){ form.reset(); dlg.showModal(); form.elements.name.focus(); });
    document.getElementById('add-src-cancel').addEventListener('click',function(){ dlg.close(); });
    form.addEventListener('submit',function(){
      var f=form.elements, card=document.createElement('div'); card.className='card pad src';
      var head=document.createElement('div'); head.className='srchead';
      var b=document.createElement('b'); b.textContent=f.name.value.trim();
      var c=document.createElement('span'); c.className='chip'; c.style.background='#FBF0DC'; c.style.color='#7A5210'; c.textContent='Requested';
      head.appendChild(b); head.appendChild(c);
      var s=document.createElement('span'); s.className='sub'; s.textContent=f.kind.value+' · owner '+f.owner.value.trim();
      card.appendChild(head); card.appendChild(s);
      document.getElementById('srcgrid').appendChild(card);
      toast.textContent='Demo only. In the live version this opens a task for '+f.owner.value.trim()+' and adds the source to the registry.';
      toast.hidden=false; clearTimeout(tt); tt=setTimeout(function(){ toast.hidden=true; },4200);
    });
  }

  // weekly report picker
  var pick=document.getElementById('rp-pick');
  if(pick){ var sh=function(){ document.querySelectorAll('.rpt').forEach(function(a){ a.hidden = a.id!=='rp-'+pick.value; }); };
    pick.addEventListener('change',sh); sh(); }
})();
"""


def render_app(agg: dict, state_doc: dict, sources_doc: dict, reports: list[dict],
               *, gate_password: str | None = None) -> str:
    ctx = build_context(agg, state_doc, sources_doc)
    cov = agg["coverage"]
    today = date.today()
    upd = f"Last updated {today.strftime('%b')} {today.day}, {today.year}"
    upd_tip = (f"Rebuilt on this date. Reports and notes in this build run through the week of "
               f"{short_date(cov['latest_week_start'])}." if cov.get("latest_week_start") else "Date this build was made.")
    views = (
        ("overview", overview_view(ctx)),
        ("requests", requests_view(ctx)),
        ("shipped", shipped_view(ctx)),
        ("sources", sources_view(ctx, reports)),
        *((f"req-{r['id']}", detail_view(ctx, r)) for r in ctx["everyone"]),
    )
    body = "".join(f'<section data-view id="v-{esc(vid)}" hidden>{content}</section>' for vid, content in views)
    gate_markup, gate_css, gate_script = gate_parts(gate_password) if gate_password else ("", "", "")
    import json as _json
    voc_json = _json.dumps({
        "top10": [r["id"] for r in ctx["top10"]],
        "state": {r["id"]: {k: v for k, v in ctx["st"](r["id"]).items() if k in ("status", "shipped_at", "told_at")}
                  for r in ctx["everyone"]},
        "reqs": {r["id"]: {"name": r["name"], "area": r["area_name"], "companies": r["companies"],
                           "klabel": KIND_LABEL.get(r["kind"], r["kind"]),
                           "kbg": TYPE_STYLE.get(r["kind"], ("#F3F3F4", "#3A3B3D"))[0],
                           "kfg": TYPE_STYLE.get(r["kind"], ("#F3F3F4", "#3A3B3D"))[1]} for r in ctx["everyone"]},
    }).replace("</", "<\\/")
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in
                  (("overview", "Overview"), ("requests", "Requests"), ("shipped", "Shipped"), ("sources", "Sources")))
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Customer Signal</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>{CSS}{gate_css}</style>
</head><body{' class="pw-locked"' if gate_password else ''}>
{gate_markup}
<div id="app">
<header class="top-bar"><div class="page">
  <div class="brand"><img src="assets/ninety-logo.svg" alt="Ninety" height="24"><span>Customer Signal</span></div>
  <nav class="tabs" aria-label="Sections">{nav}</nav>
  <span class="upd" title="{esc(upd_tip)}"><i aria-hidden="true"></i>{esc(upd)}</span>
</div></header>
<main class="page">{body}
<footer class="foot">Concept demo on sanitized data, a static snapshot. Request status, loop dates and the source list are
illustrative inputs. Customer stage is a demo rule derived from the report segments, not the real HubSpot segmentation.
Seats are not in the data yet.</footer>
</main>
</div>
<div id="toast" role="status" hidden></div>
<script>window.VOC={voc_json};</script>
<script>{JS}</script>
{f'<script>{gate_script}</script>' if gate_password else ''}
</body></html>
"""
