"""The Scout demo app, built to the Riff design (Overview and Request detail).

One static page, no server, no build tooling. `render_app` takes the computed aggregates
(aggregate.py), the loop state (data/request_state.yaml), the source registry
(data/sources.yaml) and the rendered weekly reports, and returns the whole HTML document.
Views are plain sections switched by the URL hash: #overview, #requests, #shipped, #sources
and #req-<request id>.

What is computed and what is illustrative:
  - computed from notes: rank, score, companies, weekly series, intensity, 3-week move,
    per-stage ranks, area totals, climbing.
  - illustrative inputs: status and loop dates (request_state.yaml), the source registry.
  - placeholders kept from the design because there is no data yet: seats affected (demo numbers).
  - demo approximation: customer stage, derived from the report Segment column (see
    extract_md.derive_stage); the real rules are Lis's HubSpot segmentation.
"""
from __future__ import annotations

import html as H
import re
from datetime import date, timedelta
import hashlib

STAGES = ("all", "trial", "new", "existing", "coach")
STAGE_LABEL = {"all": "All", "trial": "Trials", "new": "New", "existing": "Existing", "coach": "Coaches"}
STREAM_CODE = {"commercial-engine": "CE", "mobile": "MO", "pre-sales": "PS"}
STREAM_NAME = {"commercial-engine": "Commercial Engine", "mobile": "Mobile", "pre-sales": "Pre-sales"}
SOURCE_LABEL = {"gong": "Gong", "intercom": "Intercom", "in-app": "In-app", "manual": "Manual note"}
KIND_LABEL = {"defect": "Defect", "gap": "Gap", "confusion": "Confusion", "pricing": "Pricing",
              "integration": "Integration", "adoption": "Adoption"}
TYPE_STYLE = {"confusion": ("#FFF1E6", "#9A4A12"), "pricing": ("#e7f2f4", "#096c7f"),
              "defect": ("#FCE8E8", "#A12B2B"), "adoption": ("#f1f3f3", "#3a4547"),
              "gap": ("#f1f3f3", "#3a4547"), "integration": ("#EEF0F8", "#3B4A8C")}
STATUS = {"hypothesis": ("Hypothesis", "#f1f3f3", "#626f72"), "prioritized": ("Prioritized", "#FBF0DC", "#7A5210"),
          "being_built": ("Being built", "#e7f2f4", "#096c7f"), "released": ("Released", "#E3F2E8", "#1F5E39"),
          "announced": ("Announced", "#dde3e4", "#3a4547")}
ACTED_ON = ("released", "being_built", "prioritized")


def sols_of(s: dict) -> list:
    return s.get("solutions") or []


def n_ship(s: dict) -> int:
    """Solutions that have shipped (Released or Announced)."""
    return sum(1 for x in sols_of(s) if x.get("status") in ("released", "announced"))


def n_ann(s: dict) -> int:
    return sum(1 for x in sols_of(s) if x.get("status") == "announced")


def eff(s: dict) -> str:
    """Where the request counts on the Overview: work in flight wins, else released if any solution shipped."""
    sts = {x.get("status") for x in sols_of(s)}
    if "being_built" in sts:
        return "being_built"
    if "prioritized" in sts:
        return "prioritized"
    return "released" if n_ship(s) else "hypothesis"


def request_stage(s: dict) -> str:
    """The request's stage chip: eff, except Announced when every solution is announced (the request is quiet)."""
    e = eff(s)
    if e == "released" and all(x.get("status") == "announced" for x in sols_of(s)):
        return "announced"
    return e


VAL: dict = {"avg_arr": {}, "retention": ["paying", "paying_at_risk"], "pipeline": ["trial", "prospect"]}
VALUE_TIP = "Demo estimate: companies raising it, by account type, times a placeholder average ARR. Not real revenue."
DEFS: dict = {"types": {}, "statuses": {}}   # filled by render_app from taxonomy/definitions.yaml
SEVERITY = {"churn-threatening": 3, "strong": 2, "mild": 1}


def money(n: float) -> str:
    if n >= 1_000_000:
        return f"${n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"${n / 1000:.0f}K"
    if n >= 1000:
        return f"${n / 1000:.1f}K"
    return f"${n:.0f}"


def est_value(mix: dict) -> dict:
    """Demo estimate of ARR attached to a set of companies, from their account-type counts."""
    avg = VAL["avg_arr"]
    ret = sum(mix.get(k, 0) * avg.get(k, 0) for k in VAL["retention"])
    pipe = sum(mix.get(k, 0) * avg.get(k, 0) for k in VAL["pipeline"])
    return {"retention": ret, "pipeline": pipe, "total": ret + pipe,
            "n_ret": sum(mix.get(k, 0) for k in VAL["retention"]),
            "n_pipe": sum(mix.get(k, 0) for k in VAL["pipeline"])}


def captured_value(ctx: dict) -> dict:
    """Demo estimate of ARR attached to every request marked Released, each company once."""
    buckets = ctx["agg"].get("company_buckets", [])
    seen: set = set()
    mix: dict = {}
    for r in ctx["released"]:
        for i in r.get("company_ids", []):
            if i not in seen:
                seen.add(i)
                mix[buckets[i]] = mix.get(buckets[i], 0) + 1
    return est_value(mix)


def esc(s) -> str:
    return H.escape("" if s is None else str(s))


def chip(text: str, bg: str, fg: str, extra: str = "", tip: str = "") -> str:
    tipattr = f' data-tip="{esc(tip)}"' if tip else ""
    return f'<span class="chip" style="background:{bg};color:{fg}{extra}"{tipattr}>{esc(text)}</span>'


def type_chip(kind: str, prefix: str = "") -> str:
    bg, fg = TYPE_STYLE.get(kind, ("#f1f3f3", "#3a4547"))
    return chip(prefix + KIND_LABEL.get(kind, kind), bg, fg, tip=DEFS["types"].get(kind, ""))


STAGE_DOT = {"hypothesis": "#c6cecf", "prioritized": "#C98A1B", "being_built": "#0b7f95", "released": "#2E7D4F", "announced": "#3a4547"}


def solution_lines(s: dict) -> str:
    """The Solutions cell in the request tables: up to two solutions, each with its stage."""
    sols = sols_of(s)
    if not sols:
        return '<span class="sl none">No solution yet</span>'
    out = "".join(
        f'<span class="sl" data-tip="{STATUS.get(x.get("status"), STATUS["hypothesis"])[0]}"><i style="background:{STAGE_DOT.get(x.get("status"), "#c6cecf")}"></i>'
        f'<span>{esc(x.get("name") or "Solution " + str(i))}</span></span>' for i, x in enumerate(sols[:2], 1))
    if len(sols) > 2:
        out += f'<span class="sl more">+{len(sols) - 2} more</span>'
    return out


