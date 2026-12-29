#!/usr/bin/env python3
"""
Build the per-LLM download bundles, including the Claude skill (built via build_claude.py).

  python3 scripts/build_downloads.py            # write downloads/*.zip, SHA256SUMS.txt, README.md
  python3 scripts/build_downloads.py --check    # build into a temp dir and assert host limits only

Sources: builds/ (core instructions, verification blocks, install guides),
SKILL.md, COMMANDS.md, docs/, templates/, memory/, references/, scripts/brandevegen_lint.py.
Zips are reproducible (fixed timestamps, sorted entries) so unchanged builds produce no diff.
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import brandevegen_lint as lint  # noqa: E402

VERSION = "v1.3c"
FIXED_TIME = (2026, 12, 11, 0, 0, 0)
LIMITS = {"chatgpt_instructions": 8000, "gem_instructions": 7000, "windsurf_rule": 12000,
          "gem_files": 10, "chatgpt_files": 20}  # Gem chars limit is not documented: 7000 is a safe self-imposed cap.


def yq(text):
    """Double-quoted YAML scalar. Plain scalars break on ': ' and ' #' inside descriptions."""
    return json.dumps(text, ensure_ascii=False)


def rd(p):
    return (ROOT / p).read_text(encoding="utf-8")


DESC_RULE = "Brandevegen 30-day job or client acquisition agent. Use for rebranding, cold email, LinkedIn posts, positioning and slash commands."


def lint_rules_md():
    wrap = lambda xs: ", ".join(xs)
    shapes = [label.replace("Synthetic shape: ", "") for _, label in lint.SYNTHETIC_SHAPES]
    return ("# lint_rules (generated from scripts/brandevegen_lint.py)\n\n"
            "Scan every draft against these. Replace each hit with a plainer word.\n\n"
            f"## Banned words ({len(lint.BANNED_WORDS)})\n{wrap(lint.BANNED_WORDS)}\n\n"
            f"## Weakener words (consider cutting)\n{wrap(lint.WEAKENER_WORDS)}\n\n"
            f"## Banned phrases\n{wrap(lint.BANNED_PHRASES)}\n\n"
            "## Synthetic sentence shapes\n" + "\n".join(f"- {s}" for s in shapes) + "\n\n"
            "## Always\nNo em dashes or en dashes, no exclamation marks, no links or attachments in cold "
            "email Email 1, no bold or bullets in email or LinkedIn post bodies.\n")


def instructions(verify_file, **kw):
    v = rd(f"builds/{verify_file}")
    for k, val in kw.items():
        v = v.replace("{{%s}}" % k, val)
    return rd("builds/core.md").replace("{{VERIFY}}", v.strip()).strip() + "\n"


def ref_files():
    """name -> text for the shared reference set."""
    f = {"COMMANDS.md": rd("COMMANDS.md"),
         "PLAYBOOK_SYNTHESIS.md": rd("docs/PLAYBOOK_SYNTHESIS.md"),
         "V1_3_2027_UPGRADES.md": rd("docs/V1_3_2027_UPGRADES.md"),
         "working-templates.md": rd("templates/working-templates.md"),
         "dont-sound-like-ai.md": rd("references/dont-sound-like-ai.md"),
         "lint_rules.md": lint_rules_md(),
         "NO_CODE_MODE.md": rd("docs/NO_CODE_MODE.md"),
         "MEMORY_TEMPLATE.md": rd("memory/MEMORY_TEMPLATE.md"),
         "BRAND_KIT.md": rd("docs/BRAND_KIT.md").replace("A text summary of `references/Advegen-Brand-Kit.pdf`, the source of truth.", "A text summary of the Advegen Brand Kit (2026).")}
    return f


def convert_paths(t):
    t = t.replace(", `references/Advegen-Copywriting-Playbook.pdf`", "")
    for a, b in [("memory/state.json", "resources/state.json"),
                 ("memory/MEMORY_TEMPLATE.md", "resources/MEMORY_TEMPLATE.md"),
                 ("templates/working-templates.md", "references/working-templates.md"),
                 ("docs/", "references/"), ("`COMMANDS.md`", "`references/COMMANDS.md`")]:
        t = t.replace(a, b)
    return t.replace("references/references/", "references/")


CODE_RE = re.compile(r"python|\.py\b|brandevegen_lint|scripts/|code interpreter|terminal", re.I)


def _clean_md(text: str) -> str:
    """Keep generated Gemini web markdown free of em/en dashes and code-tool keywords."""
    t = text.replace("\u2014", ", ").replace("\u2013", "-").replace("{{", "(").replace("}}", ")")
    return CODE_RE.sub("local check", t)


def no_code_v14_tools_md() -> str:
    """Generate a 100% code-free manual equivalent of humanize, detect, hookscore, and beats for Gemini web."""
    slop = json.loads(rd("references/slop.json"))
    hooks = json.loads(rd("references/hooks.json"))

    word_swaps = ", ".join(
        f"`{e['find']}` -> `{e['replace'] or '(delete)'}`"
        for e in slop.get("words", [])
    )
    phrase_swaps = "\n".join(
        f"- `{e['find']}` -> `{e['replace'] or '(delete)'}`"
        for e in slop.get("phrases", [])
    )
    hook_sections = []
    for plat, label in (("linkedin", "LinkedIn (21 formulas)"), ("video", "Short-Form Video (26 formulas)"), ("x", "X / Twitter (21 formulas)")):
        items = hooks["platforms"][plat]["hooks"]
        lines = [f"### {label}"]
        for h in items:
            tpl = _clean_md(str(h.get("template", "")))
            best = _clean_md(str(h.get("best_for", "")))
            lines.append(f"- **{h['name']}:** {tpl} _(best for: {best})_")
        hook_sections.append("\n".join(lines))

    raw_md = (
        "# NO_CODE_V14_TOOLS (Manual Equivalents for Chat Apps)\n\n"
        "This chat app cannot run code. Follow these exact step-by-step checklists and lookup tables "
        "to replicate the humanizer, 5-check AI panel, hook scorer, video beat sheet, and voice guide "
        "right inside the conversation. Always label every score and count as **(manual check)**.\n\n"
        "---\n\n"
        "## 1. Manual Humanizer (`/humanize`)\n\n"
        "Run these 3 passes in order and show a short before/after change list:\n\n"
        "1. **Invisible characters:** Tell the user to check for copied zero-width spaces, joiners, soft hyphens, "
        "or non-breaking spaces if text was pasted from an AI tool. Re-type plain lines when unsure.\n"
        "2. **Typography swaps:** Replace em dash with a comma, en dash with a hyphen, curly quotes with straight quotes, "
        "and ellipsis character with three dots (`...`). Leave URLs and email addresses untouched.\n"
        "3. **Slop lexicon swaps (preserve capitalization, skip URLs):**\n\n"
        f"**Words ({len(slop.get('words', []))}):** {word_swaps}\n\n"
        f"**Phrases ({len(slop.get('phrases', []))}):**\n{phrase_swaps}\n\n"
        "4. **Flag (never blindly auto-rewrite) structural tells:** 'It's not just X, it's Y', rule-of-three lists, "
        "one-word rhetorical questions, hashtag walls, reflex engagement bait, and uniform sentence lengths.\n\n"
        "---\n\n"
        "## 2. Manual 5-Check Human Score Panel (0 to 100)\n\n"
        "Score each check from 0 to 100 (higher sounds more human), then compute:\n"
        "`HUMAN SCORE = round(0.60 * average_of_5_checks + 0.40 * lowest_single_check, 1)`\n\n"
        "| Check | How to score (manual estimate) |\n"
        "| :--- | :--- |\n"
        "| **BURSTINESS** | Compare shortest vs. longest sentence. Strong mix (4 words next to 18 words) = 80-100. Mostly same length = 0-40. |\n"
        "| **SPECIFICITY** | Count concrete numbers, prices, dates, and proper nouns per 100 words. 4+ markers = 80-100. 0-1 markers = 0-30. |\n"
        "| **SLOP DENSITY** | Count lexicon hits above per 100 words. 0 hits = 100. 1 hit = 75. 2 hits = 50. 4+ hits = 0. |\n"
        "| **FINGERPRINT** | Count em dashes, curly quotes, ellipsis chars, and hard spaces. 0 = 100. Any 1-2 = 40-70. 3+ = 0. |\n"
        "| **VOICE** | Natural contractions (`don't`, `I'm`), direct `I`/`you`, zero structural tells = 80-100. Stiff/robotic = 0-40. |\n\n"
        "Verdicts: `75+ = HUMAN`, `55-74 = REVIEW`, `<55 = FLAGGED`.\n"
        "Always print: `Weakest signal: <CHECK>. Fix that first. (manual check)`\n\n"
        "---\n\n"
        "## 3. Manual Hook Scorer (`/hook`)\n\n"
        "Rank every candidate opening line from 0 to 100 using 5 checks (20 points each):\n\n"
        "1. **LENGTH (20 pts):** 6 to 12 words (readable in under 3 seconds) = 20. 13-16 words = 12. 17+ words = 4.\n"
        "2. **SPECIFICITY (20 pts):** Contains a number, money figure, timeframe, or named entity = 20. Vague = 5.\n"
        "3. **STAKES (20 pts):** Something on the line (loss, mistake, cost, never, broke, cut, saved, secret) = 20. Flat statement = 5.\n"
        "4. **FRONTLOAD (20 pts):** Payload in the first 4 words = 20. Buried after preamble = 5.\n"
        "5. **ADDRESS (20 pts):** Clear reader or first-person stake (`you`, `I`, role noun) = 20. Abstract = 8.\n\n"
        "**Dealbreakers (cap score under 30 and flag immediately):**\n"
        "- Opens with a greeting (`Hey guys`, `Hi everyone`, `Hello`, `Welcome back`).\n"
        "- Opens with `Stop scrolling` or `Don't scroll`.\n"
        "- Opens with `Today I want to talk about...` or `In this video...`.\n"
        "- Stacked emoji spam inside the hook.\n\n"
        "## Hook Formula Library (68 Formulas)\n\n"
        + "\n\n".join(hook_sections)
        + "\n\n---\n\n"
        "## 4. Manual Video Beat Sheet (`/video`)\n\n"
        "Estimate spoken pacing at **165 words per minute (~2.75 words per second)**. Number words per line and look up duration:\n\n"
        "| Words on line | Estimated time | Status |\n"
        "| :---: | :---: | :--- |\n"
        "| 3 words | ~1.1s | Crisp beat |\n"
        "| 6 words | ~2.2s | Ideal hook or beat |\n"
        "| 8 words | ~2.9s | **Max hook length (3.0s)** |\n"
        "| 11 words | ~4.0s | **Max single beat (change visual after)** |\n"
        "| 14+ words | ~5.1s+ | Too long, split into 2 lines |\n\n"
        "Check these 4 items on every script (label `manual check`):\n"
        "1. **Hook under 3.0s** (8 words or fewer).\n"
        "2. **No static beat over 4.0s** (11 words or fewer per visual change).\n"
        "3. **No 3 abstract lines in a row** (at least 1 number, name, or concrete fact every 2 lines).\n"
        "4. **Loop check:** Does the last line echo a key word or number from the opening hook?\n\n"
        "---\n\n"
        "## 5. Quick Voice Setup (`/voice`)\n\n"
        "Ask one question at a time to capture the user's voice without any file upload:\n"
        "1. Paste 2 to 3 short things you wrote that actually sound like you.\n"
        "2. What words or phrases do you naturally use?\n"
        "3. What tone do you never want (hype, corporate, academic, sarcastic)?\n"
        "4. Average sentence length: short punchy, mixed, or conversational?\n"
        "5. Summarize into 5 crisp bullet rules the user can paste into future chats.\n"
        "\n---\n\n"
        "## 6. Track A Job Toolkit (Manual Equivalents, Zero DMs)\n\n"
        "Always label every count and score **(manual check)**.\n\n"
        "### A. Resume ATS Match & Truth Check (`/resume`)\n"
        "Score 0 to 100: `score = 50*R + 20*P + 20*B + 10*S`\n"
        "- **R (50 pts):** Share of minimum-qualification terms from the job post matched in the resume (exact wording).\n"
        "- **P (20 pts):** Share of preferred/responsibility terms matched.\n"
        "- **B (20 pts):** Bullet strength across Experience & Projects (1/3 each: contains a digit/number, opens with a strong action verb rather than 'Helped'/'Worked on', 8 to 30 words long).\n"
        "- **S (10 pts):** 2.5 pts each for Experience section, Education section, Skills section, and email/phone contact.\n"
        "- **Truth check:** Compare before vs. after. Flag any new skill, company, or number that was not in the original resume.\n\n"
        "### B. Cover Letter Pre-Send Check (`/cover`)\n"
        "Check every item PASS / FAIL / WARN:\n"
        "- **Length:** 150 to 400 words.\n"
        "- **Greeting:** Names a person or team (never 'To whom it may concern' or 'Dear Sir/Madam').\n"
        "- **Accuracy:** Names the exact company, role, and team; zero OTHER company names left over from copy-paste; zero unfilled brackets like `[Company]` or `TODO`.\n"
        "- **Proof & Numbers:** At least 1 concrete sentence with a number + action/result, and every number matches the resume.\n"
        "- **Clean tone:** Zero cliches (`passionate`, `hit the ground running`, `team player`, `I am writing to express my interest`). Fewer than half of sentences start with `I`. Ends with a clear next-step ask.\n\n"
        "### C. STAR+N Interview Answer Check (`/interview`)\n"
        "Score 1 point each (0 to 5 total), aiming for 1 to 3 minutes spoken (~150 to 450 words):\n"
        "- **S (Situation):** Where, when, which team/project.\n"
        "- **T (Task):** What you specifically had to do.\n"
        "- **A (Action):** At least 2 concrete things YOU did (`I wrote...`, `I built...`), not just `we`.\n"
        "- **R (Result):** Clear outcome at the end.\n"
        "- **N (Number):** At least 1 verified number inside or supporting the result.\n\n"
        "### D. Total-Comp & Offer Check (`/offer-calc`)\n"
        "Calculate year-by-year total comp (default 4 years): `TC = Base + Target Bonus + Annual Equity Vest + Sign-On` (list one-time relocation separately). Never invent market benchmarks: compare only against a cited posted pay range, a real public source, or a real competing offer. Note equity can go up or down.\n"
        "\n---\n\n"
        "## 7. Track B Closing Toolkit (Manual Equivalents, Zero DMs)\n\n"
        "### A. Simple Deal Pipeline Board (`/pipeline`)\n"
        "Track each deal across 7 stages: `lead` -> `contacted` -> `replied` -> `call-booked` -> `proposal` -> `contract-sent` -> `won` / `lost`. Never contact anyone marked `do not contact` / opted out.\n\n"
        "### B. Honest Objection Coach (`/objection`)\n"
        "For every objection (`too expensive`, `bad timing`, `need to talk to partner`, `we do it in-house`, `send a proposal`), answer in 3 short beats:\n"
        "1. **Acknowledge honestly** (never argue or fake urgency).\n"
        "2. **Clarify the real blocker** (budget, timing, trust, or priority).\n"
        "3. **Offer one smaller next step** (e.g., narrow pilot, monthly plan, or clear check-in date).\n\n"
        "### C. Multi-Option Proposal (`/proposal`)\n"
        "Present **2 to 3 clear options** in the buyer's own words: Small (core fix), Recommended (full system), Optional Expanded. State exact deliverables, timeline, fixed price, exclusions, and one clear sign-off step.\n\n"
        "### D. Win-Back & Monthly Forecast (`/winback`, `/forecast`)\n"
        "- **Win-back:** Re-open a quiet deal **once** only when timing/busy-season was the reason (never touch opt-outs or hard nos).\n"
        "- **Forecast (manual check):** `Commit` = contracts out closing this month. `Likely` = weighted sum by stage (`contacted 10%`, `replied 20%`, `call-booked 30%`, `proposal 50%`, `contract-sent 80%`). `Best case` = all open deals closing this month.\n"
        "\n---\n\n"
        "## 8. Multi-Platform Pack (Manual Equivalents, Zero DMs)\n\n"
        "Always label every count and score **(manual check)**.\n\n"
        "### A. X Weighted Character Counter & Thread Splitter (`/x-post`, `/thread`)\n"
        "- **Weighted rules:** Every URL counts as **23 chars** (regardless of length); every emoji counts as **2 chars**; ellipsis char counts as **2 chars**; standard ASCII letters/spaces count as **1 char**. Standard X limit: **280 chars**.\n"
        "- **Thread split:** 1 clear idea per post, numbered `1/N` to `N/N`, hook alone in post 1, short closing takeaway or question in the last post (zero DM asks).\n\n"
        "### B. Instagram Caption Fold Preview (`/caption`)\n"
        "- Show the exact **first 125 characters** before the `... more` tap. Keep the hook and core topic inside those first 125 chars.\n\n"
        "### C. Outlier / Swipe & Post-Mortem Audit (`/swipe`, `/audit`)\n"
        "- Rank posts by **multiple over each account's own median** (not raw impressions) and by **replies/saves/shares per reach**.\n"
        "- Always state sample size `n` on every claim (never generalize from 1 post).\n\n"
        "### D. 12-Part Profile Rubrics (100 Points Each)\n\n"
        + "\n\n".join(
            f"#### {label}\n"
            + "\n".join(
                f"- **{it['id']} ({it['points']} pts):** {_clean_md(str(it.get('full_marks', '')))}"
                for it in json.loads(rd("references/profile-rubrics.json"))["platforms"][plat]["items"]
            )
            for plat, label in (("linkedin", "LinkedIn Profile (100 pts)"), ("instagram", "Instagram Profile (100 pts)"), ("x", "X Profile (100 pts)"))
        )
        + "\n"
    )
    return _clean_md(raw_md)


def gemini_refs():
    """Code-free knowledge set for the Gemini web build: no scripts, no commands that run code."""
    r = dict(ref_files())
    t = r["V1_3_2027_UPGRADES.md"]
    t = re.sub(r"- \[ \] \*\*Deterministic check:\*\*[^\n]*",
               "- [ ] **Keyword check:** Keep `profile.niche_keywords` in your Memory Snapshot and compare each post against them before publishing (`/coherence`).", t)
    t = re.sub(r"\n---\n+## 10\. Gap 10:.*", "\n", t, flags=re.S)
    t = t.replace("`recent_dm_contacts` in `memory/state.json`", "`recent_dm_contacts` in your Memory Snapshot")
    r["V1_3_2027_UPGRADES.md"] = t
    n = r["NO_CODE_MODE.md"]
    n = n.replace("Use this when you cannot run code or cannot reach the linter script, for example in a chat app with no code tool. It gives you a careful manual check.",
                  "This build contains no code, so every check is manual. It gives you a careful manual check.")
    n = n.replace("The linter script is exact, but some hosts cannot run it. This procedure", "Exact counting by program is not available here. This procedure")
    n = n.replace(" (run the script to confirm)", " (recount once more to confirm)")
    n = re.sub(r"Confirm with:[^\n]*\n", "", n)
    r["NO_CODE_MODE.md"] = n
    r["NO_CODE_V14_TOOLS.md"] = no_code_v14_tools_md()
    r["COMMANDS.md"] = r["COMMANDS.md"].replace("Works on any LLM, mobile app, or terminal.", "Works on any LLM or mobile app.").replace("All chat & terminal apps:", "All chat apps:")
    r["COMMANDS.md"] = re.sub(r"## Checking drafts yourself \(optional\).*?(?=## The Next Actions bar)", "", r["COMMANDS.md"], flags=re.S)
    r["lint_rules.md"] = r["lint_rules.md"].replace("# lint_rules (generated from scripts/brandevegen_lint.py)", "# lint_rules")
    return r


def gemini_skill():
    """Code-free Gemini web skill. SKILL.md sits at the zip root, as Gemini's upload requires."""
    raw = rd("SKILL.md").split("---", 2)[2].strip()
    must = [
        ("or `memory/state.json` exists, load", ", load"),
        ("(`/load`) , load", "(`/load`), load"),
        ("| Manual checks when code cannot run |", "| Manual checks |"),
        ("| Memory format | `memory/MEMORY_TEMPLATE.md`, `memory/state.json` |", "| Memory format | `memory/MEMORY_TEMPLATE.md` |"),
        ("- **Audit:** run `email`, `followup` and `ai-summary`, then the 8 pre-send questions.",
         "- **Audit:** check the word count, the opener, banned words and the AI summary test by hand, then the 8 pre-send questions."),
        ("`templates/voice.md`", "your voice notes"),
    ]
    for a, b in must:
        if a in raw:
            raw = raw.replace(a, b)
    raw = raw.replace("(`/load`) , load", "(`/load`), load").replace("(`/load`) or , load", "(`/load`), load")
    raw = re.sub(r"3\. \*\*Verify with code, not by eye\.\*\*.*?(?=\n4\. \*\*Checkpoint)",
                 "3. **Check by hand, carefully.** This skill has no code. Follow `docs/NO_CODE_MODE.md` and `docs/NO_CODE_V14_TOOLS.md`: number the words, scan `lint_rules`, run the manual humanizer / 5-check score / hook scorer / video beat sheet tables, leave a margin from every limit, and label every count \"manual check\". Never present an estimate as exact.",
                 raw, flags=re.S)
    body = convert_paths(raw)
    desc = ("Personal rebranding and 30-day job or client acquisition agent. Use when the user wants to land a job or "
            "first client, write positioning, draft a cold email or follow-ups, fix a LinkedIn profile or post, score hooks, "
            "humanize copy, plan outreach, handle a yes reply, or write ads. No DM writing. Slash commands: /start /status /gate /email /humanize /hook /voice /post /close /save /load.")
    g = gemini_refs()
    files = {"SKILL.md": f"---\nname: brandevegen\ndescription: {yq(desc)}\n---\n\n{body}\n"}
    for n, t in g.items():
        if n == "MEMORY_TEMPLATE.md":
            files[f"resources/{n}"] = t
        else:
            files[f"references/{n}"] = t
    return files


