"""Command-line interface. Run via `python sayings.py <command> ...`."""

import argparse
import json
import random
import sys
import webbrowser
from pathlib import Path

from . import CONFIDENCES, FORMS, STATUSES, consult as consult_mod, db, records, report, review


# Default output places sit in this project folder, like sayings.db and tags.txt, so a command run from
# another folder doesn't scatter files there. Paths you pass (--out, --out-dir, a review file) are used as given.
EXPORT = db.ROOT / "export"


def _print_import_result(res):
    if res["errors"]:
        print("Import aborted; nothing was added. Fix these and re-run:")
        for e in res["errors"]:
            print("  -", e)
        return 1
    statuses = sorted({s for (s,) in res.get("statuses", [])}) or ["?"]
    print(f"Added {len(res['added'])} saying(s) as {'/'.join(statuses)}: "
          + ", ".join(f"#{i}" for i in res["added"]))
    for new, old, score in res["duplicates"]:
        print(f"  ⚠ #{new} looks like a near-duplicate of #{old} (similarity {score})")
    if "candidate" in statuses:
        print("Next: python sayings.py review export")
    return 0


def _import(conn, raws):
    res = records.import_records(conn, raws)
    if res["added"]:
        res["statuses"] = conn.execute(
            f"SELECT DISTINCT status FROM sayings WHERE id IN ({','.join('?' * len(res['added']))})",
            res["added"]).fetchall()
    return _print_import_result(res)


def cmd_import(conn, a):
    return _import(conn, records.load_file(a.file))


def cmd_add(conn, a):
    raw = {
        "text": a.text, "form": a.form, "attribution": a.by,
        "attribution_confidence": a.confidence, "documented_in": a.documented_in,
        "lens": a.lens, "impact_score": a.impact, "impact_rationale": a.rationale,
        "variants": a.variant, "subject_tags": a.subject, "situation_tags": a.situation,
        "counter_sayings": a.counter,
    }
    return _import(conn, [raw])


def _edit_cost(conn, sid, before):
    """What changing this saying's text or lens strands: (cached pair scores, axis ratings, watcher calls to redo)."""
    import math
    from . import meaning
    fp = meaning.fingerprint(before)
    pairs = conn.execute(
        "SELECT COUNT(*) FROM relatedness_cache WHERE (a_id=? AND a_hash=?) OR (b_id=? AND b_hash=?)",
        (sid, fp, sid, fp)).fetchone()[0]
    ratings = conn.execute("SELECT COUNT(*) FROM axis_scores WHERE saying_id=? AND saying_hash=?",
                           (sid, fp)).fetchone()[0]
    calls = math.ceil(pairs / meaning.PAIRS_PER_REQUEST) + (1 if ratings else 0)
    return pairs, ratings, calls


def _show_value(v):
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "(none)"
    return "(none)" if v is None else str(v)


def cmd_edit(conn, a):
    changes = {k: v for k, v in (
        ("text", a.text), ("form", a.form), ("attribution", a.by), ("attribution_confidence", a.confidence),
        ("documented_in", a.documented_in), ("lens", a.lens), ("impact_score", a.impact),
        ("impact_rationale", a.rationale)) if v is not None}
    for flag, off, field in ((a.variant, a.no_variants, "variants"), (a.subject, a.no_subjects, "subject_tags"),
                             (a.situation, False, "situation_tags")):
        if flag and off:
            raise ValueError(f"{field}: give new values or the --no- option, not both")
        if flag or off:
            changes[field] = flag

    before, after, changed, errors = records.plan_edit(conn, a.id, changes)
    if before is None:
        print(f"No saying #{a.id}.")
        return 1
    link, unlink = [], []
    for refs, found in ((a.add_counter, link), (a.remove_counter, unlink)):
        for ref in refs:
            other = records._resolve_ref(conn, ref)
            if other is None:
                errors.append(f"counter saying {ref!r} not found")
            elif other == a.id:
                errors.append("a saying can't be its own counter")
            else:
                found.append(other)
    current = set(before["counter_sayings"])
    link = sorted(set(link) - current)
    unlink = sorted(set(unlink) & current)
    if errors:
        print(f"#{a.id} was not changed:")
        for e in errors:
            print("  -", e)
        return 1
    if not changed and not link and not unlink:
        print(f"#{a.id}: nothing to change; it already reads that way.")
        return 0

    print(f"#{a.id}:")
    for k in changed:
        print(f"  {k}\n    was: {_show_value(before[k])}\n    now: {_show_value(after[k])}")
    for o in link:
        print(f"  counter-saying added: #{o}")
    for o in unlink:
        print(f"  counter-saying removed: #{o}")

    rescoring = [k for k in changed if k in ("text", "lens")]
    if rescoring:
        pairs, ratings, calls = _edit_cost(conn, a.id, before)
        if pairs or ratings:
            print(f"Changing the {' and '.join(rescoring)} strands {pairs} cached pair score(s) and {ratings} axis "
                  f"rating(s): about {calls} watcher call(s) to score again (sphere score, sphere rate-axes).")
            if not a.yes:
                print("Nothing was changed. Add --yes to make the edit.")
                return 1
    records.apply_edit(conn, a.id, after)
    for o in link:
        records.link_counters(conn, a.id, o)
    for o in unlink:
        records.unlink_counters(conn, a.id, o)
    conn.commit()
    print("Saved.")
    if "text" in changed:
        for other, _, score in records.near_duplicates(conn, after["text"], exclude_id=a.id):
            print(f"  ⚠ it now looks like a near-duplicate of #{other} (similarity {score})")
    if changed:
        print("Pages already written keep the old version until redrawn (sphere render RUN).")
    return 0


