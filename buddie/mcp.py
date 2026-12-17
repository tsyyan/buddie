"""A local MCP server over stdio: newline-delimited JSON-RPC 2.0, no SDK, no dependencies.

Tools:
  verify_report   the receipt for a report (text or file): quotes against their snapshots, anchors against repos
  snap            snapshot URLs into the store before reading them (quote from bytes, not from a summary)
  source_text     visible text of a snapshot, optionally only around a regex: copy quotes from here
  summary         when no subagent is left: what was done and lost, the next steps with auto/ask, a choice card
  environment_snapshot  diagnostics of this machine (OS, CPU, memory, GPU, Python, ...) the person granted; local only
  feedback_start  check a report and open a verification feedback chain (docs/feedback.md#mcp); local only
  feedback_resolve  check a corrected text against the chain's open feedback and record the decision; local only
  feedback_accept  whether a final report is the text the chain verified (the hand-in boundary); local only
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from buddie import __version__
from buddie.receipts import CHECKS

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
TEXT_LIMIT = 20000
# source_text with grep: the matches a model is shown at most, and their text in all (overlapping windows merged);
# more on request (max_matches, max_chars). Every match was 50 windows of ~320 characters with no total before 2.0.9.
GREP_MATCHES = 8
GREP_CHARS = 4000
MAX_REPORT_BYTES = 16 * 2**20  # a report to verify: text or file

_REPORT = {
    "text": {"type": "string", "description": "the report itself (Markdown); or give path"},
    "path": {"type": "string", "description": "a Markdown file to check instead of text"},
}
# What a client model needs to write a checkable report. Clients without buddie's skill (ChatGPT, claude.ai, Codex
# without the plugin) get only this and the tool descriptions; the examples are tested (tests/test_instructions.py).
QUOTE_EXAMPLE = ("Article 2.10 says «Юридическое лицо, присоединившее другое юридическое лицо, подлежит ответственности» "
                 "([КоАП РФ, ст. 2.10](https://www.zakonrf.info/koap/2.10/)).")
ANCHOR_EXAMPLE = "The fix is merged and CI passed. ⚓ `pr:octo/app#54=merged@9653a7c` ⚓ `ci:octo/app@9653a7c=success`"
FORMAT = (
    "buddie checks by code, without a model, only two things. "
    "1) Quotations: words inside “…”, «…» or \"…\", at least 12 characters, copied character for character from the page, "
    "with a Markdown link to that same page in the same sentence, e.g. " + QUOTE_EXAMPLE + " "
    "Call snap with the URL first and copy the words from source_text, not from memory or a summary; to check a text "
    "whose quotes are already written, call verify_report on it directly (it fetches the linked pages itself). "
    "A paraphrase, a quote without a link and a link without a quote are not checked. "
    "2) Anchors: the sign ⚓ and then, in backticks, `pr:OWNER/REPO#N=merged@SHA` or `=open`, "
    "`ci:OWNER/REPO@SHA=success`, `path#sha256` or `path@commit` (a file in a repo checkout), "
    "`run:COMMAND => OUTPUT` (a command and what it printed), "
    "`env:CATEGORY.OBSERVATION=VALUE` (a fact about this machine, e.g. `env:system.os.version=24.04`), e.g. "
    + ANCHOR_EXAMPLE + ". "
)
OUTCOMES = (
    "Outcomes: FAIL means a quote is not in its source or an anchor does not hold: fix each blocking item, or keep it "
    "and add a line starting with 'buddie:' that says what is unverified and why. GAPS means something could not be "
    "checked (source unreachable, anchor not checkable here): say what. PASS means every quote and anchor that was "
    "checked holds; it does not make the report true, and with a profile the kinds it left out were not checked (the "
    "result says which). EMPTY means the text had no quotations and no anchors, so nothing was verified: it is not "
    "a pass. "
    "Do not delete a true claim only to get PASS. Put the receipt's predicate.line under the report, copied from the "
    "tool's result; never write a receipt line yourself, and if the tool cannot be called, say that nothing was checked."
)
INSTRUCTIONS = ("Before you accept a report or hand in a final answer that quotes sources or states facts about a repo, "
                "a PR or CI, call verify_report with the whole text. " + FORMAT + OUTCOMES)

# verify_report's check options; a feedback chain keeps them so every check of it runs the same way
_CHECK_OPTIONS = {
    "repos": {"type": "array", "items": {"type": "string"},
              "description": "repo checkouts for anchors (default: the git repo at or under the server's cwd; "
                             "in Codex none, so pass the workspace path)"},
    "fetch": {"type": "boolean", "default": True, "description": "snapshot cited URLs not in the store yet"},
    "access": {"type": "string", "description": "verbatim --access for unreadable pages, e.g. 'default'"},
    "store": {"type": "string", "description": "snapshot store (default $VERBATIM_STORE or ./.verbatim)"},
    "transcript": {"type": "string", "description": "Claude Code session jsonl for run: anchors"},
    "numbers": {"type": "string", "enum": ["gap", "fail", "off"], "default": "gap",
                "description": "a number of a cited sentence not in its source: gap, fail or off"},
    "github": {"type": "boolean", "default": True,
               "description": "ask GitHub for pr:/ci: anchors and strict GitHub citation sources"},
    "profile": {"type": "string", "enum": ["developer", "research", "complete", "custom"],
                "description": "what to check (default: everything): developer (repo, PR, CI, run: and work "
                               "claims), research (quotes and numbers), complete, or custom with modules "
                               "and/or checks. What a profile leaves out is not checked, and the result says"
                               " so"},
    "modules": {"type": "array", "items": {"type": "string",
                                           "enum": ["sources", "github", "execution", "environment"]},
                "description": "custom: these verification modules: sources (quotes, numbers), github (repo "
                               "anchors, pr:, ci:), execution (run:, choice:, work claims), environment (env: "
                               "anchors against this machine)"},
    "checks": {"type": "array", "items": {"type": "string"},
               "description": "custom: these checks (quote, number, file_anchor, commit_anchor, fact_anchor, "
                              "pr_anchor, ci_anchor, run_anchor, choice_anchor, work_claim, other_anchor, "
                              "env_anchor)"},
}

TOOLS = [
    {
        "name": "verify_report",
        "description": "Check a report before accepting or passing it on: every quote must be in the bytes of the "
                       "source it links to (verbatim), every `⚓` anchor must hold in the repos, on GitHub (pr:, ci:) or "
                       "in the session transcript (run:). Returns a receipt with outcome FAIL / GAPS / PASS / EMPTY, "
                       "the blocking items and a one-line summary. Only quotations in quotation marks with a link to "
                       "their page in the same sentence, and ⚓ anchors in backticks, are checked: write e.g. "
                       + QUOTE_EXAMPLE + " EMPTY means nothing was checkable, not that the text is right.",
        "inputSchema": {"type": "object", "properties": dict(_REPORT, **_CHECK_OPTIONS, **{
            "receipt": {"type": "string", "enum": ["v0", "v1"], "default": "v0",
                        "description": "receipt contract of the result: v0 (default) or v1, which also says what was "
                                       "checked, what was not and why (scope, coverage)"},
            "detail": {"type": "string", "enum": ["concise", "full", "adaptive"], "default": "concise",
                       "description": "the text of the result: concise (the summary line and only the items to fix) "
                                      "or full (the whole receipt as JSON), or adaptive (local advisory evidence from checked snapshots). The structured result is the whole "
                                      "receipt either way."},
        })},
    },
    {
        "name": "snap",
        "description": "Snapshot URLs (bytes by sha256) so quotes can be taken from and checked against them. Call "
                       "it before quoting a page, then copy the words from source_text and link the same URL.",
        "inputSchema": {"type": "object", "required": ["urls"], "properties": {
            "urls": {"type": "array", "items": {"type": "string"},
                     "description": "the pages to fetch (http or https), one snapshot each; a failure is recorded too"},
            "store": {"type": "string", "description": "snapshot store (default $VERBATIM_STORE or ./.verbatim)"}}},
    },
    {
        "name": "source_text",
        "description": "Visible text of a snapshot (URL or sha256 prefix). With grep, only the matches with context "
                       "(the first few, overlapping ones merged; prefer grep to reading the whole page). "
                       "Copy quotes from here character for character, put them in quotation marks “…” or «…», and "
                       "link the snapshot's URL right after the quote in the same sentence.",
        "inputSchema": {"type": "object", "required": ["ref"], "properties": {
            "ref": {"type": "string", "description": "the snapshot: its URL, or a prefix of its sha256"},
            "grep": {"type": "string", "description": "a regular expression: only the matches, each with context"},
            "context": {"type": "integer", "default": 160,
                        "description": "with grep, characters of text kept on each side of a match"},
            "max_matches": {"type": "integer", "default": GREP_MATCHES,
                            "description": "with grep, passages shown at most (matches_total says how many there were)"},
            "max_chars": {"type": "integer", "default": GREP_CHARS,
                          "description": "with grep, characters of passages in all"},
            "offset": {"type": "integer", "default": 0,
                       "description": "without grep, where in the text to start (next_offset continues a long page)"},
            "store": {"type": "string", "description": "snapshot store (default $VERBATIM_STORE or ./.verbatim)"}}},
    },
    {
        "name": "summary",
        "description": "When no subagent is left: the summary built by code from the hook's records (what each subagent "
                       "did with its receipt outcome, who was lost, the next steps with auto/ask verdicts, open PRs "
                       "and red CI) and `card`, a ready AskUserQuestion input with at most three steps and «Ничего не "
                       "запускать». Show `text` as is and ask with `card` unchanged; launch `auto` steps yourself and "
                       "the picked ones with the anchor ⚓ choice:<summary_id>=<step>.",
        "inputSchema": {"type": "object", "properties": {
            "session": {"type": "string", "description": "the session id (default: the one whose state changed last)"},
            "repos": {"type": "array", "items": {"type": "string"},
                      "description": "repo checkouts with buddie.toml for the queue (default: around the cwd)"},
            "queue": {"type": "boolean", "default": True, "description": "add the queue's proposed rows"},
            "stale": {"type": "integer", "default": 30, "description": "minutes before a silent subagent is lost"}}},
    },
    {
        "name": "environment_snapshot",
        "description": "Before giving system-specific instructions (install commands, drivers, setup), observe the "
                       "parts of this machine the task needs instead of guessing: ask only for those categories "
                       "(list: true names them). buddie collects what the person granted in their local grants file "
                       "and the administrator's protected policy allows; anything else comes back denied, unsupported "
                       "or unavailable with the reason. A request cannot grant: there is no consent argument, and an "
                       "approval of this call is not a grant. The grants file states the person's intent; an agent "
                       "with their file access could edit it, so only the protected policy is a ceiling it cannot "
                       "change. This tool collects diagnostics categories only, never files or reports. Each "
                       "observation says what it rests on (basis); unavailable means not observed, not absent. "
                       "Nothing is installed or changed.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "categories": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 32,
                           "description": "category ids, e.g. system.os, hardware.gpu, hardware.memory, "
                                          "software.python, software.gpu_stack (list: true for all)"},
            "task": {"type": "string", "maxLength": 200,
                     "description": "what the observation is for; kept as the caller's word, grants nothing"},
            "tools": {"type": "array", "items": {"type": "string"}, "maxItems": 32,
                      "description": "software.tools: names from the catalog (list: true shows it)"},
            "path": {"type": "string", "description": "hardware.storage, development.project, "
                                                      "development.repository: a directory the person granted"},
            "list": {"type": "boolean", "default": False,
                     "description": "only describe the categories and what is granted; collect nothing"}}},
    },
    {
        "name": "feedback_start",
        "description": "Check a report and open a verification feedback chain (docs/feedback.md): buddie runs the "
                       "check itself, keeps the chain and its check options in files of its own, and returns a "
                       "feedback-v1 with at most one bounded action per finding. To answer it, correct only what an "
                       "action names and call feedback_resolve. Feedback is advice: a verified report is not a "
                       "finished task unless the requirements you state are met (state.task).",
        "inputSchema": {"type": "object", "additionalProperties": False,
                        "properties": dict(_REPORT, **_CHECK_OPTIONS, **{
            "iteration_limit": {"type": "integer", "minimum": 1, "maximum": 3, "default": 1,
                                "description": "how many corrected texts the chain takes before it ends"},
            "requirements": {"type": "array", "maxItems": 32,
                             "description": "what the task needs verified: a claim of this check whose subject "
                                            "starts with subject_prefix must be supported",
                             "items": {"type": "object", "additionalProperties": False,
                                       "required": ["check", "subject_prefix"], "properties": {
                                           "check": {"type": "string", "enum": list(CHECKS)},
                                           "subject_prefix": {"type": "string", "minLength": 1, "maxLength": 500}}}},
        })},
    },
    {
        "name": "feedback_resolve",
        "description": "Answer a chain's open feedback with one corrected text: buddie checks the corrected text "
                       "itself with the chain's own check options, judges the correction (scope, no added lines but "
                       "'buddie:' disclosures, verified claims kept) and appends the decision to the chain. Returns "
                       "the decision and the next feedback. A refused submission (code) changes nothing.",
        "inputSchema": {"type": "object", "additionalProperties": False,
                        "required": ["chain", "feedback", "submission", "original_text", "corrected_text"],
                        "properties": {
            "chain": {"type": "string", "description": "the chain feedback_start returned (sha256:...)"},
            "feedback": {"type": "object", "description": "the chain's open feedback-v1, as it was returned"},
            "submission": {"type": "object", "description": "repair-submission-v1: schema_version, feedback_id, "
                                                            "iteration, artifact_before, artifact_after (sha256 hex "
                                                            "of the texts), execution, optional action_ref"},
            "original_text": {"type": "string", "description": "the text the feedback was made for"},
            "corrected_text": {"type": "string", "description": "the corrected text"}}},
    },
    {
        "name": "feedback_accept",
        "description": "Before accepting a final report from a feedback chain: whether it is the text the chain "
                       "verified. accepted is true only when the chain's disposition is verified and the report is "
                       "byte for byte the chain's last accepted text; a report edited afterwards, a refused repair "
                       "handed in anyway, or any report of a chain that is not verified is refused (reason). Reads "
                       "the chain, checks nothing, changes nothing.",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["chain", "final_text"],
                        "properties": {
            "chain": {"type": "string", "description": "the chain feedback_start returned (sha256:...)"},
            "final_text": {"type": "string", "description": "the final report as it is handed in"}}},
    },
]


def _report(args: dict) -> tuple[str, str]:
    """The report and its name. `path` is a file the client names on purpose, as `buddie verify FILE` would read it:
    any regular file the user running the server can read (the client's tool approval is the consent). Nothing in a
    report makes buddie open a path of its own; that is what anchors.py's repo rule is for."""
    if args.get("text"):
        if len(args["text"]) > MAX_REPORT_BYTES:
            raise ValueError(f"text over {MAX_REPORT_BYTES // 2**20} MiB")
        return args["text"], "report"
    if args.get("path"):
        path = Path(args["path"])
        if not path.is_file():
            raise ValueError(f"{path}: not a regular file")
        with path.open("rb") as f:
            data = f.read(MAX_REPORT_BYTES + 1)
        if len(data) > MAX_REPORT_BYTES:
            raise ValueError(f"{path}: over {MAX_REPORT_BYTES // 2**20} MiB")
        from buddie.anchors import text_of
        return text_of(data), args["path"]
    raise ValueError("give text or path")


def default_repos() -> list[Path]:
    """The repos around the cwd, unless BUDDIE_DEFAULT_REPOS=none: Codex starts plugin servers in the plugin's own
    copy (.codex-plugin/plugin.json), where the cwd is buddie's repository, not the user's."""
    from buddie.anchors import find_repos
    return [] if os.environ.get("BUDDIE_DEFAULT_REPOS") == "none" else find_repos(Path.cwd())


def check_options(args: dict) -> dict:
    """verify_report's check options with the defaults filled in and paths made absolute, as plain JSON: what one
    verify run takes, and what a feedback chain keeps so that its corrected texts are checked the same way."""
    from buddie.verbatim.store import Store
    repos = [Path(r) for r in args["repos"]] if args.get("repos") else default_repos()
    return {"repos": [str(Path(r).resolve()) for r in repos], "store": str(Store(args.get("store")).root.resolve()),
            "fetch": args.get("fetch", True), "access": args.get("access"), "numbers": args.get("numbers", "gap"),
            "github": args.get("github", True),
            "transcript": str(Path(args["transcript"]).resolve()) if args.get("transcript") else None,
            "profile": args.get("profile"), "modules": args.get("modules"), "checks": args.get("checks")}


def _checking(options: dict) -> dict:
    """check_options as verify.assessment's keyword arguments."""
    from buddie.effects import github_get
    return dict(options, repos=[Path(r) for r in options["repos"]], github=github_get if options["github"] else None)


def verify_report(args: dict) -> tuple[dict, bool]:
    from buddie import profiles, receipts
    from buddie.verify import assessment
    text, name = _report(args)
    version = receipts.version_of(args.get("receipt"))
    options = _checking(check_options(args))
    from buddie.verbatim.store import Store
    store = Store(options["store"])
    options["store"] = store
    got = assessment(text, name=name, **options)
    # the receipt in the contract asked for is the result; what a profile left out goes with it as text (handle)
    note = profiles.note(got.effective, got.coverage)
    if args.get("detail") == "adaptive":
        from buddie.adaptive import receipt_note
        return receipts.render(got, version), False, note, receipt_note(store,text,got.receipt)
    return receipts.render(got, version), False, note


def concise(receipt: dict) -> str:
    """A v0 receipt as a model needs it to act: the items to fix and what could not be checked, nothing else."""
    p = receipt["predicate"]
    out = []
    for key, head in (("blocking", "to fix"), ("gaps", "not checked"), ("unanchored", "counts without an anchor"),
                      ("notes", "notes")):
        items = p.get(key) or []
        if items:
            out.append(f"{head}:")
            out += [f"- {x}" for x in items]
    out.append("(the whole receipt is the structured result; detail \"full\" shows it here as JSON)")
    return "\n".join(out)


def snap(args: dict) -> tuple[dict, bool]:
    from buddie.verbatim.store import Store
    store, out = Store(args.get("store")), []
    for url in args["urls"]:
        e = store.fetch(url)
        out.append({"url": url, "sha256": e.get("sha256"), "http_status": e.get("http_status"),
                    "bytes": e.get("bytes"), "error": e.get("error")})
    return {"snapshots": out}, not any(o["sha256"] for o in out)


def source_text(args: dict, *, github_bundles: bool = True) -> tuple[dict, bool]:
    from buddie.verbatim.store import Store
    from buddie.verbatim.textlayer import Unreadable, layers
    try:
        entry, data = Store(args.get("store")).resolve(args["ref"])
    except KeyError:
        return {"error": f"no snapshot for {args['ref']}; call snap first"}, True
    if entry.get("github_source") and not github_bundles:
        return {"error": "saved GitHub bundles are unavailable on the public server"}, True
    try:
        visible = layers(data, entry.get("content_type"), entry.get("content_encoding"))["visible"]
    except Unreadable as error:
        return {"error": str(error)}, True
    head = {"url": entry.get("final_url"), "sha256": entry["sha256"], "fetched_at": entry.get("fetched_at"),
            "chars": len(visible)}
    if not args.get("grep"):
        start = max(0, int(args.get("offset") or 0))
        end = start + TEXT_LIMIT
        out = dict(head, text=visible[start:end], truncated=len(visible) > end)
        if start:
            out["offset"] = start
        if len(visible) > end:
            out["next_offset"] = end
        return out, False
    return dict(head, **passages(visible, args["grep"], int(args.get("context", 160)),
                                 int(args.get("max_matches") or GREP_MATCHES),
                                 int(args.get("max_chars") or GREP_CHARS))), not re.search(args["grep"], visible, re.I)


def passages(visible: str, pattern: str, pad: int, most: int, budget: int) -> dict:
    """The matches of pattern with pad characters around each; overlapping windows merged into one passage, at most
    `most` passages and `budget` characters of them. Offsets are into the visible text, so a quote copied from a
    passage is checked against the whole snapshot, never against the passage."""
    spans: list[list[int]] = []
    total = 0
    for m in re.finditer(pattern, visible, re.I):
        total += 1
        a, b = max(0, m.start() - pad), min(len(visible), m.end() + pad)
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    shown, used, cut = [], 0, False
    for a, b in spans:
        if len(shown) >= most or used >= budget:
            cut = True
            break
        if b - a > budget - used:
            b, cut = a + budget - used, True
        shown.append({"offset": a, "text": visible[a:b]})
        used += b - a
    out = {"matches": shown, "matches_total": total}
    if cut:
        out["truncated"] = True  # ask with a narrower grep, or a larger max_matches / max_chars
    return out


def summary(args: dict) -> tuple[dict, bool]:
    from buddie.anchors import find_repos
    from buddie.summary import summarize
    repos = [Path(r) for r in args["repos"]] if args.get("repos") else find_repos(Path.cwd())
    return summarize(args.get("session"), repos, queue=args.get("queue", True), stale=int(args.get("stale", 30))), False


ENVIRONMENT_ARGS = {"categories", "task", "tools", "path", "list"}


def environment_snapshot(args: dict) -> tuple[dict, bool]:
    """Diagnostics (buddie/diagnostics.py), local only (remote.py does not offer it). An argument outside the schema
    (a `consent`, a `command`) makes the request invalid: what may be collected is decided by the person's grants and
    the protected policy, never by the request."""
    from buddie import diagnostics
    if extra := sorted(set(args) - ENVIRONMENT_ARGS):
        return {"error": f"unknown arguments {', '.join(extra)}: what is collected is decided by the person's "
                         "grants file and the protected policy, not by the request (buddie snapshot --grants)"}, True
    if args.get("list"):
        return diagnostics.catalog(), False
    try:
        doc = diagnostics.collect(args.get("categories"), task=args.get("task"), tools=args.get("tools"),
                                  path=args.get("path"))
    except (ValueError, RuntimeError) as error:
        return {"error": str(error)}, True
    return doc, False


def _unknown(args: dict, tool: str) -> tuple[dict, bool] | None:
    """The refusal of an argument outside the tool's inputSchema (additionalProperties false); None when there is
    none. A `receipt` is one: receipts are unsigned, and a tool argument is whatever the agent writes."""
    allowed = next(t for t in TOOLS if t["name"] == tool)["inputSchema"]["properties"]
    if extra := sorted(set(args) - set(allowed)):
        return {"error": f"unknown arguments {', '.join(extra)}: not in {tool}'s input schema",
                "code": "invalid_arguments"}, True
    return None


def _refused(error) -> tuple[dict, bool]:
    """A chains.ChainError or repair.SubmissionError as a tool error: nothing was written."""
    out = {"error": str(error), "code": error.code}
    return (dict(out, decision=error.decision) if getattr(error, "decision", None) else out), True


def _chain_state(state) -> dict:
    return {"disposition": state.disposition, "task": state.task, "iteration": state.iteration,
            "terminal": state.terminal}


def feedback_start(args: dict) -> tuple[dict, bool]:
    """A new feedback chain (docs/feedback.md#mcp), local only (remote.py does not offer it). buddie checks the report
    itself; no argument carries a receipt."""
    from buddie import chains, feedback as fb, receipts, repair, trace as tr
    if refused := _unknown(args, "feedback_start"):
        return refused
    text, name = _report(args)
    limit = fb.check_limit(args.get("iteration_limit", fb.DEFAULT_LIMIT))
    options = check_options(args)
    got = repair.reverify(text, name=name, **_checking(options))
    records, first = tr.start(got, iteration_limit=limit, requirements=args.get("requirements"))
    try:  # the chain's directory, whole or not at all (buddie/chains.py)
        chains.create(first["chain"], records, options)
    except chains.ChainError as error:
        return dict(_refused(error)[0], chain=first["chain"]), True
    return {"chain": first["chain"], "feedback": first, "receipt_line": receipts.line(receipts.v1(got)),
            "state": _chain_state(tr.replay(records)), "basis": "server"}, False


def feedback_resolve(args: dict) -> tuple[dict, bool]:
    """One iteration of a chain from feedback_start: the corrected text is checked here with the chain's own options
    (the caller cannot pass weaker ones), repair.resolve decides, and the longer trace is committed only if the chain
    is still the one read (buddie/chains.py): one submission per feedback, whatever runs at the same time."""
    from buddie import chains, receipts, repair, trace as tr
    if refused := _unknown(args, "feedback_resolve"):
        return refused
    original, corrected = args.get("original_text"), args.get("corrected_text")
    for key, value in (("original_text", original), ("corrected_text", corrected)):
        if not isinstance(value, str) or len(value) > MAX_REPORT_BYTES:
            raise ValueError(f"{key} is a text of at most {MAX_REPORT_BYTES // 2**20} MiB")
    feedback, sub = args.get("feedback"), args.get("submission")
    try:
        read = chains.load(args.get("chain"))
        repair.admit(read.state, feedback, sub, original=original)  # refused before anything is checked or fetched
        got = repair.reverify(corrected, name="corrected", **_checking(read.options))
        result = repair.resolve(read.records, feedback, sub, original=original, corrected=corrected, assessment=got)
        chains.commit(read, result.records, lambda newer: repair.admit(newer, feedback, sub, original=original))
    except (chains.ChainError, repair.SubmissionError) as error:
        return _refused(error)
    return {"decision": result.decision, "feedback": result.feedback, "receipt_line": receipts.line(receipts.v1(got)),
            "state": _chain_state(tr.replay(result.records)), "basis": read.basis}, False


def feedback_accept(args: dict) -> tuple[dict, bool]:
    """The hand-in boundary (repair.accept): a chain's verified covers its last accepted text only. A refusal is the
    tool's answer, not an error; basis says whether the chain was read against this server's memory or from the
    agent-writable files alone (after a restart), and an acceptance is no stronger than that."""
    from buddie import chains, repair
    if refused := _unknown(args, "feedback_accept"):
        return refused
    final = args.get("final_text")
    if not isinstance(final, str) or len(final) > MAX_REPORT_BYTES:
        raise ValueError(f"final_text is a text of at most {MAX_REPORT_BYTES // 2**20} MiB")
    try:
        read = chains.load(args.get("chain"))
    except chains.ChainError as error:
        return _refused(error)
    return dict(repair.accept(read.records, final), chain=read.chain, basis=read.basis), False


HANDLERS = {"verify_report": verify_report, "snap": snap, "source_text": source_text, "summary": summary,
            "environment_snapshot": environment_snapshot, "feedback_start": feedback_start,
            "feedback_resolve": feedback_resolve, "feedback_accept": feedback_accept}

# MCP tool annotations (clients and app directories ask for them): nothing here changes the user's data; the
# fetching tools reach the open web, summary only reads this machine's journal
_ANNOTATIONS = {
    "verify_report": {"title": "Verify a report", "openWorldHint": True},
    "snap": {"title": "Snapshot pages", "openWorldHint": True},
    "source_text": {"title": "Read a snapshot", "openWorldHint": False},
    "summary": {"title": "Subagent summary", "openWorldHint": False},
    "environment_snapshot": {"title": "Observe this machine (granted categories)", "openWorldHint": False},
    # these write only their chain's files in buddie's state dir; a second call is not the first (one answer each)
    "feedback_start": {"title": "Start verification feedback", "openWorldHint": True, "readOnlyHint": False,
                       "idempotentHint": False},
    "feedback_resolve": {"title": "Resolve verification feedback", "openWorldHint": True, "readOnlyHint": False,
                         "idempotentHint": False},
    "feedback_accept": {"title": "Accept a final report from a feedback chain", "openWorldHint": False},
}
for _tool in TOOLS:
    _tool["annotations"] = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                            **_ANNOTATIONS[_tool["name"]]}