def agent_payload(prefix):
    """Folder shared by Antigravity, Cursor, Windsurf and AGENTS.md builds."""
    out = {}
    for n in ("COMMANDS.md", "PLAYBOOK_SYNTHESIS.md", "V1_3_2027_UPGRADES.md", "working-templates.md",
              "dont-sound-like-ai.md", "lint_rules.md", "NO_CODE_MODE.md", "BRAND_KIT.md"):
        out[f"{prefix}/references/{n}"] = ref_files()[n]
    out[f"{prefix}/resources/MEMORY_TEMPLATE.md"] = rd("memory/MEMORY_TEMPLATE.md")
    out[f"{prefix}/resources/state.json"] = rd("memory/state.json")
    out[f"{prefix}/scripts/brandevegen_lint.py"] = rd("scripts/brandevegen_lint.py")
    return out


def install(name):
    return rd(f"builds/install/{name}.md").replace("{{VERSION}}", VERSION)


def build_all():
    b = {}
    gem = instructions("verify-gemini-web.md")
    gpt = instructions("verify-chatgpt.md")
    generic = instructions("verify-nocode.md")
    refs = ref_files()

    # Gemini web (Gem)
    knowledge = {f"knowledge/{k}": v for k, v in gemini_refs().items()}
    b["gemini-web"] = {"1-paste-into-gem-instructions.txt": gem, "README-INSTALL.md": install("gemini-web"), **knowledge}

    # ChatGPT (Custom GPT or Project)
    k = {f"knowledge/{n}": v for n, v in refs.items() if n != "count_snippet.py"}
    k["knowledge/brandevegen_lint.py"] = rd("scripts/brandevegen_lint.py")
    b["chatgpt"] = {"1-paste-into-instructions.txt": gpt, "README-INSTALL.md": install("chatgpt"), **k}

    # Gemini web Skill (code-free, SKILL.md at zip root)
    b["gemini-web-skill"] = gemini_skill()

    # Antigravity (skill folder, workspace .agents/skills/brandevegen)
    desc = re.search(r"^description: (.*)$", rd("SKILL.md"), re.M).group(1)
    body = convert_paths(rd("SKILL.md").split("---", 2)[2].strip())
    verify = rd("builds/verify-agent.md").replace("{{LINT_CMD}}", "python3 scripts/brandevegen_lint.py") \
        .replace("{{NOCODE_PATH}}", "references/NO_CODE_MODE.md").strip()
    sk = f"---\nname: brandevegen\ndescription: {yq(desc)}\n---\n\n{body}\n\n## Verification fallback\n\n{verify}\n"
    ag = {"README-INSTALL.md": install("antigravity")}
    for path, text in agent_payload(".agents/skills/brandevegen").items():
        ag[path] = text
    ag[".agents/skills/brandevegen/SKILL.md"] = sk
    b["antigravity"] = ag

    # Workspace-rule builds share a payload folder
    wv = {"LINT_CMD": "python3 brandevegen/scripts/brandevegen_lint.py", "NOCODE_PATH": "brandevegen/references/NO_CODE_MODE.md"}
    rules = instructions("verify-agent.md", **wv) + \
        "\nReference files: brandevegen/references/ (COMMANDS.md, playbooks, templates, lint_rules, NO_CODE_MODE.md) and brandevegen/resources/ (MEMORY_TEMPLATE.md, state.json).\n"
    cur = {"README-INSTALL.md": install("cursor"),
           ".cursor/rules/brandevegen.mdc": "---\ndescription: " + yq(DESC_RULE) + "\nalwaysApply: false\n---\n\n" + rules}
    cur.update(agent_payload("brandevegen"))
    b["cursor"] = cur
    win = {"README-INSTALL.md": install("windsurf"),
           ".windsurf/rules/brandevegen.md": "---\ntrigger: model_decision\ndescription: " + yq(DESC_RULE) + "\n---\n\n" + rules}
    win.update(agent_payload("brandevegen"))
    b["windsurf"] = win
    ag2 = {"README-INSTALL.md": install("agents-md"), "AGENTS.md": rules}
    ag2.update(agent_payload("brandevegen"))
    b["agents-md"] = ag2

    # Local LLMs and generic chat apps
    loc = {"README-INSTALL.md": install("local-llm"), "system-prompt.txt": generic}
    for n in ("dont-sound-like-ai.md", "lint_rules.md", "NO_CODE_MODE.md", "MEMORY_TEMPLATE.md", "COMMANDS.md"):
        loc[f"attach/{n}"] = refs[n]
    loc["scripts/brandevegen_lint.py"] = rd("scripts/brandevegen_lint.py")
    b["local-llm"] = loc
    gen = {"README-INSTALL.md": install("generic-chat"), "1-paste-first.txt": generic}
    for n in ("COMMANDS.md", "working-templates.md", "dont-sound-like-ai.md", "lint_rules.md",
              "NO_CODE_MODE.md", "MEMORY_TEMPLATE.md", "PLAYBOOK_SYNTHESIS.md", "V1_3_2027_UPGRADES.md"):
        gen[f"attach/{n}"] = refs[n]
    gen["keep-on-your-computer/brandevegen_lint.py"] = rd("scripts/brandevegen_lint.py")
    b["generic-chat"] = gen
    meta = {"gem": gem, "gpt": gpt, "rules": rules}
    return b, meta


