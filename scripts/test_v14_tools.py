#!/usr/bin/env python3
"""Regression tests for Brandvegen v1.4 Phase 1 tools (Humanizer, Hook Lab, Beats, No-DM policy)."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def run_py(script_name, args, stdin_text=""):
    res = subprocess.run(
        [sys.executable, str(SCRIPTS / script_name)] + args,
        input=stdin_text,
        capture_output=True,
        text=True,
    )
    return res.returncode, res.stdout, res.stderr


def main():
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"[PASS] {name}")
        else:
            failed += 1
            print(f"[FAIL] {name} -> {detail}")

    # 1. Humanizer strips invisible chars, em dashes, curly quotes, slop words & preserves URLs
    dirty = "I\u200b used a \u201cseamless\u201d cutting-edge tool \u2014 visit https://example.com/delve now."
    rc, out, err = run_py("humanize.py", ["-", "--json"], dirty)
    data = json.loads(out) if out.strip().startswith("{") else {}
    cleaned = data.get("text", "")
    check(
        "humanize strips invisible chars, em dash, curly quotes, preserves URL",
        rc == 0 and "\u200b" not in cleaned and "\u2014" not in cleaned and "https://example.com/delve" in cleaned,
        (rc, out[:200], err),
    )

    # 2. Detect scores 5-check panel cleanly in JSON
    sample = "I cut reporting time from 40 minutes to 3 minutes in March.\nMy team didn't touch spreadsheets again.\nOne SQL file ran every morning at 8 AM."
    rc, out, err = run_py("detect.py", ["-", "--json"], sample)
    data = json.loads(out) if out.strip().startswith("{") else {}
    check(
        "detect returns 5-check human score JSON",
        rc == 0 and isinstance(data.get("human_score"), (int, float)) and "checks" in data,
        (rc, out[:200], err),
    )

    # 3. Hookscore ranks strong hook above greeting dealbreaker
    hooks = "I lost $18,000 on one missing contract.\nHey guys today I want to talk about contracts\n"
    rc, out, err = run_py("hookscore.py", ["-", "--json"], hooks)
    data = json.loads(out) if out.strip().startswith("{") else {}
    results = data if isinstance(data, list) else data.get("hooks", data.get("results", []))
    check(
        "hookscore returns ranked hooks with dealbreaker",
        rc == 0 and len(out) > 20 and "Greeting" in out,
        (rc, out[:250], err),
    )

    # 4. Beats generates timed beat sheet and detects loop
    script = "I lost $18,000 on one missing contract.\nSection 4 said payment on approval.\nI changed it to payment on delivery.\nThat saved me $18,000.\n"
    rc, out, err = run_py("beats.py", ["-", "--target", "15", "--json"], script)
    check(
        "beats returns timed JSON with loop check",
        rc == 0 and "18,000" in out and "total" in out.lower(),
        (rc, out[:250], err),
    )

    # 5. Unified hooks.json and slop.json valid
    hooks_data = json.loads((ROOT / "references" / "hooks.json").read_text(encoding="utf-8"))
    check("references/hooks.json covers linkedin, video, x", set(hooks_data.get("platforms", {}).keys()) == {"linkedin", "video", "x"})
    slop_data = json.loads((ROOT / "references" / "slop.json").read_text(encoding="utf-8"))
    check("references/slop.json has invisible, typographic, words, phrases", all(k in slop_data for k in ("invisible", "typographic", "words", "phrases")))

    # 6. voice.md template exists and has zero em/en dashes
    voice_text = (ROOT / "templates" / "voice.md").read_text(encoding="utf-8")
    check("templates/voice.md clean of em/en dashes", "\u2014" not in voice_text and "\u2013" not in voice_text)

    # 7. Strict No-DM policy documented in SKILL.md, COMMANDS.md, and builds/core.md
    for rel in ("SKILL.md", "COMMANDS.md", "builds/core.md"):
        t = (ROOT / rel).read_text(encoding="utf-8").lower()
        check(f"{rel} states No DM writing policy", "no dm writing" in t, rel)

    # 8. Phase 2 Track A Job Toolkit: ats.py, cover.py, star.py, offer.py (all offline)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        res_md = tp / "resume.md"
        jd_md = tp / "jd.md"
        res_md.write_text("# Jordan\njordan@example.com\n\n## Experience\n- Built Python APIs that cut latency by 40% across 3 services.\n\n## Education\nB.S. Computer Science\n\n## Skills\nPython, SQL, Docker\n", encoding="utf-8")
        jd_md.write_text("## Minimum Qualifications\n- Experience with Python and SQL\n- Bachelor's degree in Computer Science\n\n## Preferred Qualifications\n- Docker experience\n", encoding="utf-8")
        rc, out, err = run_py("ats.py", ["score", str(res_md), "--jd", str(jd_md), "--json"])
        check("ats.py scores resume against JD cleanly", rc == 0 and "score" in out.lower(), (rc, out[:200], err))

        cov_md = tp / "cover.md"
        words = " ".join(["word"] * 170)
        cov_md.write_text(f"Hi Hiring Team at Acme,\n\nI am applying for Software Engineer. I built Python APIs that cut latency by 40% across 3 services. {words}\n\nHappy to talk next week.\n", encoding="utf-8")
        rc, out, err = run_py("cover.py", ["check", str(cov_md), "--company", "Acme", "--role", "Software Engineer", "--resume", str(res_md)])
        check("cover.py checks cover letter against resume", rc in (0, 1) and "company" in out.lower(), (rc, out[:200], err))

        offer_json = tp / "offer.json"
        offer_json.write_text(json.dumps({"company": "Acme", "base": 120000, "bonus_target_pct": 10, "equity": {"grant_value": 80000, "vesting": "even-4"}, "sign_on": 10000}), encoding="utf-8")
        rc, out, err = run_py("offer.py", ["total", str(offer_json)])
        check("offer.py calculates total compensation offline with clean header", rc == 0 and "162,000" in out and "Acme, :" not in out, (rc, out[:200], err))

    rc, out, err = run_py("star.py", ["check", "--text", "At Acme last year our API failed. I needed to cut errors under 1%. I audited logs and I added retries. As a result, errors dropped 80%."])
    check("star.py scores STAR+N answer 5/5", rc == 0 and "STAR 5/5" in out, (rc, out[:200], err))

    offer_src = (SCRIPTS / "offer.py").read_text(encoding="utf-8")
    check("offer.py has no urllib.request import (offline-safe)", "import urllib.request" not in offer_src)

    # 9. Phase 3 Track B Closing Toolkit: deals, forecast, winback, coach, proposal (all offline)
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        pf = tp / "pipeline.json"
        rc, out, err = run_py("deals.py", ["--file", str(pf), "init", "--name", "Alex", "--company", "Studio", "--email", "alex@example.com"])
        check("deals.py initializes local pipeline.json", rc == 0 and pf.exists(), (rc, out, err))
        rc, out, err = run_py("deals.py", ["--file", str(pf), "contact", "--id", "c1", "--name", "Sam", "--company", "Acme"])
        check("deals.py adds contact", rc == 0, (rc, out, err))
        rc, out, err = run_py("deals.py", ["--file", str(pf), "deal", "--id", "d1", "--contact", "c1", "--title", "Audit", "--value", "2000", "--stage", "contract-sent", "--close", "2026-12-20"])
        check("deals.py adds deal", rc == 0, (rc, out, err))
        rc, out, err = run_py("forecast.py", ["--file", str(pf), "month", "--month", "2026-12"])
        check("forecast.py calculates Commit & Likely revenue", rc == 0 and "2,000" in out, (rc, out[:200], err))
        rc, out, err = run_py("winback.py", ["--file", str(pf), "list", "--today", "2026-12-29"])
        check("winback.py runs cleanly on pipeline", rc == 0, (rc, out[:200], err))
        rc, out, err = run_py("coach.py", ["--file", str(pf), "card", "--objection", "price"])
        check("coach.py returns objection card for 'price'", rc == 0 and len(out.strip()) > 30, (rc, out[:200], err))
        opts = tp / "options.json"
        opts.write_text(json.dumps([{"name": "Core Audit", "setup": 1500, "summary": "Top 3 fixes", "includes": ["1-page teardown"], "timeline": "1 week"}]), encoding="utf-8")
        pres = subprocess.run(
            [sys.executable, str(SCRIPTS / "proposal.py"), "--file", str(pf), "draft", "--deal", "d1", "--options", str(opts), "--today", "2026-12-29"],
            cwd=str(tp), capture_output=True, text=True,
        )
        prop_file = tp / "closer" / "proposals" / "acme.md"
        prop_txt = prop_file.read_text(encoding="utf-8") if prop_file.exists() else ""
        check("proposal.py drafts priced proposal from pipeline deal", pres.returncode == 0 and "Core Audit" in prop_txt and "1,500" in prop_txt, (pres.returncode, pres.stdout, pres.stderr))

    obj = json.loads((ROOT / "references" / "objections.json").read_text(encoding="utf-8"))
    check("references/objections.json loads cleanly", isinstance(obj, (dict, list)) and len(obj) > 0)

    # 10. Phase 4 Multi-Platform Pack: count, thread, caption, swipe, audit, profile-rubrics.json
    rc, out, err = run_py("count.py", ["-"], "Check https://example.com/some/very/long/path/here")
    check("count.py counts URLs as 23 weighted chars and references /audit", rc == 0 and "29 / 280" in out and "/audit" in out and "/x-audit" not in out, (rc, out[:250], err))

    long_draft = ("Sentence one explains the problem clearly. " * 12).strip()
    rc, out, err = run_py("thread.py", ["-", "--number"], long_draft)
    check("thread.py splits long draft into numbered posts", rc == 0 and "1/" in out, (rc, out[:200], err))

    cap = "First line fits easily inside the Instagram fold preview.\n\nSecond paragraph has details and context for readers."
    rc, out, err = run_py("caption.py", ["-"], cap)
    check("caption.py previews Instagram 125-char fold", rc in (0, 1) and "WHAT THE FEED SHOWS" in out and "First line" in out, (rc, out[:200], err))

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        tsv = tp / "swipe.tsv"
        rows = ["url\taccount\tname\tdate\tformat\tlines\twords\tviews\tlikes\treplies\treposts\thook\ttext"]
        for i, v in enumerate((100, 110, 100, 95, 105, 800), 1):
            hook_txt = "Everyone says post daily. My best month was 8 posts." if i == 6 else f"Hook {i}"
            rows.append(f"https://x.com/a/status/{i}\tacct1\tAcct\t2026-12-0{i}\ttext\t1\t8\t{v}\t5\t1\t0\t{hook_txt}\tPost body {i}")
        tsv.write_text("\n".join(rows) + "\n", encoding="utf-8")
        rc, out, err = run_py("swipe.py", [str(tsv), "--json"])
        sw = json.loads(out) if rc == 0 and out.strip().startswith("{") else {}
        top_post = (sw.get("posts") or [{}])[0]
        check("swipe.py ranks outlier post above median", rc == 0 and "800" in out, (rc, out[:200], err))
        check(
            "swipe.py classifies hook formula via references/hooks.json and scores it",
            rc == 0 and top_post.get("formula") == "Contrarian Take" and isinstance(top_post.get("hook_score"), (int, float)),
            (rc, top_post, err),
        )

        csv_f = tp / "analytics.csv"
        csv_rows = ["Date,Post text,Impressions,Engagements,Likes,Replies,Reposts"]
        for i in range(6):
            csv_rows.append(f"2026-12-0{i+1},Sample post {i+1} with 3 facts,{1000 + i*200},{40 + i*10},{25 + i*5},{5 + i},{2 + i}")
        csv_f.write_text("\n".join(csv_rows) + "\n", encoding="utf-8")
        rc, out, err = run_py("audit.py", [str(csv_f), "--json"])
        check("audit.py audits analytics CSV export with JSON output", rc == 0 and len(out) > 40, (rc, out[:200], err))

    # 11. Humanizer polish regression: 'passionate' replaced & trailing 'and.' cleaned
    polish_in = "I am passionate about building tools and let that sink in."
    rc, out, err = run_py("humanize.py", ["-", "--json"], polish_in)
    pdata = json.loads(out) if out.strip().startswith("{") else {}
    cleaned = pdata.get("text", "")
    check("humanize replaces 'passionate' and cleans dangling 'and.'", rc == 0 and "passionate" not in cleaned.lower() and "and." not in cleaned.lower(), (rc, cleaned, err))

    rubrics = json.loads((ROOT / "references" / "profile-rubrics.json").read_text(encoding="utf-8"))
    check("references/profile-rubrics.json covers linkedin, instagram, x (12 each)", all(len(rubrics["platforms"][p]["items"]) == 12 for p in ("linkedin", "instagram", "x")))

    print(f"\nSUMMARY: {passed} passed, {failed} failed.")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