def cmd_set_status(conn, a):
    missing = records.set_status(conn, a.ids, a.status, a.note)
    done = [i for i in a.ids if i not in missing]
    if done:
        print(f"Set {len(done)} saying(s) to {a.status}: " + ", ".join(f"#{i}" for i in done))
    for i in missing:
        print(f"  - no saying #{i}")
    return 1 if missing else 0


def cmd_settings(conn, a):
    if a.key is None:
        print(f"default_status = {records.default_status(conn)}  (status for new imports)")
        for k, v in conn.execute("SELECT key, value FROM settings WHERE key != 'default_status' ORDER BY key"):
            print(f"{k} = {v}")
        return
    if a.key != "default_status":
        print("Known settings: default_status")
        return 1
    if a.value is None:
        print(f"default_status = {records.default_status(conn)}")
        return
    if a.value not in STATUSES:
        print(f"default_status must be one of {STATUSES}")
        return 1
    db.set_setting(conn, "default_status", a.value)
    print(f"New imports will now be '{a.value}'.")


def cmd_sphere(conn, a):
    from . import render, sphere
    if a.action == "list":
        rows = conn.execute("SELECT id, stage, seed, sample, sample_how, stats, created_at FROM layout_runs ORDER BY id").fetchall()
        if not rows:
            print("No layout runs yet. Try: python sayings.py sphere run --n 15")
        for r in rows:
            st = json.loads(r["stats"])
            print(f"#{r['id']}  {r['created_at']}  stage={r['stage']}  n={len(json.loads(r['sample']))}  "
                  f"seed={r['seed']}  ({r['sample_how']})  relatedness~angle={st.get('relatedness_vs_angle')}")
        return
    if a.action == "render":
        if a.run is None:
            print("Give a run id: python sayings.py sphere render 3")
            return 1
        out = render.write_page(conn, a.run, a.out or EXPORT / f"sphere-{a.run}.html")
        print(f"Wrote {out}")
        return _maybe_open(out, a.open)

    if a.action == "score":
        return _sphere_score(conn, a)
    if a.action == "rate-axes":
        return _sphere_rate_axes(conn, a)
    if a.action == "compare":
        return _sphere_compare(conn, a)

    # run
    seed, ids, how = _sphere_sample(conn, a)
    if a.stage == "meaning" and not _cost_ok(conn, ids, a):
        return 1
    ax = _axes_for(conn, ids, a)
    if ax is False:
        return 1
    print(f"Laying out {len(ids)} sayings (stage {a.stage}, seed {seed})...")
    run_id = _layout(conn, a, ids, a.stage, seed, how, axes=ax)
    out = render.write_page(conn, run_id, a.out or EXPORT / f"sphere-{run_id}.html")
    print(f"Wrote {out}")
    return _maybe_open(out, a.open)