def check(b, meta):
    errs = []
    if len(meta["gpt"]) > LIMITS["chatgpt_instructions"]:
        errs.append(f"ChatGPT instructions {len(meta['gpt'])} > {LIMITS['chatgpt_instructions']}")
    if len(meta["gem"]) > LIMITS["gem_instructions"]:
        errs.append(f"Gem instructions {len(meta['gem'])} > {LIMITS['gem_instructions']}")
    if len(meta["rules"]) > LIMITS["windsurf_rule"]:
        errs.append(f"Windsurf rule {len(meta['rules'])} > {LIMITS['windsurf_rule']}")
    nk = lambda t: sum(1 for p in b[t] if p.startswith("knowledge/"))
    if nk("gemini-web") > LIMITS["gem_files"]:
        errs.append(f"Gem knowledge files {nk('gemini-web')} > {LIMITS['gem_files']}")
    if nk("chatgpt") > LIMITS["chatgpt_files"]:
        errs.append(f"ChatGPT knowledge files {nk('chatgpt')} > {LIMITS['chatgpt_files']}")
    for tgt in ("gemini-web", "gemini-web-skill"):
        for p, t in b[tgt].items():
            if not p.endswith((".md", ".txt")):
                errs.append(f"{tgt} may contain only .md and .txt files, found: {p}")
            if CODE_RE.search(t) or "state.json" in t:
                errs.append(f"{tgt}/{p} mentions code or running scripts: {(CODE_RE.search(t) or re.search('state.json', t)).group(0)}")
            if p.startswith(".") or "/." in p or "__pycache__" in p:
                errs.append(f"{tgt} has a hidden file: {p}")
    sk = b["gemini-web-skill"]
    if "SKILL.md" not in sk:
        errs.append("gemini-web-skill needs SKILL.md at the zip root")
    elif not re.match(r"---\nname: [a-z0-9]+(-[a-z0-9]+)*\ndescription: ", sk["SKILL.md"]):
        errs.append("gemini-web-skill SKILL.md name must be lowercase with hyphens, followed by a description")
    if "README-INSTALL.md" in sk:
        errs.append("gemini-web-skill zip must contain only the skill (install guide is a separate file)")
    for target, files in b.items():
        for p, t in files.items():
            if "—" in t or "–" in t:
                errs.append(f"{target}/{p} contains an em or en dash")
            if "{{" in t:
                errs.append(f"{target}/{p} has an unfilled placeholder")
    return errs