def status_chip(status: str, prefix: str = "") -> str:
    label, bg, fg = STATUS.get(status, STATUS["hypothesis"])
    return chip(prefix + label, bg, fg, tip=DEFS["statuses"].get(status, ""))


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
    return (f'<span class="ibar"><span style="width:{sw:.0f}%;background:#1c2628"></span>'
            f'<span style="width:{100 - sw:.0f}%;background:#c6cecf"></span></span>'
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
        s["solutions"] = [dict(x) for x in (s.get("solutions") or [])]
        return s

    ranked, emerging = agg["ranked"], agg["emerging"]
    everyone = ranked + emerging
    top10 = ranked[:10]
    acted = [r for r in top10 if eff(st(r["id"])) in ACTED_ON]
    released = [r for r in everyone if n_ship(st(r["id"]))]          # requests with at least one shipped solution
    sol_shipped = sum(n_ship(st(r["id"])) for r in everyone)
    sol_ann = sum(n_ann(st(r["id"])) for r in everyone)
    sources = (sources_doc or {}).get("sources", [])
    live = [s for s in sources if s.get("status") == "live"]
    return {"agg": agg, "st": st, "ranked": ranked, "emerging": emerging, "everyone": everyone,
            "top10": top10, "acted": acted, "released": released,
            "sol_shipped": sol_shipped, "sol_ann": sol_ann,
            "sources": sources, "live": live,
            "avail3": agg.get("trend_availability", {}).get("3w", False)}


def req_row(ctx: dict, r: dict, stage: str = "all") -> str:
    st = ctx["st"](r["id"])
    if stage == "all":
        rank, cos = r.get("rank"), r["companies"]
        move = move_cell(r, ctx["avail3"])
        val = est_value(r.get("account_mix", {}))
    else:
        cut = r["by_stage"][stage]
        rank, cos = cut["rank"], cut["companies"]
        move = '<span class="mv flat">—</span>'
        val = est_value(cut.get("account_mix", {}))
    return (
        f'<a class="row" href="#req-{esc(r["id"])}" data-type="{esc(r["kind"])}" data-area="{esc(r["area_name"])}" '
        f'data-name="{esc(r["name"].lower())}">'
        f'<span class="rk">{rank if rank is not None else "—"}</span>'
        f'<span class="nm"><b>{esc(r["name"])}</b><i>{esc(r["area_name"])}</i><span class="nmt">{type_chip(r["kind"])}</span></span>'
        f'<span class="cos">{cos}</span>'
        f'<span class="val" data-tip="Keep {money(val["retention"])} · Win {money(val["pipeline"])}"><b>{money(val["total"])}</b></span>'
        f'<span>{move}</span>'
        f'<span class="int">{intensity_cell(intensity_counts(r["evidence"], stage))}</span>'
        f'<span class="stc" data-rid="{esc(r["id"])}">{solution_lines(st)}</span>'
        f'</a>')


ROW_HEAD = ('<div class="row head"><span>#</span><span>Request</span><span>Companies</span>'
            f'<span data-tip="{esc(VALUE_TIP)}">Est. ARR</span><span>3-week move</span><span>Intensity</span><span>Solutions</span></div>')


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
        out.append(f'<div class="stage-body" data-stage="{stage}" data-n="{len(rows)}"{"" if stage == "all" else " hidden"}>{body}</div>')
    return "".join(out)


def VALUE_CAPTURED_TIP() -> str:
    a = VAL["avg_arr"]
    return ("Estimated ARR of the companies that raised requests with a solution released in the chosen range. "
            "Each company is counted once, however many solved requests it raised. Kept is paying and at-risk customers, "
            f"won is trials and prospects. Demo averages: paying {money(a.get('paying', 0))}, at risk {money(a.get('paying_at_risk', 0))}, "
            f"trial {money(a.get('trial', 0))}, prospect {money(a.get('prospect', 0))}.")


def kpis(ctx: dict) -> str:
    agg, st = ctx["agg"], ctx["st"]
    top10, acted = ctx["top10"], ctx["acted"]
    counts = {k: sum(1 for r in top10 if eff(st(r["id"])) == k) for k in ACTED_ON}
    seg = "".join(f'<div style="width:{counts[k] * 10}%;background:{c}"></div>'
                  for k, c in (("released", "#2E7D4F"), ("being_built", "#0b7f95"), ("prioritized", "#C98A1B")))
    cap = f'{counts["released"]} released · {counts["being_built"]} being built · {counts["prioritized"]} prioritized'
    cap = captured_value(ctx)
    return f"""
<section class="kpis" aria-label="Loop health">
  <div class="card kpi"><div class="eyebrow">Requests tracked</div><div class="big">{len(ctx["ranked"])}</div>
    <div class="sub">across {len(agg["areas"])} product areas</div></div>
  <div class="card kpi"><div class="eyebrow">Top 10 acted on</div><div class="big accent" id="k-acted">{len(acted)} of 10</div>
    <div class="segbar" id="k-seg">{seg}</div><div class="sub" id="k-cap">{cap}</div></div>
  <div class="card kpi"><div class="eyebrow">Solutions released</div>
    <div class="big" id="k-rel">{ctx["sol_shipped"]}</div>
    <div class="sub" id="k-relcap">{ctx["sol_ann"]} announced to customers</div></div>
  <div class="card kpi"><div class="eyebrow" data-tip="{esc(VALUE_CAPTURED_TIP())}">Value captured</div>
    <div class="big accent" id="k-val" data-tip="Kept {money(cap["retention"])} · Won {money(cap["pipeline"])}">{money(cap["total"])}</div>
    <div class="sub" id="k-valcap">From {len(ctx["released"])} solved request{"" if len(ctx["released"]) == 1 else "s"}</div></div>
</section>"""


def side_panels(ctx: dict) -> str:
    agg, st = ctx["agg"], ctx["st"]
    top10 = ctx["top10"]
    heard = len(top10)
    prioritized = len(ctx["acted"])
    shipped = sum(1 for r in top10 if n_ship(st(r["id"])))
    told = sum(1 for r in top10 if n_ann(st(r["id"])))
    loop = "".join(
        f'<div class="lrow" data-loop="{lab.lower()}"><span>{lab}</span><span class="trk"><span style="width:{n * 10}%;'
        f'background:{"#C98A1B" if lab == "Announced" else "#0b7f95"}"></span></span><b>{n}</b></div>'
        for lab, n in (("Hypothesis", heard), ("Prioritized", prioritized), ("Shipped", shipped), ("Announced", told)))
    areas = agg["areas"][:6]
    amax = areas[0]["score_total"] if areas else 1
    area_rows = "".join(
        f'<div class="arow"><div><span>{esc(a["name"])}</span><b>{a["score_total"]:.0f}</b></div>'
        f'<span class="trk thin"><span style="width:{a["score_total"] / amax * 100:.0f}%;background:#0b7f95"></span></span></div>'
        for a in areas)
    rising = "".join(
        f'<a class="crow" href="#req-{esc(c["id"])}"><span>{esc(c["name"])}</span>'
        f'<b>#{c["from_rank"]} → #{c["to_rank"]}</b></a>' for c in agg["climbing"]) \
        or '<div class="empty">Nothing has climbed yet.</div>'
    return f"""
<aside class="side">
  <section class="card pad"><h2>The loop this quarter</h2>{loop}</section>
  <section class="card pad"><h2>Where friction clusters</h2>{area_rows}</section>
  <section class="card pad"><h2>Climbing fastest</h2><div class="clist">{rising}</div></section>
</aside>"""


def overview_view(ctx: dict) -> str:
    agg = ctx["agg"]
    cov = agg["coverage"]
    stage_dd = filter_dropdown("stage", "Customers", (("all", "All customers"), ("trial", "Trials"), ("new", "New customers"),
                               ("existing", "Existing customers"), ("coach", "Coaches")), "all",
                               "Stage is a demo rule from the report segments, not the real HubSpot rules.", big=True)
    return f"""
<div class="hero">
  <h1 class="herodd">{range_dropdown(big=True)}{stage_dd}</h1>
</div>
{kpis(ctx)}
<div class="cols">
  <section class="card main-card" aria-label="Ranked requests">
    <div class="cardhead"><h2 id="top-title">Top {len(ctx["top10"])} requests</h2><span class="hlinks"><a class="qicon" href="#methodology" aria-label="How this is ranked" data-tip="How this is ranked"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M6.1 6.2a2 2 0 1 1 2.8 1.8c-.6.3-.9.7-.9 1.3"/><circle cx="8" cy="11.6" r=".6" fill="currentColor" stroke="none"/></svg></a></span></div>
    <div class="scroll"><div class="tbl">{ROW_HEAD}{stage_tables(ctx)}</div></div>
    <div class="cardfoot"><a class="btn ghost" href="#requests">View all requests</a></div>
  </section>
  {side_panels(ctx)}
</div>"""


def requests_view(ctx: dict) -> str:
    kinds = sorted({r["kind"] for r in ctx["everyone"]})
    areas = sorted({r["area_name"] for r in ctx["everyone"]})
    rows = "".join(req_row(ctx, r) for r in ctx["ranked"])
    em = "".join(req_row(ctx, r) for r in ctx["emerging"])
    type_dd = filter_dropdown("rtype", "Type", (("all", "All"),) + tuple((k, KIND_LABEL.get(k, k)) for k in kinds), "all")
    tool_dd = filter_dropdown("rtool", "Tool", (("all", "All"),) + tuple((a, a) for a in areas), "all")
    em_block = (f'<h3 class="subhead">Emerging: fewer than 3 companies, not yet ranked</h3>'
                f'<div class="scroll"><div class="tbl filterable">{ROW_HEAD}{em}</div></div>') if em else ""
    return f"""
<div class="hero"><div><div class="eyebrow">All requests</div><h1>{len(ctx["ranked"])} ranked requests</h1></div></div>
<div class="filters">
  <input id="f-q" type="search" placeholder="Search requests" aria-label="Search requests">
  {type_dd}
  {tool_dd}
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


# DEMO PLACEHOLDERS: no per-company seat count or spend is in the data yet. Each company gets a stable
# pseudo-random size level; spend is the account-type average times that level's weight. The card scales the
# result so its total equals the request's estimated value. Real seats and ARR (Omni / HubSpot) replace this.
SIZE_LEVELS = [("1–5 seats", 0.30, 0.35), ("6–15 seats", 0.28, 0.70), ("16–50 seats", 0.20, 1.10),
               ("51–150 seats", 0.15, 1.70), ("150+ seats", 0.07, 2.90)]
SEAT_MID = [3, 10, 30, 100, 220]      # demo seat count for a company at each size level
SPEND_BANDS = [("Under $5K", 0, 5000), ("$5K–$10K", 5000, 10000), ("$10K–$25K", 10000, 25000), ("$25K and up", 25000, 10 ** 12)]


def demo_size_level(cid: int) -> int:
    u = int(hashlib.md5(f"co{cid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    acc = 0.0
    for i, (_, p, _w) in enumerate(SIZE_LEVELS):
        acc += p
        if u <= acc:
            return i
    return len(SIZE_LEVELS) - 1


def breakdown_card() -> str:
    """Skeleton only: the tables are drawn in the browser so they follow the time range."""
    return """
    <section class="card pad" aria-label="Who is raising it">
      <div class="cardhead tight"><h2>Who is raising it</h2>
        <div class="segs sm" role="group" aria-label="Breakdown">
          <button type="button" class="seg on" data-brk-btn="size">Company size</button>
          <button type="button" class="seg" data-brk-btn="spend">Annual spend</button></div></div>
      <div class="brkbody" data-brk="size"></div>
      <div class="brkbody" data-brk="spend" hidden></div>
      <p class="fine">Demo placeholder. Seat counts and spend per company are not in the data yet, so each company gets a made-up but stable size, scaled to this request's estimated value. Customers who are paying or in trial or prospect are counted; churned ones are not.</p>
    </section>"""


def week_start_iso(label: str) -> str:
    m = re.match(r"(\d{4})-W(\d{2})", label or "")
    return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1).isoformat() if m else ""


RANGE_OPTS = (("30", "30 days"), ("60", "60 days"), ("90", "90 days"), ("ytd", "Year to date"), ("all", "All time"))


def filter_dropdown(kind: str, label: str, options, current: str, tip: str = "", big: bool = False) -> str:
    """A dropdown built on the app's menu component (not a native select). big = headline style: no fill, no outline."""
    cur_label = dict(options)[current]
    items = "".join(
        f'<button type="button" role="menuitemradio" data-fopt="{esc(k)}" data-flabel="{esc(lab)}" aria-checked="{"true" if k == current else "false"}">{esc(lab)}<em></em></button>'
        for k, lab in options)
    tip_attr = ""  # no hover tips on filter menus: they cover the options
    lab_html = "" if big else f'<span class="fl">{label}</span>'
    size = 18 if big else 12
    return (f'<div class="menuwrap fdrop{" big" if big else ""}" data-fdrop="{kind}"><button type="button" class="fbtn{" big" if big else ""}" data-menu aria-haspopup="menu" aria-expanded="false" aria-label="{esc(label)}"{tip_attr}>'
            f'{lab_html}<span class="fv" data-fval>{esc(cur_label)}</span>'
            f'<svg width="{size}" height="{size * 2 // 3}" viewBox="0 0 12 8" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M1 1.5l5 5 5-5"/></svg></button>'
            f'<div class="menu" role="menu" hidden>{items}</div></div>')


RANGE_BIG = (("30", "Last 30 days"), ("60", "Last 60 days"), ("90", "Last 90 days"), ("ytd", "Year to date"), ("all", "All time"))
RANGE_TIP = ("Overview: filters Solutions released, Value captured and the Shipped page by release date. "
             "Request page: filters notes and cards. Counted back from the date the reports run through.")


def range_dropdown(big: bool = False) -> str:
    return filter_dropdown("range", "Range", RANGE_BIG if big else RANGE_OPTS, "all", RANGE_TIP, big=big)


def detail_view(ctx: dict, r: dict) -> str:
    agg, st = ctx["agg"], ctx["st"](r["id"])
    rank = r.get("rank")
    val = est_value(r.get("account_mix", {}))
    eyebrow = f"Rank #{rank}" if rank else "Emerging"
    stage_chip_text = stage_mix(r)
    # weekly chart
    series = r["series"]
    peak = max((s["companies"] for s in series), default=0) or 1
    def bar(n: int) -> str:
        if not n:
            return '<div class="gap"></div>'
        return f'<div class="bar" style="height:{max(round(n / peak * 100), 3)}%"></div>'
    wstart = week_start_iso
    bars = "".join(
        f'<div class="wk" data-ws="{wstart(s["week"])}" title="{esc(s["week"])}: {s["companies"]} {"company" if s["companies"] == 1 else "companies"}">'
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
        inten = {"churn-threatening": "churn", "strong": "strong"}.get(e.get("intensity"), "mild")
        return (f'<div class="quote" data-ws="{wstart(e["week"])}" data-cid="{e.get("cid", "")}" data-src="{esc(e.get("source") or "")}" '
                f'data-stg="{esc(e.get("stage") or "")}" data-int="{inten}"><p>{esc(text)}</p><div class="qmeta">{streams}<span>{esc(src)}</span>'
                f'<span>·</span><span>{esc(stage)}</span><span>·</span><span>{esc(e["week"])}</span></div></div>')
    ev_html = ('<div data-f="quotes">' + "".join(ev_item(e) for e in ev) + '</div>'
               '<div class="empty" data-f="noquotes" hidden>No notes in this time range.</div>'
               f'<button type="button" class="linkbtn" data-more hidden>Show all {len(ev)} notes</button>')
    # sidebar
    streams = r["streams_present"]
    src_counts: dict = {}
    for e in r["evidence"]:
        if e.get("source"):
            src_counts[e["source"]] = src_counts.get(e["source"], 0) + 1
    heard_in = "".join(f'<div class="kv"><span>{esc(SOURCE_LABEL.get(k, k))}</span><b>{n}</b></div>'
                       for k, n in sorted(src_counts.items(), key=lambda kv: (-kv[1], SOURCE_LABEL.get(kv[0], kv[0])))) \
        or '<div class="empty">No source recorded on these notes.</div>'
    cuts = {s: r["by_stage"][s]["companies"] for s in ("trial", "new", "existing", "coach")}
    cmax = max(cuts.values()) or 1
    stage_rows = "".join(
        f'<div class="srow"><span>{STAGE_LABEL[s]}</span><span class="trk thin"><span style="width:{n / cmax * 100:.0f}%;'
        f'background:#0b7f95"></span></span><b>{n}</b></div>' for s, n in cuts.items())
    return f"""
<a class="back" href="#requests">← All requests</a>
<div class="hero top">
  <div class="grow"><div class="eyebrow">{eyebrow}</div><h1>{esc(r["name"])}</h1>
    <div class="chips">{type_chip(r["kind"], "Type: ")}{chip("Tool: " + r["area_name"], "#f1f3f3", "#3a4547")}
      {chip(stage_chip_text, "#f1f3f3", "#3a4547")}</div></div>
  <div class="btns">
<span class="reqsum" data-reqsum="{esc(r["id"])}"></span>
    <div class="menuwrap">
      <button type="button" class="btn ghost dots" data-menu aria-haspopup="menu" aria-expanded="false" aria-label="More actions">⋯</button>
      <div class="menu" role="menu" hidden>
        <button type="button" role="menuitem" data-demo>Merge request</button></div></div>
  </div>
</div>
<div class="rangebar"><span class="sub" data-f="rangecap"></span>{range_dropdown()}</div>
<div class="cols">
  <div class="stack">
    <section class="signals" aria-label="Signal">
      <div class="card sig"><div class="eyebrow">Companies</div><div class="big" data-f="companies">{r["companies"]}</div></div>
      <div class="card sig"><div class="eyebrow">Weeks heard</div><div class="big"><span data-f="weeks">{r["weeks_present"]}</span> <span class="of">of <span data-f="weeksof">{r["weeks_in_range"]}</span></span></div></div>
      <div class="card sig"><div class="eyebrow">Score</div><div class="big">{r["friction_score"]:.2f}</div><div class="sub" data-f="alltime" hidden>All time</div></div>
      <div class="card sig"><div class="eyebrow" data-tip="{esc(VALUE_TIP)}">Retention exposure</div><div class="big" data-f="ret">{money(val["retention"])}</div><div class="sub"><span data-f="retn">{val["n_ret"]}</span> <span data-f="retw">compan{"y" if val["n_ret"] == 1 else "ies"}</span></div></div>
      <div class="card sig"><div class="eyebrow" data-tip="{esc(VALUE_TIP)}">Pipeline exposure</div><div class="big" data-f="pipe">{money(val["pipeline"])}</div><div class="sub"><span data-f="pipen">{val["n_pipe"]}</span> <span data-f="pipew">compan{"y" if val["n_pipe"] == 1 else "ies"}</span></div></div>
      <div class="card sig"><div class="eyebrow" data-tip="Demo placeholder: seat counts per company are not in the data yet.">Seats affected</div><div class="big" data-f="seats">{sum(SEAT_MID[demo_size_level(c)] for c in r.get("company_ids", [])):,}</div><div class="sub">Demo estimate</div></div>
    </section>
    <section class="card pad" aria-label="Solutions" data-solutions="{esc(r["id"])}">
      <div class="cardhead tight"><h2>Solutions</h2></div>
      <div class="solbody"></div>
      <div class="soladd"><button type="button" class="btn solid" data-add-sol data-rid="{esc(r["id"])}">Add solution</button></div>
    </section>
{breakdown_card()}
    <section class="card pad" aria-label="Weekly trend">
      <div class="cardhead tight"><h2>Companies raising it, week by week</h2><span class="sub">{move}</span></div>
      <div class="chart" data-rid="{esc(r["id"])}" role="img" aria-label="Companies per reported week">{bars}</div>
      <p class="fine">Bars are distinct companies per reported week. Weeks with no bar had no notes on this request. A green dashed line marks the week a solution was released.</p>
    </section>
    <section class="card pad" aria-label="Evidence">
      <div class="cardhead tight"><h2>What customers said</h2><span class="sub" data-f="evsum">{ev_sum}</span></div>
      <p class="fine">One-line summaries of each note, most severe first.</p>
      {ev_html}
    </section>
  </div>
  <aside class="side">
    <section class="card pad"><h2>Heard in</h2><p class="sub">Notes by source</p><div data-f="heard">{heard_in}</div></section>
    <section class="card pad"><h2>By customer stage</h2><p class="sub">Companies per stage (demo rule from report segments)</p><div data-f="stages">{stage_rows}</div></section>
  </aside>
</div>"""



def _w(x) -> str:
    return f"{x:g}"


def methodology_view(ctx: dict, ranking: dict) -> str:
    cov = ctx["agg"]["coverage"]
    w = (ranking or {}).get("weights", {})
    inten, src, acct = w.get("intensity", {}), w.get("source", {}), w.get("account", {})
    boost = (ranking or {}).get("persistence", {}).get("max_boost", 0.5)
    g = (ranking or {}).get("guardrails", {})
    minc, mins = g.get("min_companies", 3), g.get("min_companies_stage", 2)
    nweeks, notes, unl = len(cov["weeks"]), cov["notes"], cov.get("unlabeled_notes", 0)
    top = inten.get("churn-threatening", 3) * src.get("volunteered", 1.5) * acct.get("paying_at_risk", 1.5)
    low = inten.get("mild", 1) * src.get("convened", 1) * acct.get("prospect", 1)

    def rows(items):
        return "".join(f"<tr><td>{label}</td><td>{note}</td><td class='num'>×{_w(val)}</td></tr>" for label, note, val in items)

    inten_rows = rows([("Mild", "A question or a passing mention", inten.get("mild", 1)),
                       ("Strong", "Clear frustration or a blocker", inten.get("strong", 1.5)),
                       ("Churn-threatening", "Says they may leave, or is asking for a refund", inten.get("churn-threatening", 3))])
    src_rows = rows([("Convened", "We asked, on a Gong call or in an Intercom chat", src.get("convened", 1)),
                     ("Volunteered", "They wrote in on their own, for example in-app", src.get("volunteered", 1.5))])
    acct_rows = rows([("Prospect, trial or unknown", "Not a paying customer yet", acct.get("prospect", 1)),
                      ("Paying", "A paying customer", acct.get("paying", 1.25)),
                      ("Paying, at risk", "Paying, but looks like a Ghost or Struggler", acct.get("paying_at_risk", 1.5)),
                      ("Churned", "Left us", acct.get("churned", 1.25))])
    _lab = {"paying": "Paying customer", "paying_at_risk": "Paying, at risk", "trial": "Trial", "prospect": "Prospect"}
    _bucket = {"paying": "Keep", "paying_at_risk": "Keep", "trial": "Win", "prospect": "Win"}
    value_rows = "".join(f"<tr><td>{_lab[k]}</td><td>{_bucket[k]}</td><td class='num'>{money(VAL['avg_arr'].get(k, 0))} each</td></tr>"
                         for k in ("paying", "paying_at_risk", "trial", "prospect"))
    defs_html = "".join(f"<dt>{chip(KIND_LABEL.get(k, k), *TYPE_STYLE.get(k, ('#f1f3f3', '#3a4547')))}</dt><dd>{esc(DEFS['types'][k])}</dd>"
                        for k in KIND_LABEL if DEFS["types"].get(k))
    defs_html += "".join(f"<dt>{chip(STATUS[k][0], STATUS[k][1], STATUS[k][2])}</dt><dd>{esc(DEFS['statuses'][k])}</dd>"
                         for k in STATUS if DEFS["statuses"].get(k))
    return f"""
<div class="hero"><div><div class="eyebrow">How the numbers work</div><h1>Methodology</h1></div></div>
<div class="doc">
  <section class="card pad">
    <h2>The ranking in one sentence</h2>
    <p class="lead">A request's score is the number of <b>different companies</b> raising it. Each company counts more when its feedback was
    severe, volunteered, or from an account we can't afford to lose, and the total is boosted a little when the request keeps coming back week after week.</p>
    <p>We rank on friction instead of raw note counts because counting notes has four known problems: one chatty account can count three times,
    a busy sales week inflates whatever prospects ask about, a passing question counts the same as a threat to cancel, and a one-week spike looks like a long-running problem.</p>
  </section>

  <section class="card pad">
    <h2>How a score is built</h2>
    <ol class="steps-list">
      <li><b>Count companies, not notes.</b> Each company counts once per request, however many notes it produced.</li>
      <li><b>Weight each company.</b> Weight is intensity × source × account, using that company's strongest note on the request.</li>
      <li><b>Add up the companies.</b></li>
      <li><b>Boost for persistence.</b> Multiply by 1 + {_w(boost)} × (weeks the request appeared ÷ weeks reported). Heard every week earns up to a {boost * 100:.0f}% boost, and a one-week spike earns almost none.</li>
    </ol>
    <div class="grid3">
      <div><h3>Intensity</h3><div class="scroll"><table class="mtbl"><tbody>{inten_rows}</tbody></table></div></div>
      <div><h3>Source</h3><div class="scroll"><table class="mtbl"><tbody>{src_rows}</tbody></table></div></div>
      <div><h3>Account</h3><div class="scroll"><table class="mtbl"><tbody>{acct_rows}</tbody></table></div></div>
    </div>
    <p class="callout"><b>Worked example.</b> A paying at-risk customer who volunteers a churn-threatening complaint weighs
    {_w(inten.get("churn-threatening", 3))} × {_w(src.get("volunteered", 1.5))} × {_w(acct.get("paying_at_risk", 1.5))} = <b>{_w(round(top, 2))}</b>.
    A prospect asking a mild question on a sales call weighs <b>{_w(round(low, 2))}</b>. The spread is wide on purpose, and the one-company-once rule stops any single account from dominating.</p>
  </section>

  <section class="card pad">
    <h2>Estimated value (demo)</h2>
    <p class="callout"><b>These dollar figures are placeholders.</b> They show how the dashboard will look once real revenue is connected. They are not real revenue.</p>
    <p>For each request, the estimate is the number of companies raising it, by account type, times an average ARR for that type. It is shown as two numbers, because they mean different things:</p>
    <ul>
      <li><b>Keep (retention exposure):</b> paying customers raising it. This is revenue we could lose.</li>
      <li><b>Win (pipeline exposure):</b> trials and prospects raising it. This is revenue we could win.</li>
    </ul>
    <div class="scroll"><table class="mtbl"><tbody>{value_rows}</tbody></table></div>
    <ul>
      <li><b>Not a forecast.</b> There are no win or churn probabilities in it. It is the revenue attached to the people who raised the request.</li>
      <li><b>Not added across requests.</b> One company can raise several requests and counts in each, so the list's values overlap. The Value captured card counts each company once across every request marked Released.</li>
      <li><b>Separate from the ranking.</b> Value does not change the friction score, so the ranking stays explainable.</li>
      <li><b>Not valued:</b> churned accounts and accounts with no known account type.</li>
      <li><b>Coming:</b> real per-company ARR and seat counts from Omni and HubSpot will replace these averages.</li>
    </ul>
  </section>

  <section class="card pad">
    <h2>Guardrails</h2>
    <ul>
      <li><b>Minimum evidence.</b> A request needs at least {minc} companies to be ranked. Below that it is listed as Emerging, so one loud note can't take a top slot.</li>
      <li><b>Stage views are smaller slices.</b> When you filter the Overview by customer stage, a request needs at least {mins} companies in that stage to appear.</li>
      <li><b>The ingredients are always visible.</b> Companies, intensity mix and the weekly trend sit next to every score, so any rank can be questioned in one glance.</li>
      <li><b>Weights live in a config file,</b> not in code, so they can be tuned openly. Changing them moves the ranking, so changes should be rare and announced.</li>
    </ul>
  </section>

  <section class="card pad">
    <h2>What is deliberately not in the score</h2>
    <ul>
      <li><b>Trend.</b> Rising or fading is shown separately, so the ranking doesn't reshuffle every week.</li>
      <li><b>Type.</b> Defects, gaps, confusion, pricing, integration and adoption rank together, since friction is friction to a customer. The Requests page filters by type and tool.</li>
      <li><b>Praise and motivations.</b> These are tracked apart and never compete with friction.</li>
    </ul>
  </section>

  <section class="card pad">
    <h2>Reading the columns</h2>
    <dl class="defs">
      <dt>Companies</dt><dd>Distinct companies that raised the request in the reported weeks.</dd>
      <dt>3-week move</dt><dd>Where the request ranked three reports ago. ▲ means it climbed, ▼ means it fell, Held means the same rank, New means it wasn't ranked then. It counts reports, not calendar weeks, because some weeks have no report.</dd>
      <dt>Intensity</dt><dd>The mix of notes by severity. Notes, not companies, so one company with several notes shows several. It does not change the score directly.</dd>
      <dt>Where friction clusters</dt><dd>The sum of scores for every request in a product area. It shows where pain concentrates, not how many requests exist.</dd>
      <dt>Climbing fastest</dt><dd>The three requests that gained the most places over the last three reports.</dd>
    </dl>
  </section>

  <section class="card pad">
    <h2>Types and statuses</h2>
    <p>Hover any Type or Status chip in the app to see these.</p>
    <dl class="defs">{defs_html}</dl>
  </section>

  <section class="card pad">
    <h2>Customer stage</h2>
    <p>The Trials, New, Existing and Coaches views re-rank requests using only notes from that stage. In this demo, stage is a stand-in worked out from the
    report's segment column:</p>
    <ul>
      <li><b>Coaches:</b> coach or partner segment.</li>
      <li><b>Trials:</b> trial segment or trial lifecycle.</li>
      <li><b>New:</b> newcomer segment or archetype.</li>
      <li><b>Existing:</b> paying, churned, or an established archetype such as Solid Operator, Power User, Ghost or Struggler.</li>
    </ul>
    <p>Notes that fit none of these have no stage and appear only under All. The real version should use the planned HubSpot customer segmentation instead of this stand-in.
    The New and Coaches views are small ({cov["stage_notes"].get("new", 0)} and {cov["stage_notes"].get("coach", 0)} notes), so read them with care.</p>
  </section>

  <section class="card pad">
    <h2>Status and the loop</h2>
    <dl class="defs">
      <dt>Hypothesis</dt><dd>Automatic. The request appears in customer feedback, and that pattern is the starting hypothesis every solution is built on. A new solution also starts here.</dd>
      <dt>Prioritized</dt><dd>At least one solution has been put in the plan: its stage is Prioritized, Being built, Released or Announced.</dd>
      <dt>Shipped</dt><dd>At least one solution has been released.</dd>
      <dt>Announced</dt><dd>At least one solution has been announced to the customers who raised it, for example through the What's New newsletter.</dd>
    </dl>
    <p>A request is the problem and it stays on record. Each fix is a solution with its own stage, and one request can have several in flight at once.
    Add a solution at any time: it starts as a hypothesis, so the request stays deprioritized until a solution is moved into the plan.
    Release dates show as markers on the weekly chart.</p>
    <p>Stages are set by hand for now, on each solution on the request's page. In this demo, the starting values are examples and changes are saved only in your browser.</p>
  </section>

  <section class="card pad">
    <h2>Where the data comes from</h2>
    <p>This build covers <b>{notes}</b> customer notes across {nweeks} weekly reports (the weeks in between had no report), drawn from three live sources: Gong calls, Intercom conversations and Productboard notes.
    Each note is read by a model that summarises it, matches it to a request and judges its intensity. Those judgments are auditable but not guaranteed, so the room should be able to question them.
    {unl} notes didn't fit any request yet and aren't ranked. Nine more sources are planned and appear on the Sources page.</p>
    <p>Company and contact names in this demo are fictional.</p>
  </section>

  <section class="card pad">
    <h2>Known limits</h2>
    <ul>
      <li><b>No seat counts yet.</b> The account weights are a stand-in. The plan is to weight account size once, by seat count, instead of stacking account value on top of it, so the account factor above is expected to change.</li>
      <li><b>Coverage is partial.</b> Core-workflow feedback is under-represented until more sources connect, and no weighting fixes a population that isn't there.</li>
      <li><b>Trial calls are thin.</b> Some trial and prospect conversations don't make it into the notes.</li>
      <li><b>Stage is approximate</b> in this demo, as described above.</li>
    </ul>
  </section>
</div>"""


def shipped_view(ctx: dict) -> str:
    return ("""
<div class="hero"><div><div class="eyebrow">Fixes that came from customer feedback</div><h1>Shipped</h1></div>
  <div class="herofilters">""" + range_dropdown() + """</div></div>
<section class="card"><div class="scroll"><div class="tbl" id="ship-body"></div></div></section>
<p class="fine">Every solution that has shipped, newest first, with whether it has been announced to the customers who raised it.
Companies is how many raised the request, so the same companies can appear on more than one row. Change stages on the request's own page.</p>""")


def sources_view(ctx: dict, reports: list[dict]) -> str:
    cards = ""
    for s in ctx["sources"]:
        live = s.get("status") == "live"
        via = s.get("via")
        detail = s.get("detail") or ("Direct connection" if via == "direct" else f"via {via}" if via else "")
        cards += (f'<div class="card pad src"><div class="srchead"><b>{esc(s["name"])}</b>'
                  f'{chip("Live", "#E3F2E8", "#1F5E39") if live else chip("Pending", "#f1f3f3", "#626f72")}</div>'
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
  <div class="mark">90</div><h1>Scout</h1>
  <p>Concept demo. Enter the password to continue.</p>
  <input id="pw-input" type="password" autocomplete="off" placeholder="Password" autofocus>
  <button type="submit">Enter</button><p id="pw-error">Wrong password.</p>
</form></div>"""
    css = """
#pw-gate{position:fixed;inset:0;z-index:100;background:#f7f7f6;display:flex;align-items:center;justify-content:center;padding:20px}
#pw-form{background:#fff;border:1px solid #dde3e4;border-radius:12px;box-shadow:0 10px 20px rgba(0,0,0,.08);padding:34px 30px;max-width:340px;width:100%;text-align:center}
#pw-form .mark{font-weight:800;font-size:30px;margin-bottom:6px}
#pw-form h1{font-size:20px;margin:0 0 6px}
#pw-form p{font-size:13px;color:#626f72;margin:0 0 16px}
#pw-input{width:100%;padding:11px 12px;border:1px solid #c6cecf;border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;margin-bottom:12px}
#pw-input:focus{outline:2px solid #0b7f95;outline-offset:1px}
#pw-form button{width:100%;padding:11px;border:0;border-radius:8px;background:#0b7f95;color:#fff;font:600 14px Poppins,system-ui,sans-serif;cursor:pointer}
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


KLIM_FACES = """
@font-face{font-family:'KT Soehne';src:url('assets/fonts/klim-test/test-soehne-vf-roman.woff2') format('woff2');font-weight:100 1000;font-style:normal;font-display:swap}
@font-face{font-family:'KT Soehne Mono';src:url('assets/fonts/klim-test/test-soehne-mono-vf-roman.woff2') format('woff2');font-weight:100 1000;font-style:normal;font-display:swap}
"""

CSS = """
:root{--ink:#1c2628;--muted:rgba(28,38,40,.66);--line:#dde3e4;--slate:#c6cecf;--mist:#f1f3f3;--ice:#f8f7f4;--page:#f5f3f0;--blue:#0b7f95;--blue-ink:#096c7f;--green:#2E7D4F;--red:#A12B2B;--amber:#C98A1B}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{background:var(--page)}
body{margin:0;background:var(--page);color:var(--ink);font:400 14px/1.5 Poppins,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
:where(body,body *){letter-spacing:.01em}
a{color:#096c7f}a:hover{color:#075a69}
a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
h1,h2,h3{margin:0;text-wrap:balance}
h1{font-size:34px;line-height:1.2;font-weight:500;margin-top:8px}
h2{font-size:18px;line-height:1.5;font-weight:500}
.eyebrow{font-size:12px;font-weight:500;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.sub{font-size:13px;color:var(--muted)}
.fine{font-size:12px;color:var(--muted);margin:10px 0 0}
.page{max-width:1360px;margin:0 auto;padding:0 32px}
header.top-bar{background:transparent;color:var(--ink)}
header.top-bar .page{display:flex;flex-wrap:wrap;align-items:center;gap:36px;min-height:76px}
.brand{display:flex;align-items:center;gap:16px}
.brand img{height:26px;width:auto;display:block;filter:brightness(0)}
.brand .sep{width:1px;height:28px;background:var(--slate)}
.brand .nm2{font-size:26px;font-weight:500;letter-spacing:-.01em;line-height:1;color:var(--ink)}
nav.tabs{display:flex;gap:28px;flex-wrap:wrap;flex-grow:1}
nav.tabs a{color:var(--muted);padding:6px 0;text-decoration:none;font-size:14px;font-weight:400}
nav.tabs a.on{color:var(--ink);font-weight:500}
nav.tabs a:hover{color:var(--ink)}
.upd{display:inline-flex;align-items:center;gap:8px;font-size:13px;font-weight:500;color:#fff;background:var(--ink);border-radius:999px;padding:8px 16px}
.upd i{width:8px;height:8px;border-radius:4px;background:#5BC184}
main.page{padding-top:40px;padding-bottom:64px;display:flex;flex-direction:column;gap:28px}
[data-view][hidden]{display:none}
[data-view]{display:flex;flex-direction:column;gap:28px}
.card{background:#fff;border:1px solid var(--line);border-radius:16px}
.pad{padding:20px}
.hero{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:20px}
.hero.top{align-items:flex-start}.grow{min-width:0}
.fbtn{display:inline-flex;align-items:center;gap:8px;height:44px;padding:0 16px 0 18px;border-radius:999px;border:1px solid var(--line);background:#fff;color:var(--ink);font:500 14px Poppins,system-ui,sans-serif;cursor:pointer}
.fbtn .fl{color:var(--muted);font-weight:400}.fbtn:hover{border-color:var(--slate)}.fbtn:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.fdrop .menu{top:50px;min-width:170px;max-height:340px;overflow:auto}
.fdrop .menu button{white-space:nowrap}
.fdrop[data-fdrop=rtool] .menu{min-width:300px}
.filters .fdrop .menu{left:0;right:auto;top:48px}
.herodd{display:flex;flex-wrap:wrap;align-items:center;gap:8px 36px;margin-top:0}
.fbtn.big{height:auto;padding:0;border:0;background:transparent;font:500 34px/1.2 Poppins,system-ui,sans-serif;letter-spacing:.01em;gap:12px;border-radius:8px}
.fbtn.big:hover{opacity:.7;border:0}.fbtn.big svg{margin-top:4px;color:var(--muted)}
.fdrop.big .menu{top:100%;left:0;right:auto;margin-top:10px;min-width:220px;font-size:14px;letter-spacing:0}
.qicon{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;border-radius:50%;border:1px solid var(--line);color:var(--muted)}
.qicon:hover{color:var(--ink);border-color:var(--slate);background:#fff}
.herofilters{display:flex;flex-wrap:wrap;gap:12px;justify-content:flex-end}
.segs{display:flex;flex-wrap:wrap;gap:6px;background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px}
.seg{border:0;border-radius:999px;padding:8px 14px;font:500 13px Poppins,system-ui,sans-serif;cursor:pointer;min-height:36px;background:transparent;color:var(--ink)}
.seg.on{background:var(--ink);color:#fff}
.seg:not(.on):hover{background:var(--mist)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
.kpi{padding:20px}
.big{font-size:36px;font-weight:500;margin-top:6px;line-height:1.15}
.big.accent{color:var(--blue)}.of{font-size:18px;color:var(--muted);font-weight:500}
.ph{color:var(--muted);font-weight:500}
.segbar{height:8px;border-radius:4px;background:var(--mist);margin:8px 0 6px;display:flex;overflow:hidden}
.cols{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}
.main-card{flex:999 1 760px;min-width:0;overflow:hidden}
.stack{flex:999 1 680px;min-width:0;display:flex;flex-direction:column;gap:24px}
.side{flex:1 1 320px;min-width:0;display:flex;flex-direction:column;gap:24px}
.cardhead{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:18px 20px;flex-wrap:wrap}
.cardhead.tight{padding:0;margin-bottom:8px;align-items:baseline}
.cardhead a{font-size:14px;font-weight:400}
.scroll{overflow-x:auto}
.card>.scroll:first-child{border-top-left-radius:15px;border-top-right-radius:15px}
.card>.scroll:last-child{border-bottom-left-radius:15px;border-bottom-right-radius:15px}
.card>.scroll:first-child .row.head{border-top:0}
.tbl{min-width:940px}
.row{display:grid;grid-template-columns:28px minmax(200px,340px) minmax(70px,.6fr) minmax(90px,.8fr) minmax(84px,.7fr) minmax(100px,1fr) minmax(200px,1.8fr);gap:12px;align-items:center;padding:14px 16px;border-top:1px solid var(--mist);text-decoration:none;color:var(--ink)}
a.row:hover{background:var(--ice)}
.row.head{border-top:1px solid var(--line);background:var(--ice);font-size:11px;font-weight:500;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding-top:10px;padding-bottom:10px}
.row.ship{grid-template-columns:minmax(220px,2fr) minmax(160px,1.6fr) 90px 100px 160px}
.rk{font-weight:500;color:var(--muted)}
.nm{min-width:0}.nm b{display:block;font-weight:500;font-size:15px}.nm i{display:block;font-style:normal;font-size:12px;color:var(--muted)}
.cos{font-weight:500;font-size:15px}
.val b{display:block;font-weight:500;font-size:15px}.val i{display:block;font-style:normal;font-size:11px;color:var(--muted);white-space:nowrap}
.mv{font-size:13px;font-weight:500}.mv.up{color:var(--green)}.mv.down{color:var(--red)}.mv.flat{color:var(--muted)}.mv.new{color:var(--blue-ink)}
.int{display:flex;flex-direction:column;gap:4px}
.ibar{display:flex;height:6px;border-radius:3px;background:var(--mist);overflow:hidden}
.isub{font-size:11px;color:var(--muted)}.isub .churn,b.churn{color:var(--red);font-weight:500}
.chip{display:inline-flex;align-items:center;height:26px;padding:0 10px;border-radius:13px;font-size:12px;font-weight:500;white-space:nowrap}
.chip.tiny{height:22px;background:var(--ice);color:#3a4547;font-size:11px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.empty{padding:18px 20px;color:var(--muted);font-size:13px;border-top:1px solid var(--mist)}
.lrow{display:grid;grid-template-columns:110px 1fr 36px;gap:12px;align-items:center;margin-bottom:12px;font-size:13px}
.lrow b{text-align:right;font-size:14px}.lrow span:first-child{font-weight:500}
.trk{height:10px;border-radius:5px;background:var(--mist);overflow:hidden;display:block}
.trk.thin{height:8px;border-radius:4px}.trk>span{display:block;height:100%}
.arow{margin-bottom:12px}.arow>div{display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px}
.crow{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--mist);font-size:14px;text-decoration:none;color:var(--ink)}
.crow b{color:var(--green);font-weight:500;white-space:nowrap}
.clist .crow:first-child{border-top:0;padding-top:0}
.side h2{margin-bottom:4px}.side .sub{margin:0 0 14px}
.back{font-size:14px;font-weight:500;text-decoration:none}
.btns{display:flex;gap:10px;flex-wrap:wrap}
.btn{height:44px;padding:0 20px;border-radius:999px;font:500 14px Poppins,system-ui,sans-serif;cursor:pointer}
.btn.ghost{border:1px solid var(--slate);background:#fff;color:var(--ink)}.btn.solid{border:0;background:var(--blue);color:#fff}
.btn.solid:hover{background:var(--blue-ink)}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.step{display:flex;gap:12px;align-items:flex-start}.step b{display:block;font-size:15px;font-weight:500}.step span:not(.dot){font-size:13px;color:var(--muted)}
.dot{flex:none;width:32px;height:32px;border-radius:16px;display:flex;align-items:center;justify-content:center;font-weight:500;font-size:14px}
.dot.done{background:var(--blue);color:#fff}.dot.active{background:#fff;color:var(--blue);border:2px solid var(--blue)}.dot.todo{background:var(--mist);color:var(--muted)}
.signals{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:16px}
.sig{padding:18px}.sig .big{font-size:30px;margin-top:4px}
.chart{display:flex;align-items:flex-end;gap:10px;margin-top:18px;border-bottom:1px solid var(--line);padding-bottom:0}
.wk{position:relative;flex:1;min-width:0;display:flex;flex-direction:column;align-items:stretch}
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
.subhead{font-size:18px;font-weight:500}
.srcgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.src{display:flex;flex-direction:column;gap:6px}.srchead{display:flex;justify-content:space-between;align-items:center;gap:8px}
#toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--ink);color:#fff;padding:12px 18px;border-radius:10px;font-size:13px;max-width:90vw;z-index:50}
#toast[hidden]{display:none}
#tip{position:fixed;z-index:60;max-width:260px;background:var(--ink);color:#fff;font-size:12.5px;line-height:1.45;padding:9px 12px;border-radius:8px;box-shadow:0 6px 18px rgba(0,0,0,.2);pointer-events:none}
[data-tip]{cursor:help}
footer.foot{border-top:1px solid var(--line);padding-top:16px;font-size:12px;color:var(--muted);max-width:90ch}
/* weekly report content, scoped */
.rpt h1{font-size:22px;margin:0 0 14px}.rpt h2{font-size:18px;margin:26px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.rpt h3{font-size:15px;margin:20px 0 8px}.rpt p{margin:0 0 12px;max-width:76ch}
.rpt ul,.rpt ol{margin:0 0 12px;padding-left:20px;display:flex;flex-direction:column;gap:6px}
.rpt .verdict{background:var(--ice);border:1px solid var(--line);border-left:3px solid var(--blue);border-radius:8px;padding:14px 18px;margin:0 0 20px}
.rpt .verdict-k{display:block;font-size:11px;font-weight:500;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin-bottom:4px}
.rpt .verdict p{margin:0;font-size:17px;line-height:1.45}
.rpt .tbl-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:8px;margin:6px 0 16px}
.rpt table{border-collapse:collapse;width:100%;min-width:560px;font-size:13px}
.rpt th{text-align:left;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding:9px 12px;background:var(--ice);border-bottom:1px solid var(--line)}
.rpt td{padding:10px 12px;border-top:1px solid var(--mist);vertical-align:top}
.rpt td.rank span{display:inline-flex;width:22px;height:22px;border-radius:4px;background:#e7f2f4;color:#096c7f;align-items:center;justify-content:center;font-weight:500;font-size:12px}
.rpt .chip{height:22px;font-size:11px;padding:0 8px}.rpt .chip.seg{background:var(--mist);color:#3a4547}
.rpt .sent-pos{color:var(--green)}.rpt .sent-neg{color:var(--red)}.rpt .sent-neu{color:var(--muted)}
.rpt .int-churn{background:#FCE8E8;color:#A12B2B;font-weight:500}.rpt .int-strong{background:#FFF1E6;color:#9A4A12}.rpt .int-mild{background:var(--mist);color:var(--muted)}
.rpt .note{font-size:12px;color:var(--muted)}.rpt hr{border:0;border-top:1px solid var(--line);margin:22px 0}
.rpt code{font-size:.9em;background:var(--mist);padding:1px 5px;border-radius:4px}

dialog#add-src,dialog#add-sol{border:1px solid var(--line);border-radius:12px;padding:24px;width:min(480px,92vw);box-shadow:0 20px 40px rgba(0,0,0,.18);font:inherit;color:var(--ink)}
dialog#add-src::backdrop,dialog#add-sol::backdrop{background:rgba(28,38,40,.45)}
#add-src-form,#add-sol-form{display:flex;flex-direction:column;gap:14px}
#add-src-form label,#add-sol-form label{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:500}
#add-src-form .opt{font-weight:400;color:var(--muted)}
#add-sol-form input,#add-src-form input,#add-src-form select,#add-src-form textarea{padding:10px 12px;border:1px solid var(--slate);border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;color:var(--ink);background:#fff}
.dlg-btns{display:flex;justify-content:flex-end;gap:10px;margin-top:4px}

.stepnote{margin:-12px 0 0}
.statebtn{display:inline-flex;align-items:center;justify-content:space-between;gap:12px;min-width:160px;padding:0 16px 0 18px;cursor:pointer;border:1px solid currentColor;background:#f1f3f3;color:#626f72;font-weight:500}
.statebtn:hover{filter:brightness(.97)}
.statebtn:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.dots{width:44px;padding:0;font-size:22px;line-height:1}
.menuwrap{position:relative}
.menu{position:absolute;right:0;top:50px;z-index:20;min-width:200px;background:#fff;border-radius:16px;box-shadow:0 8px 24px rgba(28,38,40,.16),0 2px 6px rgba(28,38,40,.08);padding:8px;display:flex;flex-direction:column;gap:2px}
.menu button{display:flex;align-items:center;gap:10px;min-height:40px;border:0;background:none;text-align:left;padding:2px 10px;border-radius:8px;font:400 14px Poppins,system-ui,sans-serif;color:var(--ink);cursor:pointer;width:100%}
.menu button:hover:not(:disabled),.menu button:focus-visible{background:var(--mist)}
.menu button[aria-checked=true]{background:#e7f2f4;font-weight:500}
.menu button:disabled{color:var(--slate);cursor:not-allowed}
.menu .sd{width:10px;height:10px;border-radius:5px;flex:none}
.menu em{margin-left:auto;font-style:normal;color:var(--blue)}
.menu button[aria-checked=true] em::before{content:"✓"}

.cardfoot{display:flex;justify-content:center;padding:18px 20px 20px;border-top:1px solid var(--mist)}
.cardfoot .btn{display:inline-flex;align-items:center;text-decoration:none}
.nmt{display:block;margin-top:6px}.nmt .chip{font-size:11px}
.side h2+.lrow,.side h2+.arow,.side h2+.clist{margin-top:18px}
.hlinks{display:flex;gap:20px;align-items:baseline}
.doc{display:flex;flex-direction:column;gap:20px;max-width:900px}
.doc h2{margin-bottom:10px}.doc h3{font-size:14px;font-weight:500;margin:0 0 8px}
.doc p,.doc li,.doc dd{font-size:15px;line-height:1.6;max-width:72ch}
.doc p{margin:0 0 12px}.doc p:last-child{margin-bottom:0}
.doc .lead{font-size:18px;line-height:1.5}
.doc ul,.doc ol{margin:0 0 12px;padding-left:22px;display:flex;flex-direction:column;gap:8px}
.grid3{display:grid;grid-template-columns:1fr;gap:18px;margin:16px 0}
.mtbl{width:100%;border-collapse:collapse;font-size:13px}
.mtbl td{padding:8px 10px;border-top:1px solid var(--mist);vertical-align:top}
.mtbl td:first-child{font-weight:500;white-space:nowrap;width:210px}.mtbl td.num{text-align:right;font-weight:500;white-space:nowrap}
.mtbl tr:first-child td{border-top:1px solid var(--line)}
.callout{background:var(--ice);border:1px solid var(--line);border-left:3px solid var(--blue);border-radius:8px;padding:14px 18px}
.defs{display:grid;grid-template-columns:minmax(120px,170px) 1fr;gap:10px 20px;margin:0}
.defs dt{font-weight:500;font-size:14px}.defs dd{margin:0}
@media (max-width:700px){.defs{grid-template-columns:1fr;gap:2px}.defs dd{margin-bottom:10px}}

/* solutions, release markers, closed rows */
.relmark{position:absolute;left:-8px;top:0;bottom:30px;width:8px;cursor:help;background:repeating-linear-gradient(to bottom,#2E7D4F 0 5px,transparent 5px 9px) 3px 0/2px 100% no-repeat}
.solrow{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0;border-top:1px solid var(--line)}.solrow:first-of-type{border-top:0}
.solname{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1}.solname b{font-weight:500}.solname i{font-style:normal;font-size:12px;color:var(--muted)}
.solinput{font:inherit;font-weight:500;border:1px solid transparent;border-radius:8px;padding:4px 8px;margin-left:-8px;background:transparent;color:var(--ink);width:100%;box-sizing:border-box}
.solinput:hover{border-color:var(--line)}.solinput:focus{outline:0;border-color:var(--blue);background:#fff}
.reqsum .chip{font-size:13px;padding:8px 14px}
.rangebar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px}
.wk.out{opacity:.35}
.statebtn.sm{height:36px;min-width:150px;font-size:13px;padding:0 14px}.solrow .menu{top:42px}
.solitem{padding:14px 0;border-top:1px solid var(--line)}.solitem:first-child{border-top:0;padding-top:4px}
.solitem .solrow{padding:0;border-top:0}
.mstep{display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-top:12px}
.mstep span{font-size:11px;color:var(--muted);border-top:3px solid var(--line);padding-top:6px;line-height:1.35}
.mstep span.on{border-top-color:#0b7f95;color:var(--ink)}.mstep span em{display:block;font-style:normal;color:var(--muted)}
.solacts{display:flex;align-items:center;gap:8px}.solrm{border:0;background:none;color:var(--muted);font-size:20px;line-height:1;cursor:pointer;padding:4px 8px;border-radius:8px}.solrm:hover{background:var(--mist);color:var(--ink)}
.solempty{color:var(--muted);font-size:14px;padding:4px 0 2px}
.segs.sm{padding:3px}.segs.sm .seg{padding:5px 12px;min-height:30px;font-size:12px}
.brow{display:grid;grid-template-columns:120px 84px 1fr 72px;gap:12px;align-items:center;padding:9px 0;border-top:1px solid var(--line);font-size:13px}
.brow.head{border-top:0;padding-top:12px;font-size:11px;text-transform:uppercase;color:var(--muted)}
.brow b{text-align:right}.brow .cos{font-family:var(--mono)}
.soladd{margin-top:14px;padding-top:14px;border-top:1px solid var(--line)}
a.row.closed{opacity:.62}
.stc{display:flex;flex-direction:column;gap:4px;min-width:0}
.sl{display:flex;align-items:center;gap:6px;font-size:12px;min-width:0;white-space:nowrap}
.sl i{width:8px;height:8px;border-radius:4px;flex:none}.sl b{font-weight:500}
.sl span{overflow:hidden;text-overflow:ellipsis}.sl.none,.sl.more{color:var(--muted)}
/* brand refresh cues (the north-star brand style in the Ninety design system):
   cards lifted on soft shadows instead of hairlines, round icon buttons, a light mono for figures */
:root{--mono:'KT Soehne Mono','DM Mono',ui-monospace,SFMono-Regular,Menlo,monospace}
.card{border-color:transparent;box-shadow:0 1px 2px rgba(28,38,40,.04),0 2px 8px rgba(28,38,40,.04)}
.dots{border-radius:50%}
.big,.rk,.cos,.val b,.mv,.lrow b,.arow b,.crow b,.srow b,.sig .big{font-family:var(--mono);font-weight:400;font-variant-numeric:tabular-nums}
.big{letter-spacing:-.02em}
.wk span{font-family:var(--mono);font-weight:300;font-size:12px;color:var(--muted)}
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

  document.querySelectorAll('[data-brk-btn]').forEach(function(b){ b.addEventListener('click',function(){
    var c=b.closest('section'); c.querySelectorAll('[data-brk-btn]').forEach(function(x){ x.classList.toggle('on', x===b); });
    c.querySelectorAll('.brkbody').forEach(function(t){ t.hidden = t.dataset.brk!==b.dataset.brkBtn; }); }); });

  // requests filters
  var q=document.getElementById('f-q'), rtype='', rtool='';
  function filt(){
    var s=(q.value||'').toLowerCase(), t=rtype, a=rtool;
    document.querySelectorAll('.filterable a.row').forEach(function(r){
      var ok=(!s||r.dataset.name.indexOf(s)>-1)&&(!t||r.dataset.type===t)&&(!a||r.dataset.area===a);
      r.hidden=!ok;
    });
  }
  if(q){ q.addEventListener('input',filt); filt(); }

  // evidence: show all
  document.querySelectorAll('[data-more]').forEach(function(b){ b.addEventListener('click',function(){
    b.closest('[data-view]').dataset.expanded='1'; paintDetail(); }); });


  // loop state: baked-in sample values, overridden by hand and kept in this browser
  var V=window.VOC, SKEY='voc-state-v2', over={};
  try{ over=JSON.parse(localStorage.getItem(SKEY)||'{}'); }catch(e){}
  var STAGES=['hypothesis','prioritized','being_built','released','announced'];
  var ST={hypothesis:['Hypothesis','#f1f3f3','#626f72'],prioritized:['Prioritized','#FBF0DC','#7A5210'],being_built:['Being built','#e7f2f4','#096c7f'],released:['Released','#E3F2E8','#1F5E39'],announced:['Announced','#dde3e4','#3a4547']};
  function S(id){ var o=over[id]; if(o&&o.solutions) return o.solutions; var b=V.state[id]; return (b&&b.solutions)||[]; }
  function cloneS(id){ return S(id).map(function(x){ return Object.assign({},x); }); }
  function setSols(id,list){ over[id]={solutions:list};
    try{ localStorage.setItem(SKEY,JSON.stringify(over)); }catch(e){} paint(); }
  function money(n){ if(n>=1e6) return '$'+(n/1e6).toFixed(1)+'M'; if(n>=1e4) return '$'+Math.round(n/1e3)+'K';
    if(n>=1e3) return '$'+(n/1e3).toFixed(1)+'K'; return '$'+Math.round(n); }
  function fmt(iso){ return iso? new Date(iso+'T00:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric'}) : ''; }
  function mk(tag,cls,txt){ var e=document.createElement(tag); if(cls) e.className=cls; if(txt!=null) e.textContent=txt; return e; }
  function chipEl(bg,fg,txt,tip){ var c=mk('span','chip',txt); c.style.background=bg; c.style.color=fg; if(tip) c.dataset.tip=tip; return c; }
  function shipped(x){ return x.status==='released'||x.status==='announced'; }
  function nShip(l){ return l.filter(shipped).length; }
  function nAnn(l){ return l.filter(function(x){ return x.status==='announced'; }).length; }
  function eff(l){ var has=function(k){ return l.some(function(x){ return x.status===k; }); };
    if(has('being_built')) return 'being_built'; if(has('prioritized')) return 'prioritized'; return nShip(l)>0?'released':'hypothesis'; }
  function stageOf(l){ var e=eff(l); return (e==='released'&&l.every(function(x){ return x.status==='announced'; }))?'announced':e; }
  function addDays(iso,n){ var d=new Date(iso+'T00:00:00Z'); d.setUTCDate(d.getUTCDate()+n); return d.toISOString().slice(0,10); }
  function sols(id){ return S(id).map(function(x,i){ return {raw:x.name||'', name:x.name||('Solution '+(i+1)), status:x.status, released_at:x.released_at, announced_at:x.announced_at, i:i}; }); }
  var OPTS=STAGES.map(function(k){ return [k,ST[k][0],{hypothesis:'#c6cecf',prioritized:'#C98A1B',being_built:'#0b7f95',released:'#2E7D4F',announced:'#3a4547'}[k]]; });
  var DOT={}; OPTS.forEach(function(o){ DOT[o[0]]=o[2]; });
  function statusMenu(id,idx,status){
    var w=mk('div','menuwrap'); w.dataset.statusWrap=''; w.dataset.rid=id; w.dataset.i=idx;
    var b=mk('button','btn statebtn sm'); b.type='button'; b.dataset.menu=''; b.setAttribute('aria-haspopup','menu'); b.setAttribute('aria-expanded','false');
    b.setAttribute('aria-label','Status of this solution'); b.style.background=ST[status][1]; b.style.color=ST[status][2];
    var l=mk('span','sbl',ST[status][0]); l.dataset.statusLabel=''; b.appendChild(l);
    b.insertAdjacentHTML('beforeend','<svg width="12" height="8" viewBox="0 0 12 8" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M1 1.5l5 5 5-5"/></svg>');
    var m=mk('div','menu'); m.setAttribute('role','menu'); m.hidden=true;
    OPTS.forEach(function(o){ var i=mk('button'); i.type='button'; i.setAttribute('role','menuitemradio'); i.dataset.statusOpt=o[0]; i.setAttribute('aria-checked',String(o[0]===status));
      var d=mk('i','sd'); d.style.background=o[2]; i.appendChild(d); i.appendChild(document.createTextNode(o[1])); i.appendChild(mk('em')); m.appendChild(i); });
    w.appendChild(b); w.appendChild(m); return w; }
  var range='all';
  function inRange(iso){
    if(range==='all') return true; if(!iso) return false;
    var start=range==='ytd' ? V.asof.slice(0,4)+'-01-01' : addDays(V.asof,-parseInt(range,10));
    return iso>=start; }
  function relSols(id){ return sols(id).filter(function(x){ return shipped(x) && inRange(x.released_at); }); }
  function paint(){
    document.querySelectorAll('.stc').forEach(function(el){ var list=sols(el.dataset.rid); el.replaceChildren();
      if(!list.length){ el.appendChild(mk('span','sl none','No solution yet')); return; }
      list.slice(0,2).forEach(function(x){ var l=mk('span','sl'), d=mk('i'); d.style.background=DOT[x.status]; l.dataset.tip=ST[x.status][0]; l.appendChild(d);
        l.appendChild(mk('span',null,x.name)); el.appendChild(l); });
      if(list.length>2) el.appendChild(mk('span','sl more','+'+(list.length-2)+' more')); });
    document.querySelectorAll('[data-reqsum]').forEach(function(el){ var l=S(el.dataset.reqsum), k=stageOf(l), t=ST[k], parts=[];
      ['being_built','prioritized','released','announced','hypothesis'].forEach(function(q){ var n=l.filter(function(x){ return x.status===q; }).length; if(n) parts.push(n+' '+ST[q][0].toLowerCase()); });
      el.replaceChildren(chipEl(t[1],t[2],l.length?parts.join(' · '):'Hypothesis')); });
    document.querySelectorAll('a.row[href^="#req-"]').forEach(function(a){ a.classList.toggle('closed', stageOf(S(a.getAttribute('href').slice(5)))==='announced'); });
    document.querySelectorAll('[data-solutions]').forEach(function(box){
      var id=box.dataset.solutions, body=box.querySelector('.solbody'); body.replaceChildren();
      var list=sols(id);
      if(!list.length) body.appendChild(mk('p','solempty','No solution yet. This request is a hypothesis until one is proposed. Add the first one below.'));
      list.forEach(function(x){ var item=mk('div','solitem'), row=mk('div','solrow'), left=mk('div','solname');
        var inp=mk('input','solinput'); inp.type='text'; inp.value=x.raw; inp.placeholder=x.name; inp.maxLength=70;
        inp.setAttribute('aria-label','Name this solution'); inp.dataset.rid=id; inp.dataset.i=x.i; left.appendChild(inp); row.appendChild(left);
        var acts=mk('div','solacts'); acts.appendChild(statusMenu(id,x.i,x.status));
        if(x.status==='hypothesis'){ var rm=mk('button','solrm','×'); rm.type='button'; rm.dataset.rm=''; rm.dataset.rid=id; rm.dataset.i=x.i; rm.setAttribute('aria-label','Remove this solution'); acts.appendChild(rm); }
        row.appendChild(acts); item.appendChild(row);
        var ms=mk('div','mstep'), at=STAGES.indexOf(x.status);
        STAGES.forEach(function(k,j){ var sp=mk('span',j<=at?'on':'',ST[k][0]);
          var d=k==='released'?x.released_at:k==='announced'?x.announced_at:''; if(d&&j<=at) sp.appendChild(mk('em',null,fmt(d))); ms.appendChild(sp); });
        item.appendChild(ms); body.appendChild(item); }); });
    document.querySelectorAll('.chart[data-rid]').forEach(function(ch){
      ch.querySelectorAll('.relmark').forEach(function(m){ m.remove(); });
      var wks=[].slice.call(ch.querySelectorAll('.wk'));
      sols(ch.dataset.rid).forEach(function(x){ if(!x.released_at||!shipped(x)) return;
        var hit=wks.filter(function(w){ var a=w.dataset.ws; return a && x.released_at>=a && x.released_at<addDays(a,7); })[0]
          || wks.filter(function(w){ return w.dataset.ws && w.dataset.ws>x.released_at; })[0];   // no report that week: next reported week
        if(hit){ var m=mk('i','relmark'); m.dataset.tip='Released '+fmt(x.released_at)+': '+x.name; hit.appendChild(m); } }); });
    var top=V.top10, n={released:0,being_built:0,prioritized:0}, ann10=0, ship10=0;
    top.forEach(function(id){ var l=S(id), e=eff(l); if(n[e]!==undefined) n[e]++; if(nShip(l)) ship10++; if(nAnn(l)) ann10++; });
    var acted=n.released+n.being_built+n.prioritized, k;
    if((k=document.getElementById('k-acted'))) k.textContent=acted+' of 10';
    if((k=document.getElementById('k-cap'))) k.textContent=n.released+' released · '+n.being_built+' being built · '+n.prioritized+' prioritized';
    if((k=document.getElementById('k-seg'))){ var cols=[['released','#2E7D4F'],['being_built','#0b7f95'],['prioritized','#C98A1B']]; k.replaceChildren();
      cols.forEach(function(c){ var d=mk('div'); d.style.width=(n[c[0]]*10)+'%'; d.style.background=c[1]; k.appendChild(d); }); }
    var all=Object.keys(V.reqs), rel=0, told=0;
    all.forEach(function(id){ relSols(id).forEach(function(x){ rel++; if(x.status==='announced') told++; }); });
    if((k=document.getElementById('k-rel'))) k.textContent=rel;
    if((k=document.getElementById('k-relcap'))) k.textContent=told+' announced to customers';
    var seen={}, kret=0, kpipe=0;
    all.forEach(function(id){ if(!relSols(id).length) return;
      (V.cos[id]||[]).forEach(function(i){ if(seen[i]) return; seen[i]=1; var b=V.cb[i], a=V.val.avg[b]||0;
        if(V.val.ret.indexOf(b)>-1) kret+=a; else if(V.val.pipe.indexOf(b)>-1) kpipe+=a; }); });
    var nsolved=all.filter(function(id){ return relSols(id).length; }).length;
    if((k=document.getElementById('k-val'))){ k.textContent=money(kret+kpipe); k.dataset.tip='Kept '+money(kret)+' · Won '+money(kpipe); }
    if((k=document.getElementById('k-valcap'))) k.textContent='From '+nsolved+' solved request'+(nsolved===1?'':'s');
    var loop={hypothesis:top.length,prioritized:acted,shipped:ship10,announced:ann10};
    Object.keys(loop).forEach(function(key){ var row=document.querySelector('[data-loop="'+key+'"]'); if(!row) return;
      row.querySelector('b').textContent=loop[key]; row.querySelector('.trk span').style.width=(loop[key]*10)+'%'; });
    var sb=document.getElementById('ship-body');
    if(sb){ sb.replaceChildren(); var items=[];
      all.forEach(function(id){ relSols(id).forEach(function(x){ items.push({id:id,x:x}); }); });
      items.sort(function(a,b){ return (b.x.released_at||'').localeCompare(a.x.released_at||''); });
      if(!items.length){ sb.appendChild(mk('div','empty',range==='all'?'Nothing has been released yet.':'Nothing was released in this range.')); }
      else{
        var h=mk('div','row ship head'); ['Request','Solution','Companies','Released','Announced'].forEach(function(x){ h.appendChild(mk('span',null,x)); }); sb.appendChild(h);
        items.forEach(function(it){ var r=V.reqs[it.id], x=it.x, a=mk('a','row ship'); a.href='#req-'+it.id;
          var nm=mk('span','nm'); nm.appendChild(mk('b',null,r.name)); nm.appendChild(mk('i',null,r.area));
          var nt=mk('span','nmt'); nt.appendChild(chipEl(r.kbg,r.kfg,r.klabel)); nm.appendChild(nt); a.appendChild(nm);
          var sn=mk('span','nm'); sn.appendChild(mk('b',null,x.name)); a.appendChild(sn);
          a.appendChild(mk('span','cos',String(r.companies)));
          a.appendChild(mk('span',null,x.released_at?fmt(x.released_at):'—'));
          var lp=mk('span'); lp.appendChild(x.status==='announced'?chipEl('#E3F2E8','#1F5E39','Announced'+(x.announced_at?' '+fmt(x.announced_at):'')):chipEl('#FBF0DC','#7A5210','Not announced yet')); a.appendChild(lp);
          sb.appendChild(a); });
      }
    }
    paintDetail();
  }
  var RNG_LABEL={'30':'the last 30 days','60':'the last 60 days','90':'the last 90 days','ytd':'this year so far'};
  function rangeStart(){ return range==='all'?null : range==='ytd'? V.asof.slice(0,4)+'-01-01' : addDays(V.asof,-parseInt(range,10)); }
  function brkTable(body,head,labels,N,A){ body.replaceChildren();
    var h=mk('div','brow head'); [head,'Companies','','Est. ARR'].forEach(function(t){ h.appendChild(mk('span',null,t)); }); body.appendChild(h);
    var mx=Math.max.apply(null,A.concat([0]))||1;
    labels.forEach(function(lab,i){ var r=mk('div','brow'); r.appendChild(mk('span',null,lab)); r.appendChild(mk('span','cos',String(N[i])));
      var t=mk('span','trk thin'), f=mk('span'); f.style.width=(A[i]/mx*100)+'%'; f.style.background='#0b7f95'; t.appendChild(f); r.appendChild(t);
      r.appendChild(mk('b',null,N[i]?money(A[i]):'—')); body.appendChild(r); }); }
  function paintDetail(){
    var view=document.querySelector('[data-view]:not([hidden])'); if(!view||view.id.indexOf('v-req-')!==0) return;
    var start=rangeStart(), expanded=view.dataset.expanded==='1', F=function(n){ return view.querySelector('[data-f="'+n+'"]'); };
    var qs=[].slice.call(view.querySelectorAll('.quote')), vis=[];
    qs.forEach(function(q){ if(!start||addDays(q.dataset.ws,6)>=start) vis.push(q); else q.hidden=true; });
    vis.forEach(function(q,i){ q.hidden=!expanded&&i>=6; });
    var cid={}, wk={}, src={}, stg={trial:{},new:{},existing:{},coach:{}}, ic={churn:0,strong:0,mild:0};
    vis.forEach(function(q){ var d=q.dataset; cid[d.cid]=1; wk[d.ws]=1; if(d.src) src[d.src]=(src[d.src]||0)+1; if(stg[d.stg]) stg[d.stg][d.cid]=1; if(ic[d.int]!==undefined) ic[d.int]++; });
    var ids=Object.keys(cid), ret=0, pipe=0, nret=0, npipe=0, raw=[], rawSum=0;
    var RA=V.ra[view.id.slice(6)]||{};
    ids.forEach(function(c){ var b=RA[c], a=V.val.avg[b]||0, isR=V.val.ret.indexOf(b)>-1, isP=V.val.pipe.indexOf(b)>-1; if(!isR&&!isP) return;
      if(isR){ ret+=a; nret++; } else { pipe+=a; npipe++; }
      var lv=V.lvl[c], r=a*V.sz[lv][1]; raw.push([lv,r]); rawSum+=r; });
    var seats=ids.reduce(function(t,c){ return t+V.sz[V.lvl[c]][2]; },0);
    var k=rawSum?(ret+pipe)/rawSum:0, szN=V.sz.map(function(){return 0;}), szA=szN.slice(), spN=V.sp.map(function(){return 0;}), spA=spN.slice();
    raw.forEach(function(x){ szN[x[0]]++; szA[x[0]]+=x[1]*k; var j=0; while(j<V.sp.length-1&&x[1]>=V.sp[j][2]) j++; spN[j]++; spA[j]+=x[1]*k; });
    var el;
    if((el=F('companies'))) el.textContent=ids.length;
    if((el=F('seats'))) el.textContent=seats.toLocaleString('en-US');
    if((el=F('weeks'))) el.textContent=Object.keys(wk).length;
    if((el=F('weeksof'))) el.textContent=V.weeks.filter(function(w){ return !start||addDays(w,6)>=start; }).length;
    if((el=F('ret'))) el.textContent=money(ret); if((el=F('retn'))) el.textContent=nret; if((el=F('retw'))) el.textContent=nret===1?'company':'companies';
    if((el=F('pipe'))) el.textContent=money(pipe); if((el=F('pipen'))) el.textContent=npipe; if((el=F('pipew'))) el.textContent=npipe===1?'company':'companies';
    if((el=F('alltime'))) el.hidden=range==='all';
    if((el=F('rangecap'))) el.textContent=range==='all'?'Showing every reported week.':'Showing '+RNG_LABEL[range]+', counted back from '+fmt(V.asof)+'. Rank and score stay all-time.';
    brkTable(view.querySelector('[data-brk="size"]'),'Size',V.sz.map(function(x){return x[0];}),szN,szA);
    brkTable(view.querySelector('[data-brk="spend"]'),'Spend',V.sp.map(function(x){return x[0];}),spN,spA);
    var hb=F('heard'); hb.replaceChildren();
    Object.keys(src).sort(function(a,b){ return src[b]-src[a] || (V.srcl[a]||a).localeCompare(V.srcl[b]||b); }).forEach(function(s2){ var r=mk('div','kv'); r.appendChild(mk('span',null,V.srcl[s2]||s2)); r.appendChild(mk('b',null,String(src[s2]))); hb.appendChild(r); });
    if(!hb.children.length) hb.appendChild(mk('div','empty','No notes in this time range.'));
    var sb=F('stages'), smax=1; sb.replaceChildren();
    Object.keys(stg).forEach(function(s2){ smax=Math.max(smax,Object.keys(stg[s2]).length); });
    Object.keys(stg).forEach(function(s2){ var n=Object.keys(stg[s2]).length, r=mk('div','srow'), t=mk('span','trk thin'), f=mk('span');
      f.style.width=(n/smax*100)+'%'; f.style.background='#0b7f95'; t.appendChild(f); r.appendChild(mk('span',null,V.stl[s2])); r.appendChild(t); r.appendChild(mk('b',null,String(n))); sb.appendChild(r); });
    var parts=[]; if(ic.churn) parts.push(ic.churn+' churn'); if(ic.strong) parts.push(ic.strong+' strong'); if(ic.mild) parts.push(ic.mild+' mild');
    if((el=F('evsum'))) el.textContent=vis.length+' notes · '+(parts.join(' · ')||'no intensity data');
    var mb=view.querySelector('[data-more]'); if(mb){ mb.hidden=expanded||vis.length<=6; mb.textContent='Show all '+vis.length+' notes'; }
    if((el=F('noquotes'))) el.hidden=vis.length>0;
    view.querySelectorAll('.chart .wk').forEach(function(w){ w.classList.toggle('out', !!start && !!w.dataset.ws && addDays(w.dataset.ws,6)<start); });
  }
  function setFilter(kind,val){
    if(kind==='stage'){ document.querySelectorAll('.stage-body').forEach(function(t){ t.hidden=t.dataset.stage!==val;
        if(t.dataset.stage===val){ var n=parseInt(t.dataset.n,10), h=document.getElementById('top-title');
          if(h) h.textContent=n===0?'Top requests':(n===1?'Top request':'Top '+n+' requests'); } }); }
    else if(kind==='rtype'||kind==='rtool'){ if(kind==='rtype') rtype=(val==='all'?'':val); else rtool=(val==='all'?'':val); filt(); }
    else { range=val; }
    document.querySelectorAll('[data-fdrop="'+kind+'"]').forEach(function(w){ w.querySelectorAll('[data-fopt]').forEach(function(o){
      var on=o.dataset.fopt===val; o.setAttribute('aria-checked',String(on)); if(on) w.querySelector('[data-fval]').textContent=o.dataset.flabel; }); });
    if(kind==='range') paint(); }
  function today(){ return new Date().toISOString().slice(0,10); }
  function applyStatus(id,i,status){
    var l=cloneS(id), x=l[i]; if(!x) return; x.status=status;
    if(status==='released'){ x.released_at=x.released_at||today(); x.announced_at=null; }
    else if(status==='announced'){ x.released_at=x.released_at||today(); x.announced_at=x.announced_at||today(); }
    else { x.released_at=null; x.announced_at=null; }
    setSols(id,l);
  }
  function closeMenus(){ document.querySelectorAll('.menu').forEach(function(m){ m.hidden=true; });
    document.querySelectorAll('[data-menu]').forEach(function(b){ b.setAttribute('aria-expanded','false'); }); }
  document.addEventListener('click',function(ev){
    var mb=ev.target.closest('[data-menu]');
    if(mb){ var m=mb.nextElementSibling, open=m.hidden; closeMenus(); m.hidden=!open; mb.setAttribute('aria-expanded',String(open)); return; }
    var so=ev.target.closest('[data-status-opt]');
    if(so){ var sw=so.closest('[data-status-wrap]'); applyStatus(sw.dataset.rid, parseInt(sw.dataset.i,10), so.dataset.statusOpt); closeMenus(); return; }
    var fo=ev.target.closest('[data-fopt]');
    if(fo){ setFilter(fo.closest('[data-fdrop]').dataset.fdrop, fo.dataset.fopt); closeMenus(); return; }
    var rm=ev.target.closest('[data-rm]');
    if(rm){ var l=cloneS(rm.dataset.rid); l.splice(parseInt(rm.dataset.i,10),1); setSols(rm.dataset.rid,l); return; }
    var as=ev.target.closest('[data-add-sol]');
    if(as){ var f=document.getElementById('add-sol-form'); f.reset(); f.elements.rid.value=as.dataset.rid; document.getElementById('add-sol').showModal(); f.elements.name.focus(); return; }
    closeMenus();
  });
  document.addEventListener('change',function(ev){ var i=ev.target.closest&&ev.target.closest('.solinput');
    if(i){ var l=cloneS(i.dataset.rid); l[parseInt(i.dataset.i,10)].name=i.value.trim(); setSols(i.dataset.rid,l); } });
  (function(){ var d=document.getElementById('add-sol'), f=document.getElementById('add-sol-form'); if(!d) return;
    document.getElementById('add-sol-cancel').addEventListener('click',function(){ d.close(); });
    f.addEventListener('submit',function(){ var id=f.elements.rid.value, l=cloneS(id);
      l.push({name:f.elements.name.value.trim(), status:'hypothesis'}); setSols(id,l); }); })();
  document.addEventListener('keydown',function(ev){ if(ev.key==='Escape') closeMenus(); });
  window.addEventListener('hashchange',paintDetail);
  paint();


  // hover definitions on chips (one floating tip, so table scroll areas can't clip it)
  var tipEl=document.getElementById('tip');
  function showTip(el){ tipEl.textContent=el.dataset.tip; tipEl.hidden=false;
    var r=el.getBoundingClientRect(), w=tipEl.offsetWidth, h=tipEl.offsetHeight;
    var x=Math.max(8,Math.min(r.left+r.width/2-w/2,window.innerWidth-w-8)), y=r.bottom+8;
    if(y+h>window.innerHeight-8) y=r.top-h-8;
    tipEl.style.left=x+'px'; tipEl.style.top=y+'px'; }
  document.addEventListener('mouseover',function(ev){ var c=ev.target.closest('[data-tip]'); if(c) showTip(c); });
  document.addEventListener('mouseout',function(ev){ if(ev.target.closest('[data-tip]')) tipEl.hidden=true; });
  window.addEventListener('scroll',function(){ tipEl.hidden=true; },true);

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
               *, gate_password: str | None = None, ranking: dict | None = None,
               definitions: dict | None = None, value: dict | None = None,
               klim_fonts: bool = False) -> str:
    if value:
        VAL["avg_arr"] = dict(value.get("avg_arr") or {})
        VAL["retention"] = list((value.get("buckets") or {}).get("retention", VAL["retention"]))
        VAL["pipeline"] = list((value.get("buckets") or {}).get("pipeline", VAL["pipeline"]))
    DEFS["types"] = dict((definitions or {}).get("types") or {})
    DEFS["statuses"] = dict((definitions or {}).get("statuses") or {})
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
        ("methodology", methodology_view(ctx, ranking or {})),
        *((f"req-{r['id']}", detail_view(ctx, r)) for r in ctx["everyone"]),
    )
    body = "".join(f'<section data-view id="v-{esc(vid)}" hidden>{content}</section>' for vid, content in views)
    gate_markup, gate_css, gate_script = gate_parts(gate_password) if gate_password else ("", "", "")
    import json as _json
    voc_json = _json.dumps({
        "defs": DEFS,
        "val": {"avg": VAL["avg_arr"], "ret": VAL["retention"], "pipe": VAL["pipeline"]},
        "cb": ctx["agg"].get("company_buckets", []),
        "cos": {r["id"]: r.get("company_ids", []) for r in ctx["everyone"]},
        "asof": (date.fromisoformat(cov["latest_week_start"]) + timedelta(days=6)).isoformat() if cov.get("latest_week_start") else today.isoformat(),
        "top10": [r["id"] for r in ctx["top10"]],
        "ra": {r["id"]: r.get("company_accts", {}) for r in ctx["everyone"]},
        "lvl": [demo_size_level(i) for i in range(len(ctx["agg"].get("company_buckets", [])))],
        "sz": [[lab, w, SEAT_MID[i]] for i, (lab, _p, w) in enumerate(SIZE_LEVELS)],
        "sp": [[lab, lo, hi] for lab, lo, hi in SPEND_BANDS],
        "weeks": [week_start_iso(w) for w in cov.get("weeks", [])],
        "srcl": SOURCE_LABEL,
        "stl": {k: STAGE_LABEL[k] for k in ("trial", "new", "existing", "coach")},
        "state": {r["id"]: {"solutions": [{k: v for k, v in x.items() if k in ("name", "status", "released_at", "announced_at")}
                                          for x in ctx["st"](r["id"]).get("solutions", [])]}
                  for r in ctx["everyone"]},
        "reqs": {r["id"]: {"name": r["name"], "area": r["area_name"], "companies": r["companies"],
                           "ret": est_value(r.get("account_mix", {}))["retention"],
                           "pipe": est_value(r.get("account_mix", {}))["pipeline"],
                           "klabel": KIND_LABEL.get(r["kind"], r["kind"]),
                           "kbg": TYPE_STYLE.get(r["kind"], ("#f1f3f3", "#3a4547"))[0],
                           "kfg": TYPE_STYLE.get(r["kind"], ("#f1f3f3", "#3a4547"))[1]} for r in ctx["everyone"]},
    }).replace("</", "<\\/")
    css_all = CSS + gate_css
    if klim_fonts:   # Söhne leads the stack; Poppins and DM Mono supply the glyphs the test files lack ($ % : ·)
        css_all = css_all.replace("Poppins,", "'KT Soehne',Poppins,") + KLIM_FACES
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in
                  (("overview", "Overview"), ("requests", "Requests"), ("shipped", "Shipped"), ("sources", "Sources"),
                   ("methodology", "Methodology")))
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scout</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&family=DM+Mono:wght@300;400&display=swap" rel="stylesheet">
<style>{css_all}</style>
</head><body{' class="pw-locked"' if gate_password else ''}>
{gate_markup}
<div id="app">
<header class="top-bar"><div class="page">
  <div class="brand"><img src="assets/ninety-logo.svg" alt="Ninety" height="26"><span class="sep" aria-hidden="true"></span><span class="nm2">Scout</span></div>
  <nav class="tabs" aria-label="Sections">{nav}</nav>
  <span class="upd" title="{esc(upd_tip)}"><i aria-hidden="true"></i>{esc(upd)}</span>
</div></header>
<dialog id="add-sol" aria-labelledby="add-sol-title">
  <form method="dialog" id="add-sol-form">
    <h2 id="add-sol-title">Add a solution</h2>
    <p class="sub">A request can have several solutions at once. The new one starts as a hypothesis, so it stays deprioritized until you move it into the plan.</p>
    <input type="hidden" name="rid">
    <label>What is the fix<input name="name" required maxlength="70" placeholder="e.g. Guided setup, second pass"></label>
    <div class="dlg-btns"><button type="button" class="btn ghost" id="add-sol-cancel">Cancel</button>
      <button type="submit" class="btn solid">Add solution</button></div>
  </form>
</dialog>
<main class="page">{body}
</main>
</div>
<div id="toast" role="status" hidden></div>
<div id="tip" role="tooltip" hidden></div>
<script>window.VOC={voc_json};</script>
<script>{JS}</script>
{f'<script>{gate_script}</script>' if gate_password else ''}
</body></html>
"""