def _parse_ids(conn, text):
    """--ids "3,5,12" -> [3, 5, 12], checked here so a typo fails with a clear message, not deep in a layout."""
    parts = [x.strip().lstrip("#") for x in text.split(",") if x.strip()]
    bad = [x for x in parts if not x.isdigit()]
    if bad:
        raise ValueError(f"--ids takes saying ids separated by commas, e.g. --ids 3,5,12 (not {', '.join(map(repr, bad))})")
    ids = sorted({int(x) for x in parts})
    known = {r[0] for r in conn.execute(f"SELECT id FROM sayings WHERE id IN ({','.join('?' * len(ids))})", ids)}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise ValueError(f"no saying with id {', '.join(f'#{i}' for i in unknown)} (see: python sayings.py search --status all)")
    return ids


def _sphere_sample(conn, a):
    from . import sphere
    seed = a.seed if a.seed is not None else random.randrange(1_000_000)
    if a.ids:
        return seed, _parse_ids(conn, a.ids), "ids"
    if getattr(a, "all", False):
        ids = [r[0] for r in conn.execute("SELECT id FROM sayings WHERE status='accepted' ORDER BY id")]
        return seed, ids, "all accepted"
    ids = sphere.choose_sample(conn, a.n, seed, a.include_candidates)
    return seed, ids, f"random {a.n}" + (" incl. candidates" if a.include_candidates else "")


LEAVE_FOR_OTHERS = 50   # watcher calls a bulk run here must leave for other apps today