def build_claude_skill(dest):
    """Run build_claude.py into a temp checkout and copy the .skill to dest. Returns its bytes."""
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_claude.py"), d],
                           capture_output=True, text=True)
        if r.returncode:
            sys.exit("BUILD FAILED: build_claude.py\n" + r.stdout + r.stderr)
        src = Path(d) / "downloads" / "brandevegen-claude.skill"
        data = src.read_bytes()
    with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
        names = z.namelist()
        if "brandevegen/SKILL.md" not in names:
            sys.exit("BUILD FAILED: Claude skill has no brandevegen/SKILL.md")
    if dest:
        dest.write_bytes(data)
    return data


def write_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, FIXED_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[name].encode("utf-8"))


TITLES = {
    "gemini-web-skill": ("Gemini web Skill (no code)", "gemini.google.com, Customize, Skills, Upload"),
    "gemini-web": ("Gemini web Gem (no code)", "gemini.google.com, Gems"),
    "chatgpt": ("ChatGPT (Custom GPT or Project)", "chatgpt.com"),
    "antigravity": ("Google Antigravity (skill folder)", "`.agents/skills/brandevegen/`"),
    "cursor": ("Cursor", "`.cursor/rules/`"),
    "windsurf": ("Windsurf", "`.windsurf/rules/`"),
    "agents-md": ("Codex, Cline, Qoder and other AGENTS.md agents", "`AGENTS.md` at the project root"),
    "local-llm": ("Local LLM (Ollama, LM Studio, Open WebUI)", "system prompt plus attachments"),
    "claude": ("Claude app, claude.ai and Claude Code", "Settings, Skills, upload (or `~/.claude/skills/`)"),
    "generic-chat": ("Any other chat app (Perplexity, Grok, Copilot, Le Chat, DeepSeek)", "paste and attach"),
}