def handle(msg: dict, handlers: dict | None = None) -> dict | None:
    """The response to one JSON-RPC message; None for notifications. handlers: the tool set (remote.py's is
    narrower)."""
    handlers = HANDLERS if handlers is None else handlers
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None
    try:
        if method == "initialize":
            asked = (msg.get("params") or {}).get("protocolVersion")
            result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "buddie", "version": __version__},
                      "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            name = params.get("name")
            if name not in handlers:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
            try:
                data, is_error, *note = handlers[name](params.get("arguments") or {})
            except Exception as error:  # a tool failure is a result the model can read, not a protocol error
                data, is_error, note = {"error": f"{type(error).__name__}: {error}"}, True, []
            text = json.dumps(data, ensure_ascii=False, indent=1)
            if name == "verify_report" and not is_error:
                from buddie import receipts
                v1 = data.get("predicateType") == receipts.V1
                first = receipts.line(data) if v1 else data["predicate"]["line"]
                if not v1 and (params.get("arguments") or {}).get("detail", "concise") != "full":
                    text = concise(data)  # the whole receipt stays the structured result
                text = first + "\n" + "".join(f"{n}\n" for n in note if n) + text
            elif name in ("feedback_start", "feedback_resolve") and not is_error:
                text = data["receipt_line"] + "\n" + text
            elif name == "feedback_accept" and not is_error:
                verdict = "accepted" if data["accepted"] else f"refused ({data['reason']})"
                text = (f"buddie feedback: final report {verdict}; chain {data['disposition']}, "
                        f"basis {data['basis']}") + "\n" + text
            elif name == "summary" and not is_error:
                text = data["text"] + "\n" + text
            elif name == "environment_snapshot" and not is_error and data.get("format", "").endswith("diagnostics-v1"):
                from buddie import diagnostics
                text = "\n".join(diagnostics.lines(data)) + "\n" + text
            result = {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": is_error}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as error:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(error)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None) -> int:
    # MCP stdio is UTF-8 on every OS: read stdin's bytes, not sys.stdin, which decodes with the locale's code page
    # (cp1251, cp1252 on Windows) and garbled ⚓, «» and Cyrillic in 2.0.0. stdout is UTF-8 from cli.main.
    stdin, stdout = stdin or getattr(sys.stdin, "buffer", sys.stdin), stdout or sys.stdout
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        except UnicodeDecodeError:  # one bad message, not the end of the server; a fixed message, not codec details
            reply = {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": "Invalid UTF-8 in JSON-RPC request"}}
        except json.JSONDecodeError as error:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(error)}}
        else:
            reply = handle(msg) if isinstance(msg, dict) else {
                "jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "batches are not supported"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