def _cost_ok(conn, ids, a):
    """Claude calls go through claude_watcher, whose 200 calls a day (one at a time) are shared with
    other apps; ask for --yes before a run that needs more than a handful of them."""
    from . import meaning
    if a.scorer != "claude":
        return True
    new = meaning.uncached_count(conn, ids)
    calls = -(-new // meaning.PAIRS_PER_REQUEST)
    if calls > meaning.CALLS_WITHOUT_ASKING:
        from . import watcher
        u = watcher.usage() if meaning.TRANSPORT == "watcher" else None
        if u and calls > u.get("remaining", 0) - LEAVE_FOR_OTHERS:
            print(f"That needs about {calls} Claude calls, but the watcher has {u.get('remaining')} left today "
                  f"({u.get('used')} of {u.get('limit')} used), and {LEAVE_FOR_OTHERS} are kept for other apps. "
                  f"Try a smaller --n, or again after the UTC day turns over.")
            return False
    if calls > meaning.CALLS_WITHOUT_ASKING and not a.yes:
        print(f"That needs {new} new pair scores, about {calls} Claude calls. They go through claude_watcher, which "
              f"allows 200 calls a day shared with Network Meaning and runs one at a time, so this would hold it "
              f"for a while. Re-run with --yes at a quiet time, use a smaller --n, or --scorer words (offline).")
        return False
    return True


def _axes_for(conn, ids, a):
    """With --axes: the meaning axes, rated for these sayings (asking Claude for what isn't cached).
    None without --axes or if the ratings can't be had (the layout then has no axes, with a note);
    False if the user must confirm first (too many calls)."""
    if not getattr(a, "axes", False):
        return None
    from . import axes as axes_mod, meaning, watcher
    ax = axes_mod.load(a.axes_file)
    calls = axes_mod.calls_needed(conn, ids, ax)
    if calls > meaning.CALLS_WITHOUT_ASKING:
        u = watcher.usage()
        if u and calls > u.get("remaining", 0) - LEAVE_FOR_OTHERS:
            print(f"Rating the axes needs about {calls} Claude calls; the watcher has {u.get('remaining')} left today "
                  f"and {LEAVE_FOR_OTHERS} are kept for other apps.")
            return False
        if not a.yes:
            print(f"Rating the axes needs about {calls} Claude calls through claude_watcher. Re-run with --yes, "
                  f"or rate a smaller sample first.")
            return False
    try:
        ratings = axes_mod.scores(conn, ids, ax)
    except axes_mod.AxesUnavailable as e:
        print(f"Note: axis ratings unavailable ({e}); laying out without meaning axes.")
        return None
    return axes_mod.for_layout(ax, ratings)


def _sphere_rate_axes(conn, a):
    from . import axes as axes_mod
    seed, ids, how = _sphere_sample(conn, a)
    ax = axes_mod.load(a.axes_file)
    need = axes_mod.missing(conn, ids, ax)
    print(f"{len(ids)} sayings ({how}) on {len(ax)} axes: {len(need)} still to rate "
          f"({-(-len(need) // axes_mod.SAYINGS_PER_CALL)} call(s)).")
    if not need:
        return 0
    a.axes = True
    if _axes_for(conn, ids, a) in (None, False):
        return 1
    print("Done; the ratings are cached.")


def _layout(conn, a, ids, stage, seed, how, related=None, info=None, axes=None):
    from . import sphere
    if stage == "meaning" and related is None:
        related, info = sphere.stage_relatedness(conn, ids, "meaning", scorer=a.scorer)
    run_id = sphere.run_layout(conn, ids, stage=stage, seed=seed, sample_how=how, related=related, stage_info=info,
                               pull=a.pull, push_counters=a.push_counters, form_weight=a.form_weight,
                               restarts=a.restarts, snap=not a.no_snap, axes=axes, axis_pull=a.axis_pull)
    run = sphere.load_run(conn, run_id)
    st = run["stats"]
    from .render import stage_label
    print(f"Run #{run_id} saved ({stage_label(run)}).")
    print(f"  related pairs sit {st['related_mean_angle']}° apart on average, unrelated {st['unrelated_mean_angle']}°"
          f" (correlation {st['relatedness_vs_angle']})")
    print(f"  closest pair {st['min_angle']}° apart" + (f"; snapping moved points up to {st['max_snap_shift']}°" if 'max_snap_shift' in st else ""))
    if st["counter_angles"]:
        print(f"  counter-sayings apart: {', '.join(f'{x}°' for x in st['counter_angles'])} (180° = opposite sides)")
    _print_axis_stats(st)
    return run_id


def _print_axis_stats(st):
    if st.get("axes"):
        print("  meaning axes (mean angle from the pole a saying leans to / from the opposite pole):")
        for k, v in st["axes"].items():
            print(f"    {k:<10} {v['sayings']:>3} sayings  {v['to_own_pole']:>5}° / {v['to_opposite_pole']}°")


def _sphere_score(conn, a):
    from . import meaning
    seed, ids, how = _sphere_sample(conn, a)
    new = meaning.uncached_count(conn, ids)
    print(f"{len(ids)} sayings ({how}): {len(ids) * (len(ids) - 1) // 2} pairs, {new} not yet scored by {meaning.MODEL}.")
    if not new:
        return 0
    if not _cost_ok(conn, ids, a):
        return 1   # refused (too many calls, or too few left today): not a success
    try:
        meaning.claude_scores(conn, ids)
    except meaning.ScorerUnavailable as e:
        print(f"Couldn't score with Claude: {e}")
        return 1
    print("Done; these scores are cached for offline layouts.")


def _sphere_compare(conn, a):
    from . import meaning, render, sphere
    if a.run is not None:
        base = sphere.load_run(conn, a.run)
        if base is None:
            print(f"No run #{a.run}.")
            return 1
        ids, seed, how = base["sample"], base["seed"], base["sample_how"]
    else:
        seed, ids, how = _sphere_sample(conn, a)
        base = None
    if not _cost_ok(conn, ids, a):
        return 1
    ax = _axes_for(conn, ids, a)
    if ax is False:
        return 1
    m_scores, m_info = meaning.meaning_relatedness(conn, ids, scorer=a.scorer)
    t_scores = sphere.tag_relatedness(conn, ids, form_weight=a.form_weight)
    runs = {}
    if base is not None:
        runs[base["stage"]] = base["id"]
        if base["stage"] == "meaning" and base["params"].get("scorer") != m_info["scorer"]:
            print(f"Note: run #{base['id']} used the '{base['params'].get('scorer')}' scorer; this comparison uses '{m_info['scorer']}'.")
    print(f"Comparing tags and meaning on {len(ids)} sayings (seed {seed})...")
    if "tags" not in runs:
        runs["tags"] = _layout(conn, a, ids, "tags", seed, how, axes=ax)
    if "meaning" not in runs:
        runs["meaning"] = _layout(conn, a, ids, "meaning", seed, how, related=m_scores, info=m_info, axes=ax)
    rep = meaning.compare(t_scores, m_scores, ids)
    cid = conn.execute("INSERT INTO comparisons (tags_run, meaning_run, report) VALUES (?,?,?)",
                       (runs["tags"], runs["meaning"], json.dumps(rep))).lastrowid
    conn.commit()
    out_dir = Path(a.out).parent if a.out else EXPORT
    md = out_dir / f"compare-{cid}.md"
    md.parent.mkdir(parents=True, exist_ok=True)
    md.write_text(render.compare_markdown(conn, cid), encoding="utf-8")
    page = render.write_compare_page(conn, cid, a.out or out_dir / f"compare-{cid}.html")
    text = lambda i: records.get(conn, i)["text"]
    print(f"Comparison #{cid}: agreement {rep['agreement']} over {rep['pairs']} pairs.")
    print(f"  hidden connections (close in meaning, no shared tags): {len(rep['hidden'])}")
    for h in rep["hidden"][:5]:
        print(f'    "{text(h["a"])[:50]}"  <->  "{text(h["b"])[:50]}"')
    print(f"  possible mis-tags (tagged alike, far apart in meaning): {len(rep['mistag'])}")
    for h in rep["mistag"][:5]:
        print(f'    "{text(h["a"])[:50]}"  <->  "{text(h["b"])[:50]}"')
    if m_info["scorer"] == "words":
        print(f"  ⚠ {render.WORDS_WARNING}")
    print(f"Wrote {md} and {page}")
    return _maybe_open(page, a.open)


def _maybe_open(path, do_open):
    if do_open:
        webbrowser.open(Path(path).resolve().as_uri())
    return 0


def cmd_review(conn, a):
    if a.action == "export":
        n = review.export_candidates(conn, a.file, status=a.status)
        print(f"Wrote {n} saying(s) to {a.file}. Fill in the Decision lines, then:")
        print(f"  python sayings.py review apply {a.file}")
    else:
        applied, problems = review.apply_decisions(conn, a.file)
        print(f"Accepted {applied['accepted']}, rejected {applied['rejected']}.")
        for p in problems:
            print("  -", p)
        return 1 if problems else 0


def cmd_search(conn, a):
    found = records.search(conn, a.text, a.tag, a.form, a.by, a.status)
    if not found:
        print("No matches.")
    for s in found:
        print(report.format_saying(s, verbose=a.verbose) + "\n")
    print(f"{len(found)} result(s).")


def cmd_show(conn, a):
    s = records.get(conn, a.id)
    if not s:
        print(f"No saying #{a.id}.")
        return 1
    print(report.format_saying(s, verbose=True))


def _consult_sphere(conn, a, matcher):
    """consult --sphere: lay the situation's best sayings out on a sphere around it."""
    from . import meaning, render, sphere
    groups, tensions, matched = consult_mod.consult(conn, a.situation, a.n, matcher)
    found = [s for _, ss in groups for s in ss]
    if not found:
        print("No accepted sayings matched. Try different words, or --smart.")
        return 0
    top = max(s["relevance"] for s in found) or 1.0
    relevance = {s["id"]: round(s["relevance"] / top, 3) for s in found}
    # Counter-sayings of the matches come too, so what argues against the advice is on the globe.
    pulled_in = sorted({o for s in found for o in records.counters_of(conn, s["id"])
                        if o not in relevance and records.get(conn, o)["status"] == "accepted"})
    ids = sorted(relevance) + pulled_in
    if len(ids) < 4:
        print(f"Only {len(ids)} saying(s) matched; a sphere needs at least 4. Try --n higher, other words, or --smart.")
        return 1
    seed = a.seed if a.seed is not None else random.randrange(1_000_000)
    stage, related, info = a.stage, None, None
    ax = _axes_for(conn, ids, a)
    if ax is False:
        return 1
    if stage == "meaning":
        a.scorer = "claude"
        if not _cost_ok(conn, ids, a):
            return 1
        try:
            related, info = meaning.meaning_relatedness(conn, ids, scorer="claude", fallback=False)
        except meaning.ScorerUnavailable as e:
            print(f"Note: meaning scores unavailable ({e}); arranging by shared tags instead.")
            stage = "tags"
    print(f"Laying out {len(ids)} sayings around your situation "
          f"({len(relevance)} matched, {len(pulled_in)} counter-sayings pulled in; arranged by {stage}; seed {seed})...")
    run_id = sphere.run_layout(conn, ids, stage=stage, seed=seed, related=related, stage_info=info,
                               sample_how=f"consult: {a.situation[:80]}",
                               center={"text": a.situation, "relevance": relevance, "matched": matched,
                                       "pulled_in": pulled_in}, axes=ax, axis_pull=a.axis_pull)
    st = sphere.load_run(conn, run_id)["stats"]
    print(f"Run #{run_id} saved. The most relevant third sit {st['top_third_mean_angle']}° from your situation on "
          f"average (all sayings: {st['mean_angle_from_situation']}°; correlation of relevance with distance "
          f"{st['relevance_vs_distance']}).")
    if st["counter_angles"]:
        print(f"  counter-sayings apart: {', '.join(f'{x}°' for x in st['counter_angles'])} (180° = opposite sides)")
    _print_axis_stats(st)
    out = render.write_page(conn, run_id, a.out or EXPORT / f"sphere-{run_id}.html")
    print(f"Wrote {out}")
    return _maybe_open(out, a.open)


def cmd_consult(conn, a):
    matcher = consult_mod.load_matcher("compendium.llm_matcher:match" if a.smart else a.matcher)
    if a.sphere:
        return _consult_sphere(conn, a, matcher)
    groups, tensions, matched = consult_mod.consult(conn, a.situation, a.limit, matcher)
    if not groups:
        print("No accepted sayings matched. Try different words, or see `python sayings.py tags`.")
        if not conn.execute("SELECT 1 FROM sayings WHERE status='accepted'").fetchone():
            print("(No sayings are accepted yet. Review the candidates first.)")
        return 0
    print(f"Situation tags detected: {', '.join(matched) or '(none; matched on wording)'}\n")
    for name, sayings in groups:
        print(f"== {name.replace('_', ' ')} ==")
        for s in sayings:
            print(report.format_saying(s) + "\n")
    if tensions:
        print("== Tensions (sayings that pull opposite ways) ==")
        for x, y, both in tensions:
            print(f'  #{x["id"]} "{x["text"]}"\n    vs\n  #{y["id"]} "{y["text"]}"')
            if not both:
                print("    (counter-saying pulled in from outside the top results)")
            print()


def cmd_export(conn, a):
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if a.format in ("md", "both"):
        n = report.export_markdown(conn, out / "compendium.md", a.status)
        print(f"Wrote {n} saying(s) to {out / 'compendium.md'}")
    if a.format in ("json", "both"):
        n = report.export_json(conn, out / "compendium.json", a.status)
        print(f"Wrote {n} saying(s) to {out / 'compendium.json'}")


def cmd_stats(conn, a):
    st = report.stats(conn, a.status)
    sections = [("By status (all records)", "status"), (f"By form ({a.status})", "form"),
                (f"By attribution confidence ({a.status})", "confidence"), (f"By tag ({a.status})", "tag")]
    for title, key in sections:
        print(title)
        for name, n in st[key] or [("(none)", 0)]:
            print(f"  {n:>4}  {name}")
        print()
    if st["unused_tags"]:
        print("Tags in the vocabulary not yet used: " + ", ".join(t for (t,) in st["unused_tags"]))


def cmd_tags(conn, a):
    for kind in ("situation", "subject"):
        print(f"[{kind}]")
        for r in conn.execute("SELECT name, aliases FROM tags WHERE kind=? ORDER BY name", (kind,)):
            print(f"  {r['name']}")
        print()
    print("Edit tags.txt to change the vocabulary; it is re-read on every command.")


def cmd_dedupe(conn, a):
    pairs = records.all_near_duplicates(conn, a.threshold)
    if not pairs:
        print("No near-duplicates found.")
    for x, y, score in pairs:
        tx = conn.execute("SELECT text FROM sayings WHERE id=?", (x,)).fetchone()["text"]
        ty = conn.execute("SELECT text FROM sayings WHERE id=?", (y,)).fetchone()["text"]
        print(f'{score:.2f}  #{x} "{tx}"\n      #{y} "{ty}"\n')


def sphere_defaults(key):
    from .sphere import DEFAULTS
    return DEFAULTS[key]


def build_parser():
    p = argparse.ArgumentParser(prog="sayings.py", description="Sayings Compendium Engine")
    p.add_argument("--db", default=str(db.DEFAULT_DB), help="SQLite file (default: sayings.db)")
    p.add_argument("--vocab", default=str(db.DEFAULT_VOCAB), help="tag vocabulary (default: tags.txt)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("import", help="import a JSON or CSV batch (status from the default_status setting)")
    s.add_argument("file")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("add", help="add one saying (status from the default_status setting)")
    s.add_argument("--text", required=True)
    s.add_argument("--form", required=True, choices=FORMS)
    s.add_argument("--by", help="attribution (omit if anonymous)")
    s.add_argument("--confidence", required=True, choices=CONFIDENCES)
    s.add_argument("--documented-in", required=True, help="where the saying is documented")
    s.add_argument("--lens", required=True)
    s.add_argument("--impact", required=True, type=int)
    s.add_argument("--rationale", required=True)
    s.add_argument("--variant", action="append", default=[])
    s.add_argument("--subject", action="append", default=[], help="subject tag (repeatable)")
    s.add_argument("--situation", action="append", default=[], help="situation tag (repeatable)")
    s.add_argument("--counter", action="append", default=[], help="counter saying id or exact text")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("edit", help="correct a saying that is already in (give only what changes)",
                       description="Correct one saying. Give only the fields that change; the id, status and "
                                   "counter links stay. A change to the text or lens strands that saying's cached "
                                   "Claude scores, so it is shown with its cost and made only with --yes.")
    s.add_argument("id", type=int)
    s.add_argument("--text")
    s.add_argument("--lens")
    s.add_argument("--form", choices=FORMS)
    s.add_argument("--by", help='attribution ("" to clear it, for an anonymous saying)')
    s.add_argument("--confidence", choices=CONFIDENCES)
    s.add_argument("--documented-in")
    s.add_argument("--impact", type=int)
    s.add_argument("--rationale")
    s.add_argument("--variant", action="append", default=[], help="replaces all variants (repeatable)")
    s.add_argument("--no-variants", action="store_true", help="remove all variants")
    s.add_argument("--subject", action="append", default=[], help="replaces all subject tags (repeatable)")
    s.add_argument("--no-subjects", action="store_true", help="remove all subject tags")
    s.add_argument("--situation", action="append", default=[], help="replaces all situation tags (repeatable)")
    s.add_argument("--add-counter", action="append", default=[], help="link a counter saying (id or exact text)")
    s.add_argument("--remove-counter", action="append", default=[], help="unlink a counter saying (id or exact text)")
    s.add_argument("--yes", action="store_true", help="make an edit that strands cached Claude scores")
    s.set_defaults(func=cmd_edit)

    s = sub.add_parser("review", help="export candidates for review, or apply decisions")
    s.add_argument("action", choices=("export", "apply"))
    s.add_argument("file", nargs="?", default=str(db.ROOT / "review.md"))
    s.add_argument("--status", default="candidate", choices=STATUSES,
                   help="which records to export (default: candidate)")
    s.set_defaults(func=cmd_review)

    s = sub.add_parser("search", help="search by text, tag, form, attribution")
    s.add_argument("text", nargs="?")
    s.add_argument("--tag")
    s.add_argument("--form", choices=FORMS)
    s.add_argument("--by", help="attribution contains")
    s.add_argument("--status", default="accepted", choices=STATUSES + ("all",))
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("show", help="show one saying in full")
    s.add_argument("id", type=int)
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("consult", help="get relevant sayings for a situation")
    s.add_argument("situation")
    s.add_argument("--limit", type=int, default=12)
    s.add_argument("--smart", action="store_true",
                   help="let Claude pick the tags, via claude_watcher (one call; falls back to keywords)")
    s.add_argument("--matcher", help="module:function to replace the keyword matcher")
    s.add_argument("--sphere", action="store_true",
                   help="lay the best sayings out on a sphere around your situation and write a page")
    s.add_argument("-n", "--n", type=int, default=15, help="with --sphere: how many matching sayings (default 15)")
    s.add_argument("--stage", default="meaning", choices=("meaning", "tags"),
                   help="with --sphere: arrange the sayings among themselves by meaning (default, via the watcher) or tags")
    s.add_argument("--seed", type=int, help="with --sphere: random seed")
    s.add_argument("--yes", action="store_true", help="with --sphere: allow more than 10 watcher calls")
    s.add_argument("--out", help="with --sphere: HTML file to write")
    s.add_argument("--open", action="store_true", help="with --sphere: open the page in your browser")
    s.add_argument("--axes", action="store_true", help="with --sphere: add the meaning axes from axes.txt")
    s.add_argument("--axes-file", default=str(Path(__file__).resolve().parent.parent / "axes.txt"))
    s.add_argument("--axis-pull", type=float, default=1.0,
                   help="with --sphere: pull toward axis poles (default 1.0, gentler than the pull to the situation)")
    s.set_defaults(func=cmd_consult)

    s = sub.add_parser("export", help="export the compendium to markdown and/or JSON")
    s.add_argument("--format", choices=("md", "json", "both"), default="both")
    s.add_argument("--out-dir", default=str(EXPORT))
    s.add_argument("--status", default="accepted", choices=STATUSES + ("all",))
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("stats", help="counts by form, tag, confidence")
    s.add_argument("--status", default="accepted", choices=STATUSES + ("all",))
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("tags", help="list the tag vocabulary")
    s.set_defaults(func=cmd_tags)

    s = sub.add_parser("set-status", help="accept, reject, or un-accept sayings by id")
    s.add_argument("status", choices=STATUSES)
    s.add_argument("ids", nargs="+", type=int)
    s.add_argument("--note", help="optional review note")
    s.set_defaults(func=cmd_set_status)

    s = sub.add_parser("settings", help="show or change settings (default_status)")
    s.add_argument("key", nargs="?")
    s.add_argument("value", nargs="?")
    s.set_defaults(func=cmd_settings)

    s = sub.add_parser("sphere", help="lay sayings out on a sphere and draw it (see docs/sphere-layout-spec.md)")
    s.add_argument("action", nargs="?", default="run", choices=("run", "list", "render", "compare", "score", "rate-axes"))
    s.add_argument("run", nargs="?", type=int, help="run id (for render, or compare to reuse a run's sample)")
    s.add_argument("-n", "--n", type=int, default=15, help="how many sayings to place (default 15)")
    s.add_argument("--ids", help="comma-separated saying ids instead of a random sample")
    s.add_argument("--all", action="store_true", help="use every accepted saying (score, compare)")
    s.add_argument("--seed", type=int, help="random seed (default: new each time; printed so you can repeat it)")
    s.add_argument("--stage", default="tags", choices=("tags", "meaning"),
                   help="relatedness: shared tags (stage one) or meaning (stage two)")
    s.add_argument("--scorer", default="claude", choices=("claude", "words"),
                   help="meaning scorer: Claude (cached; falls back to words if unavailable) or offline word overlap")
    s.add_argument("--yes", action="store_true",
                   help="go ahead even if scoring needs more than 10 Claude calls (the watcher's daily limit is shared)")
    s.add_argument("--pull", type=float, default=sphere_defaults("pull"),
                   help="how strongly related sayings attract (higher = tighter clusters, less even)")
    s.add_argument("--push-counters", type=float, default=sphere_defaults("push_counters"),
                   help="how strongly counter-sayings are pushed to opposite sides")
    s.add_argument("--form-weight", type=float, default=sphere_defaults("form_weight"),
                   help="0-1: share of relatedness from having the same form")
    s.add_argument("--restarts", type=int, default=sphere_defaults("restarts"), help="random starts; best is kept")
    s.add_argument("--no-snap", action="store_true", help="don't snap to the 1,002-point lattice")
    s.add_argument("--axes", action="store_true",
                   help="add the meaning axes from axes.txt: thesis/antithesis rods, sayings pulled to the poles they embody")
    s.add_argument("--axes-file", default=str(Path(__file__).resolve().parent.parent / "axes.txt"),
                   help="axes file (default axes.txt)")
    s.add_argument("--axis-pull", type=float, default=1.5, help="how strongly sayings are pulled to their axis poles")
    s.add_argument("--include-candidates", action="store_true", help="sample from candidates too")
    s.add_argument("--out", help="HTML file to write (default export/sphere-<run>.html)")
    s.add_argument("--open", action="store_true", help="open the page in your browser")
    s.set_defaults(func=cmd_sphere)

    s = sub.add_parser("dedupe", help="list near-duplicate pairs")
    s.add_argument("--threshold", type=float, default=0.6)
    s.set_defaults(func=cmd_dedupe)
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        conn, orphans = db.connect(args.db, args.vocab)
    except (ValueError, FileNotFoundError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    for t in orphans:
        print(f"Note: tag {t} was removed from the vocabulary but is still in use.", file=sys.stderr)
    try:
        return args.func(conn, args) or 0
    except (ValueError, FileNotFoundError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