def main():
    b, meta = build_all()
    errs = check(b, meta)
    if errs:
        sys.exit("BUILD CHECK FAILED:\n" + "\n".join(errs))
    sizes = f"gem {len(meta['gem'])} chars, chatgpt {len(meta['gpt'])} chars, rules {len(meta['rules'])} chars"
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as d:
            for t, files in b.items():
                write_zip(Path(d) / f"{t}.zip", files)
        build_claude_skill(None)
        print("OK", len(b) + 1, "builds (incl. Claude);", sizes)
        return
    out = ROOT / "downloads"
    out.mkdir(exist_ok=True)
    for old in [*out.glob("*.zip"), *out.glob("*.skill"), *out.glob("INSTALL-*.md")]:
        old.unlink()
    sums, rows = [], []
    for t, files in b.items():
        name = f"brandevegen-{t}-{VERSION}.zip"
        write_zip(out / name, files)
        if t == "gemini-web-skill":
            (out / "INSTALL-gemini-web-skill.md").write_text(install("gemini-web-skill"), encoding="utf-8")
        h = hashlib.sha256((out / name).read_bytes()).hexdigest()
        sums.append(f"{h}  {name}")
        title, where = TITLES[t]
        rows.append(f"| {title} | `{name}` | {where} |")
    cname = f"brandevegen-claude-{VERSION}.skill"
    build_claude_skill(out / cname)
    sums.append(f"{hashlib.sha256((out / cname).read_bytes()).hexdigest()}  {cname}")
    rows.insert(0, f"| {TITLES['claude'][0]} | `{cname}` | {TITLES['claude'][1]} |")
    (out / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    (out / "README.md").write_text(
        f"# Downloads ({VERSION})\n\nOne bundle per AI host. Each zip has a `README-INSTALL.md` with the steps. "
        "Claude users: see the `Brandvegen-Claudette` repo.\n\n"
        "| Host | File | Goes in |\n| :--- | :--- | :--- |\n" + "\n".join(rows) + "\n\n"
        "## Which one do I pick?\n\n"
        "- Using Claude: **Claude** (the `.skill` file).\n"
        "- Want the least setup: **Gemini web** or **ChatGPT**.\n"
        "- Want exact word counts: use **ChatGPT** with Code Interpreter, or any agent with a terminal "
        "(**Antigravity, Cursor, Windsurf, AGENTS.md**).\n"
        "- On a small local model: **Local LLM**.\n"
        "- Anything else: **Generic chat**.\n\n"
        "## Gemini safety note\n\nThe two Gemini bundles contain only `.md` and `.txt` files. Never upload the repo folder or a repo zip to Gemini: it includes Python scripts.\n\n"
        "## About the Python linter\n\nChat apps often cannot run the script. Every bundle works without it: "
        "No-Code Mode gives a careful manual check and labels counts as manual. The Gemini web bundle contains no code at all. Exact counts need Python 3 "
        "(no packages): `python3 brandevegen_lint.py email draft.txt`.\n\n"
        "These bundles are generated by `scripts/build_downloads.py`. Do not edit the zips by hand.\n\n"
        "Verify a download: `sha256sum -c SHA256SUMS.txt`.\n", encoding="utf-8")
    print("Built", len(b) + 1, "downloads (incl. Claude);", sizes)


if __name__ == "__main__":
    main()
