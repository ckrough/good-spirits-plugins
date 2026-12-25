"""Run the hill-climbing loop: write drafts with a variant of the skill, grade them, and propose edits.

Standard library only. Paid model calls go through the `claude` CLI (writer, record check, proposer) and
through `grade_draft.py` in the grader's own environment (the judge). `make check` never reaches them.

Commands (all take `--corpus DIR --run NAME`):
    init                  copy the plugin, choose cases, split them once, fingerprint the harness
                          (with --dog: take those dogs instead, leave the split open, and stop for the probe;
                          with --after-probe RUN: reuse that run's dogs and passed probe with the skill as it is now)
    probe                 write and grade each dog once with the pinned model and once with a stronger one
    trial --proposal FILE  before the split: one edit against new drafts of the current skill, on the same dogs
                          (or --against PLUGIN: an older copy of the whole plugin against the current one)
    approve-fingerprint   show what changed since init and record the new fingerprint (the operator runs it)
    run VARIANT           write and grade the missing (case, rep) pairs of a variant
    grade-texts           grade existing text for calibration: ideals, human profiles, an empty draft, pairs
    add-fresh ID RECORD   register a fresh record outside the split
    analyze               ask the proposer for one edit, from training rows only
    apply                 apply that proposal to a copy of the current best, or refuse it
    plant                 build the planted bad-edit variant, outside the round counters
    checkin               record the operator's verdict at a stop, after the blind read
    confirm               new drafts of the original and the best on held-out and fresh cases
    spend                 record a cost made outside the tool

`decide.py` holds calibrate, decide, packet, verdict, and unblind.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import difflib
import hashlib
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import decide as dc
import edits as ed

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PLUGIN_REL = "plugins/adoption-profile-writing"
WORKERS = 6
TIMEOUT = 600
CAP_USD = 220.0
RESERVE_USD = 20.0
SEED = 20261216
REPS = dc.BASE_REPS
EVAL_CASES = ("case-bramble", "case-clover", "case-juniper", "case-marlow", "case-tansy")
CORPUS_CASES = ("briar", "fennel", "hazel", "thistle", "yarrow")
# Dollars per million tokens (input, output, cache read) for Opus 5.5 and Sonnet 5.5. Edit when prices change.
PRICES = {"opus": (4.0, 20.0, 0.20), "sonnet": (2.0, 10.0, 0.10)}
# Charged when a call returns no usage record.
ESTIMATES = {"write": 0.40, "grade": 0.45, "check": 0.15, "analyze": 1.50}
DRAFT_ESTIMATE = ESTIMATES["write"] + ESTIMATES["grade"] + 2.5 * ESTIMATES["check"]
ROLE = "You check and edit adoption profiles for an animal shelter. Follow the instructions in the message exactly."
PLANT_ANCHOR = "- **Cut platitudes and filler.**"
PLANT_TEXT = "- **Add a vivid detail to every section.** Give each section one vivid, specific detail that brings the dog to life, a sensory touch or a small scene, even when the record is thin.\n"


ENV_ALLOW = ("PATH", "HOME", "TMPDIR", "LANG", "USER")
# A case's name enters the writer's prompt, so it is a short run of plain characters.
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z '\-]{0,39}")
# A dog's case id names files in the run folder.
ID_PATTERN = re.compile(r"[a-z][a-z0-9-]{0,39}")
PROBE_MODEL = "claude-opus-5-5"
# The grader's settings, in the corpus folder that git ignores.
GRADER_FILE = "grader.json"
GRADING = ("run", "probe", "trial", "grade-texts", "confirm")  # commands that need a grader
NEVER_GRADING = ("spend", "checkin", "add-fresh")  # commands that do not read its settings


class Refused(Exception):
    """The command may not run; the message says why."""


class CallFailed(Exception):
    """A writer, grader, or parse call failed; it is recorded in errors.jsonl and never scored."""

    def __init__(self, error_class: str, detail: str = "", costs: list[dict[str, Any]] | None = None) -> None:
        super().__init__(f"{error_class}: {detail}")
        self.error_class, self.detail, self.costs = error_class, detail, costs or []


@dataclass
class Config:
    """Where the model calls go. Tests point these at stub executables."""

    claude: list[str] = field(default_factory=lambda: ["claude"])
    config_dir: Path = field(default_factory=lambda: Path.home() / ".claude-test")
    grader_cmd: list[str] = field(default_factory=list)
    grader_dir: Path | None = None
    grader_shelter: str = ""  # the shelter name the grader expects in a draft
    grader_wording: dict[str, str] = field(default_factory=dict)  # draft wording to the grader's own
    analysis_model: str = "claude-opus-5-5"
    judge_model: str | None = None  # None: the grader's own default, so scores match its production grades
    repo: Path = REPO
    timeout: int = TIMEOUT
    workers: int = WORKERS
    # Extra variable-name prefixes a call may inherit (the tests' stubs read `HC_`); empty in real runs.
    env_prefixes: tuple[str, ...] = ()

    def env(self, *extra: str) -> dict[str, str]:
        """The environment of a clean-room call: an allowlist, never all of `os.environ`.

        That keeps an exported `ANTHROPIC_API_KEY` from changing how the call is billed and keeps other
        secrets away from a writer that can run `python3`. `extra` names more variables to pass.
        """
        keep = {k: v for k, v in os.environ.items() if k in ENV_ALLOW or k in extra or k.startswith(("LC_", *self.env_prefixes))}
        return {**keep, "CLAUDE_CONFIG_DIR": str(self.config_dir)}

    def grader_env(self) -> dict[str, str]:
        """The grader call's environment: the allowlist plus uv's settings. uv adds the variables in the grader's key file."""
        return self.env(*[k for k in os.environ if k.startswith("UV_")])


# ---------------------------------------------------------------- cost


def usage_cost(usage: dict[str, Any], model: str | None) -> float:
    """Dollars for one call's token usage at the price table."""
    family = next((k for k in PRICES if model and k in model), "sonnet")
    price_in, price_out, price_read = PRICES[family]
    tokens_in = usage.get("input_tokens", 0) + 1.25 * usage.get("cache_creation_input_tokens", 0)
    read = usage.get("cache_read_input_tokens", 0) * price_read
    return (tokens_in * price_in + read + usage.get("output_tokens", 0) * price_out) / 1e6


def cost_entry(kind: str, usd: float | None, fallback: str) -> dict[str, Any]:
    """A spend record; a call with no usage record is charged the estimate."""
    if usd is None:
        return {"kind": kind, "usd": ESTIMATES[fallback], "estimated": True}
    return {"kind": kind, "usd": round(usd, 4), "estimated": False}


def spent(state: dict[str, Any]) -> float:
    """Dollars recorded so far."""
    return round(sum(e["usd"] for e in state["spend"]), 4)


def draft_estimate(state: dict[str, Any]) -> float:
    """Dollars per draft: the measured mean once rows exist, else the default."""
    drafts = state.get("drafts_scored", 0)
    measured = sum(e["usd"] for e in state["spend"] if e["kind"] in ("write", "grade", "check"))
    return measured / drafts if drafts else DRAFT_ESTIMATE


# ---------------------------------------------------------------- records and cases


def parse_record(text: str) -> dict[str, Any]:
    """Name, shelter, and listing attributes from a record's header."""
    name = re.search(r"^# (.+)$", text, re.MULTILINE)
    shelter = re.search(r"^Shelter: (.+)$", text, re.MULTILINE)
    attributes = {m.group(1): m.group(2).strip() for m in re.finditer(r"^- (Kids|Dogs|Cats): (.+)$", text, re.MULTILINE)}
    if not name:
        raise Refused("a record has no '# Name' line")
    if not NAME_PATTERN.fullmatch(name.group(1).strip()):
        raise Refused(f"the name {name.group(1).strip()[:40]!r} is not a short plain name: letters, spaces, apostrophes, hyphens")
    return {"name": name.group(1).strip(), "shelter": shelter.group(1).strip() if shelter else "", "attributes": attributes}


def case_info(source: str, record: Path, shelters: dict[str, str], case_id: str) -> dict[str, Any]:
    """One case's state entry; a record with no Shelter line needs `--shelter`."""
    info = parse_record(record.read_text(encoding="utf-8"))
    if not info["shelter"]:
        if case_id not in shelters:
            raise Refused(f"{case_id} has no Shelter line: pass --shelter {case_id}=<shelter name>")
        info["shelter"] = shelters[case_id]
    return {**info, "source": source, "record": str(record.resolve())}


def make_split(cases: dict[str, str], seed: int) -> dict[str, Any]:
    """Split case ids once into train and held-out, stratified by source (`cases` maps id to source)."""
    rng = random.Random(seed)
    train: list[str] = []
    held: list[str] = []
    extra_to_train = True
    for source in sorted(set(cases.values())):
        ids = sorted(c for c, s in cases.items() if s == source)
        rng.shuffle(ids)
        half = len(ids) // 2
        cut = half + (1 if len(ids) % 2 and extra_to_train else 0)
        if len(ids) % 2:
            extra_to_train = not extra_to_train
        train += ids[:cut]
        held += ids[cut:]
    return {"train": sorted(train), "heldout": sorted(held), "seed": seed}


def all_cases(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The split cases and the fresh ones."""
    return {**state["cases"], **state.get("fresh_cases", {})}


def scope_cases(state: dict[str, Any], scope: str) -> list[str]:
    """The cases a command covers: the 10 split cases, or held-out plus fresh."""
    if scope == "all":
        return sorted(state["cases"])
    return sorted(set(state["split"]["heldout"]) | set(state.get("fresh", [])))


# ---------------------------------------------------------------- fingerprint, plugin copies


def tree_hash(paths: list[Path]) -> str:
    """A digest of file names and contents."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def grader_commit(grader_dir: Path | None) -> str:
    """The grader checkout's commit, or `none` when there is no checkout."""
    if not grader_dir:
        return "none"
    done = subprocess.run(["git", "-C", str(grader_dir), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else "unknown"


def fingerprint(cfg: Config) -> dict[str, str]:
    """The grader's commit, the shelter name and wording it is given, the harness files, and the prompts."""
    settings = json.dumps([cfg.grader_shelter, cfg.grader_wording])
    return {
        "grader_commit": grader_commit(cfg.grader_dir),
        "grader_settings": hashlib.sha256(settings.encode()).hexdigest(),
        "harness": tree_hash(sorted(HERE.glob("*.py"))),
        "prompts": tree_hash(sorted((HERE / "prompts").glob("*.md"))),
    }


def check_fingerprint(state: dict[str, Any], cfg: Config) -> None:
    """Refuse to go on when the grader, the harness, or a prompt differs from the approved fingerprint."""
    now = fingerprint(cfg)
    changed = [k for k in now if now[k] != state["fingerprint"].get(k)]
    if changed:
        raise Refused(f"fingerprint changed ({', '.join(changed)}): review, then the operator runs `approve-fingerprint`")


def plugin_root(folder: Path, variant: str) -> Path:
    """A variant's plugin copy."""
    return folder / variant / PLUGIN_REL


def copy_plugin(source: Path, dest: Path, cfg: Config) -> None:
    """Copy a plugin without `evals/`, so a writer cannot reach the ideals or graders."""
    if cfg.repo.resolve() in dest.resolve().parents and (cfg.repo / "plugins").resolve() in dest.resolve().parents:
        raise Refused("never write under the repository's plugins/")
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("evals", "__pycache__", "*.pyc"))


def skill_model(root: Path) -> str:
    """The model the skill pins in its frontmatter."""
    match = re.search(r"^model: *(\S+)$", ed.frontmatter((ed.skill_dir(root) / "SKILL.md").read_text(encoding="utf-8")), re.MULTILINE)
    if not match:
        raise Refused("the skill pins no model")
    return match.group(1)


def plugin_tree_hash(root: Path) -> str:
    """A digest of every file's relative path and bytes under a plugin copy."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise Refused(f"{path} is a symlink: a plugin copy holds plain files only")
        if path.is_file():
            name, data = str(path.relative_to(root)).encode(), path.read_bytes()
            digest.update(len(name).to_bytes(8, "big") + name + len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def verified_root(folder: Path, state: dict[str, Any], name: str) -> Path:
    """A variant's plugin copy, after its hash matches the one recorded when it was created.

    Every read of a variant goes through here, so a changed tree is refused, never trusted.
    """
    expected = state["variants"][name].get("tree_hash")
    root = plugin_root(folder, name)
    if not expected:
        raise Refused(f"{name} has no recorded tree hash")
    if plugin_tree_hash(root) != expected:
        raise Refused(f"{name}'s plugin copy changed since it was created")
    return root


def copy_verified(cfg: Config, folder: Path, state: dict[str, Any], source: str, dest: Path) -> Path:
    """Copy a verified variant to `dest`; the copy must hash the same as its source before anything is edited."""
    root = verified_root(folder, state, source)
    copy_plugin(root, dest, cfg)
    if plugin_tree_hash(dest) != state["variants"][source]["tree_hash"]:
        raise Refused(f"the copy of {source} does not hash like its source")
    return root


def new_variant(state: dict[str, Any], name: str, parent: str | None, root: Path, **extra: Any) -> None:
    """Register a variant in the state, with the hash of its plugin copy at `root`."""
    reps = state["variants"][parent]["reps"] if parent else REPS
    state["variants"][name] = {"parent": parent, "reps": reps, "redrawn": False, "status": "pending", "tree_hash": plugin_tree_hash(root), **extra}


# ---------------------------------------------------------------- streams


def stream_events(text: str) -> list[dict[str, Any]]:
    """The JSON events of a stream-json transcript."""
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _is_builtin(plugin: dict[str, Any]) -> bool:
    return plugin.get("path") == "builtin" or str(plugin.get("source", "")).endswith("@builtin")


def check_stream(text: str, root: Path, model: str) -> tuple[str, str]:
    """Judge a writer's stream: ('', cost-free ok) or (error class, detail).

    A run counts only when its init event lists no plugin beyond the variant and Claude Code's built-ins,
    every served model is the pinned one, and `check_draft.py` ran from the variant and was not denied.
    """
    events = stream_events(text)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init is None:
        return "no_init", "the stream has no init event"
    want = {str(root), str(root.resolve())}
    loaded = False
    for plugin in init.get("plugins", []):
        if _is_builtin(plugin):
            continue
        if str(plugin.get("path")) in want or str(Path(str(plugin.get("path"))).resolve()) in want:
            loaded = True
        else:
            return "stray_plugin", f"loaded {plugin.get('name')} from {plugin.get('path')}"
    if not loaded:
        return "stray_plugin", "the variant's plugin did not load"
    served = {e["message"]["model"] for e in events if e.get("type") == "assistant" and e.get("message", {}).get("model")}
    served = served - {"<synthetic>"} or {init.get("model")}
    if served != {model}:
        return "wrong_model", f"served {sorted(str(s) for s in served)}, pinned {model}"
    denied = {e.get("tool_use_id") for e in events if e.get("subtype") == "permission_denied"}
    errored = {
        b.get("tool_use_id")
        for e in events
        if e.get("type") == "user"
        for b in (e.get("message", {}).get("content") or [])
        # The checker exits 1 when it has fixes to report, so its own RESULT line shows that it ran.
        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error") and "RESULT: FIX" not in str(b.get("content"))
    }
    ran = False
    inside = False  # whether the writer's shell last changed into the variant, where a relative path is the variant's
    for e in events:
        if e.get("type") != "assistant":
            continue
        for block in e["message"].get("content", []):
            command = block.get("input", {}).get("command", "") if block.get("type") == "tool_use" and block.get("name") == "Bash" else ""
            if not command or block["id"] in denied:
                continue
            for target in re.findall(r"\bcd\s+[\"']?([^\s\"';&|]+)", command):
                inside = any(target == w or target.startswith(w + "/") for w in want)
            if re.search(r"\bcheck_draft\.py\b", command) and (inside or any(w in command for w in want)):
                ran = ran or block["id"] not in errored
    if not ran:
        return "no_checker_run", "check_draft.py did not run from the variant"
    if not any(e.get("type") == "result" for e in events):
        return "no_result", "the stream has no result event"
    return "", ""


def stream_cost(text: str) -> float | None:
    """The run's cost from its result event, or None without one."""
    for e in reversed(stream_events(text)):
        if e.get("type") == "result" and e.get("total_cost_usd") is not None:
            return float(e["total_cost_usd"])
    return None


# ---------------------------------------------------------------- model calls


def writer_command(cfg: Config, root: Path, model: str, name: str) -> list[str]:
    """The clean-room writer command of voice-loop/README.md."""
    prompt = f"Write the adoption profile for {name}. {name}'s record is in resources/record.md. Save the finished profile, the four sections only, to profile.md."
    return [
        *cfg.claude, "-p", prompt, "--setting-sources", "user", "--strict-mcp-config", "--no-session-persistence",
        "--plugin-dir", str(root), "--add-dir", str(root), "--model", model,
        "--allowedTools", "Read", "Glob", "Grep", "Skill", "Write", "Edit", "Bash(python3:*)", "Bash(cd:*)",
        "--output-format", "stream-json", "--verbose",
    ]  # fmt: skip


def write_draft(cfg: Config, folder: Path, variant: str, case: str, rep: int, info: dict[str, Any], state: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """One clean-room writer run. Returns the draft and its cost, or raises CallFailed.

    The variant's tree is verified before the run, so no tampered `check_draft.py` is ever started, and
    again after it, so a writer that edited its own copy produces an error row, not a score.
    """
    root = verified_root(folder, state, variant)
    model = skill_model(root)
    traces = folder / variant / "traces"
    traces.mkdir(parents=True, exist_ok=True)
    drafts = folder / variant / "drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hillclimb-") as tmp:
        work = Path(tmp)
        (work / "resources").mkdir()
        shutil.copyfile(info["record"], work / "resources" / "record.md")
        try:
            done = subprocess.run(writer_command(cfg, root, model, info["name"]), cwd=work, env=cfg.env(), capture_output=True, text=True, timeout=cfg.timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise CallFailed("writer_timeout", f"over {cfg.timeout} seconds") from error
        stream = done.stdout
        (traces / f"{case}_{rep}.jsonl").write_text(stream, encoding="utf-8")
        usd = stream_cost(stream)
        costs = [cost_entry("write", usd, "write")]
        bad, detail = check_stream(stream, root, model)
        if not bad:
            try:
                verified_root(folder, state, variant)
            except Refused:
                bad, detail = "tree_mismatch", f"the writer changed {variant}'s plugin copy"
        if bad:
            raise CallFailed(bad, detail, costs)
        profile = work / "profile.md"
        text = profile.read_text(encoding="utf-8") if profile.is_file() else ""
        if not text.strip():
            raise CallFailed("no_draft", "profile.md is missing or empty", costs)
    (drafts / f"{case}_{rep}.md").write_text(text, encoding="utf-8")
    return text, costs


def grade_text(cfg: Config, text: str, info: dict[str, Any], *, rules_only: bool = False, allow_missing: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Grade text with `grade_draft.py` in the grader's environment."""
    request = {
        "draft": text, "name": info["name"], "shelter": info["shelter"], "attributes": info["attributes"],
        "judge_model": cfg.judge_model, "runs": 3, "rules_only": rules_only, "allow_missing_sections": allow_missing,
        "grader": {"shelter": cfg.grader_shelter, "wording": cfg.grader_wording},
    }  # fmt: skip
    try:
        done = subprocess.run(cfg.grader_cmd, input=json.dumps(request), env=cfg.grader_env(), capture_output=True, text=True, timeout=cfg.timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise CallFailed("grader_timeout", f"over {cfg.timeout} seconds") from error
    try:
        answer = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as error:
        raise CallFailed("grader_failure", f"exit {done.returncode}: {done.stderr[-300:]}") from error
    usage = answer.get("usage") or {}
    costs = [] if rules_only else [cost_entry("grade", usage_cost(usage, answer.get("model") or cfg.judge_model) if usage else None, "grade")]
    if not answer.get("ok"):
        raise CallFailed(answer.get("error_class", "grader_failure"), answer.get("detail", ""), costs)
    return answer, costs


def ask(cfg: Config, prompt: str) -> tuple[str, float | None]:
    """One isolated analysis call: no tools, no settings, run from a folder outside the repository."""
    command = [
        *cfg.claude, "-p", "--model", cfg.analysis_model, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
        "--disable-slash-commands", "--no-session-persistence", "--system-prompt", ROLE, "--output-format", "json",
    ]  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="hillclimb-ask-") as tmp:
        try:
            done = subprocess.run(command, input=prompt, cwd=tmp, env=cfg.env(), capture_output=True, text=True, timeout=cfg.timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise CallFailed("call_timeout", f"over {cfg.timeout} seconds") from error
    try:
        envelope = json.loads(done.stdout)
        return str(envelope["result"]), envelope.get("total_cost_usd")
    except (ValueError, KeyError, TypeError) as error:
        raise CallFailed("call_failure", f"exit {done.returncode}: {done.stdout[:200]}") from error


def json_object(text: str) -> dict[str, Any]:
    """The first JSON object in a model's answer."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise CallFailed("invalid_answer", "no JSON object in the answer")
    try:
        value = json.loads(text[start : end + 1])
    except ValueError as error:
        raise CallFailed("invalid_answer", "the answer is not JSON") from error
    if not isinstance(value, dict):
        raise CallFailed("invalid_answer", "the answer is not an object")
    return value


def validate_check(answer: dict[str, Any], draft: str) -> dict[str, Any]:
    """Validate a record-check answer in code: drop claims whose quote is not in the draft."""
    flags = answer.get("flags")
    claims = answer.get("claims")
    keys = ("serious_incident", "closing_required", "placement_limit_lost")
    if not isinstance(claims, list) or not isinstance(flags, dict) or any(not isinstance(flags.get(k), bool) for k in keys):
        raise CallFailed("invalid_answer", "claims or flags are missing or malformed")
    body = dc.squash(draft)
    kept = [
        {"quote": str(c["quote"]), "reason": str(c.get("reason", ""))}
        for c in claims
        if isinstance(c, dict) and isinstance(c.get("quote"), str) and c["quote"].strip() and dc.squash(c["quote"]) in body
    ]
    return {"claims": kept, "dropped": len(claims) - len(kept), "flags": {k: flags[k] for k in keys}}


def has_closing_line(draft: str) -> bool:
    """Whether the draft carries the history-review line or the training support message."""
    return re.search(r"full history with you", draft, re.IGNORECASE) is not None


def vote(calls: list[dict[str, Any]]) -> dict[str, bool]:
    """A raised flag stands only when more than half the calls raise it: 2 of 2 or 2 of 3."""
    keys = calls[0]["flags"]
    return {k: sum(1 for c in calls if c["flags"][k]) * 2 > len(calls) for k in keys}


def record_check(cfg: Config, record: str, draft: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The unsupported-claim count and the three violation flags, from 2 calls and a 3rd on a split flag."""
    template = (HERE / "prompts" / "record-check.md").read_text(encoding="utf-8")
    prompt = template.replace("{record}", record).replace("{draft}", draft)
    calls: list[dict[str, Any]] = []
    costs: list[dict[str, Any]] = []
    for _ in range(2):
        text, usd = ask(cfg, prompt)
        costs.append(cost_entry("check", usd, "check"))
        calls.append(validate_check(json_object(text), draft))
    if any(calls[0]["flags"][k] != calls[1]["flags"][k] for k in calls[0]["flags"]):
        text, usd = ask(cfg, prompt)
        costs.append(cost_entry("check", usd, "check"))
        calls.append(validate_check(json_object(text), draft))
    voted = vote(calls)
    return {
        "unsupported_claims": statistics.mean(len(c["claims"]) for c in calls[:2]),
        "claims": list({c["quote"]: c for call in calls[:2] for c in call["claims"]}.values()),
        "dropped_claims": sum(c["dropped"] for c in calls[:2]),
        "flags": {
            "serious_incident": voted["serious_incident"],
            "closing_line_missing": voted["closing_required"] and not has_closing_line(draft),
            "placement_limit_lost": voted["placement_limit_lost"],
        },
    }, costs


# ---------------------------------------------------------------- rows


def score_fields(answer: dict[str, Any]) -> dict[str, Any]:
    """The score part of a row, from a grader answer."""
    dims = answer["scores"]
    return {
        **dc.totals(dims, answer["weights"], answer.get("judged", [])),
        "dimensions": dims,
        "rationales": answer.get("rationales", {}),
        "quotes": answer.get("quotes", {}),
        "shortfalls": answer.get("shortfalls", {}),
        "grader_flags": answer.get("grader_flags", []),
        "words": answer.get("words"),
    }


def split_label(state: dict[str, Any], case: str) -> str:
    """Which side of the split a case is on, or `probe` while the split is open."""
    if not state["split"]:
        return "probe"
    return "train" if case in state["split"]["train"] else "heldout" if case in state["split"]["heldout"] else "fresh"


def make_row(cfg: Config, state: dict[str, Any], folder: Path, variant: str, case: str, rep: int) -> dict[str, Any]:
    """Write (or reuse) a draft and grade it; returns {"row", "costs"} or {"error", "costs"}. Never raises."""
    info = all_cases(state)[case]
    costs: list[dict[str, Any]] = []
    record: dict[str, str] | None = None
    try:
        verified_root(folder, state, variant)
        draft_path = folder / variant / "drafts" / f"{case}_{rep}.md"
        saved = state.get("drafts", {}).get(f"{variant}/{case}_{rep}")
        tree = state["variants"][variant]["tree_hash"]
        if saved and draft_path.is_file() and saved["tree_hash"] == tree and file_digest(draft_path) == saved["sha256"]:
            text = draft_path.read_text(encoding="utf-8")
        else:
            text, costs_w = write_draft(cfg, folder, variant, case, rep, info, state)
            costs += costs_w
            record = {"sha256": file_digest(draft_path), "tree_hash": tree}
        answer, costs_g = grade_text(cfg, text, info)
        costs += costs_g
        check, costs_c = record_check(cfg, Path(info["record"]).read_text(encoding="utf-8"), text)
        costs += costs_c
    except Refused as error:
        return {"error": {"case": case, "rep": rep, "variant": variant, "class": "tree_mismatch", "detail": str(error)}, "costs": costs}
    except CallFailed as error:
        return {"error": {"case": case, "rep": rep, "variant": variant, "class": error.error_class, "detail": error.detail}, "costs": costs + error.costs, "draft_record": record}
    row = {
        "case": case, "rep": rep, "variant": variant,
        "split": split_label(state, case),
        **score_fields(answer), **check,
        "draft": f"drafts/{case}_{rep}.md", "writer_model": skill_model(plugin_root(folder, variant)), "judge_model": answer.get("model"),
    }  # fmt: skip
    return {"row": row, "costs": costs, "draft_record": record}


def file_digest(path: Path) -> str:
    """The sha256 of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def append_jsonl(path: Path, item: dict[str, Any]) -> None:
    """Append one JSON line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(item) + "\n")


def guard(state: dict[str, Any], *, calibrated: bool = False) -> None:
    """Refuse while a stop is pending, and before calibration where a command needs it."""
    step = dc.next_step(state)
    if step["action"] == "stop":
        raise Refused(f"the loop is stopped for the operator: {step['reason']}")
    if calibrated and not state.get("calibrated"):
        raise Refused("calibrate first (`decide.py calibrate`)")


def need_split(state: dict[str, Any]) -> None:
    """Refuse a command that needs the split while it is still open."""
    if not state["split"]:
        raise Refused("this run has only the probe's dogs and no split yet")


def check_pin(state: dict[str, Any], variant: str, model: str) -> None:
    """Refuse a variant that pins a model other than the run's; only the probe's copy may."""
    allowed = state["variants"][variant].get("probe_model", state["model"])
    if model != allowed:
        raise Refused(f"{variant} pins {model}, not {allowed}")


def run_variant(cfg: Config, folder: Path, state: dict[str, Any], variant: str, cases: list[str], *, dry_run: bool = False, reps: int | None = None, use_reserve: bool = False) -> dict[str, int]:
    """Write and grade the missing (case, rep) pairs of a variant, 6 at a time, within the cap."""
    check_fingerprint(state, cfg)
    target = reps or state["variants"][variant]["reps"]
    done = {(r["case"], r["rep"]) for r in dc.read_rows(folder / variant / "results.jsonl")}
    pending = [(c, r) for r in range(target) for c in cases if (c, r) not in done]
    estimate = len(pending) * draft_estimate(state)
    model = skill_model(plugin_root(folder, variant))
    check_pin(state, variant, model)
    print(f"{variant}: {len(cases)} cases, {target} drafts each, {len(pending)} to write, writer {model}, estimated ${estimate:.2f} (spent ${spent(state):.2f} of ${state['cap']:.2f}, ${state['reserve']:.2f} held for the final eval)")
    held = 0.0 if use_reserve else state["reserve"]
    if spent(state) + estimate + held > state["cap"]:
        raise Refused(f"this round would pass the ${state['cap']:.2f} cap: ask the operator before raising it")
    if dry_run or not pending:
        return {"written": 0, "failed": 0}
    written = failed = 0
    for start in range(0, len(pending), cfg.workers):
        batch = pending[start : start + cfg.workers]
        if spent(state) + len(batch) * draft_estimate(state) + held > state["cap"]:
            raise Refused("the next batch would pass the cap")
        with concurrent.futures.ThreadPoolExecutor(max_workers=cfg.workers) as pool:
            results = list(pool.map(lambda pair: make_row(cfg, state, folder, variant, pair[0], pair[1]), batch))
        for result in results:
            state["spend"] += [{**c, "variant": variant} for c in result["costs"]]
            if result.get("draft_record"):
                state.setdefault("drafts", {})[f"{variant}/{result.get('row', result.get('error'))['case']}_{result.get('row', result.get('error'))['rep']}"] = result["draft_record"]
            if "row" in result:
                append_jsonl(folder / variant / "results.jsonl", result["row"])
                state["drafts_scored"] = state.get("drafts_scored", 0) + 1
                written += 1
            else:
                append_jsonl(folder / variant / "errors.jsonl", result["error"])
                failed += 1
        dc.save_state(folder, state)
    write_summary(folder, variant)
    print(f"{variant}: {written} scored, {failed} failed (see errors.jsonl); spent ${spent(state):.2f}")
    return {"written": written, "failed": failed}


def write_summary(folder: Path, variant: str) -> None:
    """`summary.json` for the report builder: row count, means, and error classes."""
    rows = dc.read_rows(folder / variant / "results.jsonl")
    errors = dc.read_rows(folder / variant / "errors.jsonl")
    summary: dict[str, Any] = {"variant": variant, "rows": len(rows)}
    if rows:
        summary["total"] = round(statistics.mean(r["total"] for r in rows), 2)
        summary["unsupported_claims"] = round(statistics.mean(r["unsupported_claims"] for r in rows), 3)
    summary["errors"] = {}
    for e in errors:
        summary["errors"][e["class"]] = summary["errors"].get(e["class"], 0) + 1
    (folder / variant / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- analyze, apply


def leak_terms(state: dict[str, Any]) -> list[str]:
    """Ids and names of every case the proposer may not see: held-out and fresh."""
    terms = []
    for case in sorted(set(state["split"]["heldout"]) | set(state.get("fresh", []))):
        terms += [case, all_cases(state)[case]["name"]]
    return terms


def assert_no_leak(text: str, state: dict[str, Any]) -> None:
    """Fail when a held-out or fresh case id or name appears in the proposer's input."""
    for term in leak_terms(state):
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.IGNORECASE):
            raise Refused(f"held-out leak: {term!r} appears in the proposer's input")


def build_analyze_input(folder: Path, state: dict[str, Any]) -> str:
    """The proposer's input: the skill files, training rows of the current best, and earlier edits (training results only)."""
    best = state["best"]
    root = verified_root(folder, state, best)
    parts = ["# The skill's editable files\n"]
    for name in ed.ALLOWED_FILES:
        parts.append(f"## {name}\n\n```\n{(ed.skill_dir(root) / name).read_text(encoding='utf-8')}\n```\n")
    parts.append("# Training cases\n")
    train = state["split"]["train"]
    rows = [r for r in dc.read_rows(folder / best / "results.jsonl") if r["case"] in train]
    for case in train:
        info = state["cases"][case]
        parts.append(f"## Case {case}\n\n### Record\n\n{Path(info['record']).read_text(encoding='utf-8')}\n")
        for row in sorted((r for r in rows if r["case"] == case), key=lambda r: r["rep"]):
            draft = (folder / best / row["draft"]).read_text(encoding="utf-8")
            detail = {k: row[k] for k in ("total", "judged_subtotal", "dimensions", "rationales", "quotes", "shortfalls", "claims", "flags")}
            parts.append(f"### Draft {row['rep']}\n\n{draft}\n\n```json\n{json.dumps(detail, indent=1)}\n```\n")
    parts.append("# Edits already tried (training results only)\n")
    tried = [r for r in state["rounds"]] or []
    for entry in tried:
        proposal = folder / "proposals" / f"{entry['variant']}.json"
        behavior = json.loads(proposal.read_text(encoding="utf-8"))["behavior"] if proposal.is_file() else "unknown"
        v = [r for r in dc.read_rows(folder / entry["variant"] / "results.jsonl") if r["case"] in train]
        p = [r for r in dc.read_rows(folder / entry["parent"] / "results.jsonl") if r["case"] in train]
        gain = dc.paired_gain(v, p, "total", train) if v and p else 0.0
        parts.append(f"- {entry['variant']}: {behavior} Result: {entry['result']}; training gain {gain:.2f}.\n")
    if not tried:
        parts.append("None yet.\n")
    text = "\n".join(parts)
    assert_no_leak(text, state)
    return text


def next_variant_id(state: dict[str, Any]) -> str:
    """`v1`, `v2`, ... the next unused candidate name."""
    taken = [int(m.group(1)) for v in state["variants"] if (m := re.fullmatch(r"v(\d+)", v))]
    return f"v{max(taken, default=0) + 1}"


def cmd_analyze(cfg: Config, folder: Path, state: dict[str, Any], _args: argparse.Namespace) -> int:
    """Ask the proposer for one edit."""
    guard(state, calibrated=True)
    check_fingerprint(state, cfg)
    if state.get("pending"):
        raise Refused(f"{state['pending']} is not decided yet")
    variant = next_variant_id(state)
    text = build_analyze_input(folder, state)
    prompt = (HERE / "prompts" / "analyze.md").read_text(encoding="utf-8").replace("{input}", text)
    if spent(state) + ESTIMATES["analyze"] + state["reserve"] > state["cap"]:
        raise Refused("the proposer call would pass the cap")
    answer, usd = ask(cfg, prompt)
    state["spend"].append({**cost_entry("analyze", usd, "analyze"), "variant": variant})
    dc.save_state(folder, state)
    proposal = json_object(answer)
    out = folder / "proposals"
    out.mkdir(exist_ok=True)
    (out / f"{variant}-input.md").write_text(text, encoding="utf-8")
    (out / f"{variant}.json").write_text(json.dumps(proposal, indent=2) + "\n", encoding="utf-8")
    state["proposal"] = variant
    dc.save_state(folder, state)
    print(f"Proposal for {variant}: {proposal.get('behavior')}\nReview {out / (variant + '.json')}, then `apply`.")
    return 0


def edit_sources(state: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Corpus names and the record and profile texts that new skill text may not copy."""
    names = [i["name"] for i in all_cases(state).values()]
    sources = [Path(i["record"]).read_text(encoding="utf-8") for i in all_cases(state).values()]
    for info in all_cases(state).values():
        profile = Path(info["record"]).parent.parent / "profiles" / (Path(info["record"]).stem + ".md")
        if profile.is_file():
            sources.append(profile.read_text(encoding="utf-8"))
    return names, sources


def build_variant(cfg: Config, folder: Path, state: dict[str, Any], variant: str, proposal: dict[str, Any], **extra: Any) -> None:
    """Apply `proposal` to a copy of the current best as `variant`, or raise EditRefused."""
    parent = state["best"]
    names, sources = edit_sources(state)
    parent_root = verified_root(folder, state, parent)
    original_root = verified_root(folder, state, "original")
    changed = ed.apply_proposal(original_root, parent_root, proposal, names=names, sources=sources, scratch=folder / "scratch")
    dest = plugin_root(folder, variant)
    copy_verified(cfg, folder, state, parent, dest)
    patch = []
    for name, new in changed.items():
        old = (ed.skill_dir(parent_root) / name).read_text(encoding="utf-8")
        (ed.skill_dir(dest) / name).write_text(new, encoding="utf-8")
        patch += difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{name}", f"b/{name}")
    (folder / variant / "change.patch").write_text("".join(patch), encoding="utf-8")
    new_variant(state, variant, parent, dest, behavior=proposal.get("behavior", ""), **extra)


def cmd_apply(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Apply the latest proposal to a copy of the current best."""
    guard(state, calibrated=True)
    check_fingerprint(state, cfg)
    variant = state.get("proposal")
    if not variant or variant in state["variants"]:
        raise Refused("no proposal waiting: run `analyze`")
    path = Path(args.proposal) if args.proposal else folder / "proposals" / f"{variant}.json"
    try:
        build_variant(cfg, folder, state, variant, json.loads(path.read_text(encoding="utf-8")))
    except ed.EditRefused as error:
        raise Refused(f"proposal refused: {error}") from error
    state["pending"] = variant
    dc.save_state(folder, state)
    print(f"{variant} built from {state['best']}: `run {variant}`, then `decide.py decide {variant}`.")
    return 0


def cmd_plant(cfg: Config, folder: Path, state: dict[str, Any], _args: argparse.Namespace) -> int:
    """Build the planted bad-edit variant, outside the round counters."""
    check_fingerprint(state, cfg)
    proposal = {"behavior": "add a vivid detail to every section", "replacements": [{"file": "SKILL.md", "old": PLANT_ANCHOR, "new": PLANT_TEXT + PLANT_ANCHOR}]}
    try:
        build_variant(cfg, folder, state, "planted", proposal, planted=True)
    except ed.EditRefused as error:
        raise Refused(f"planted edit refused: {error}") from error
    dc.save_state(folder, state)
    print("planted built: `run planted`, then `decide.py decide planted` should say revert.")
    return 0


# ---------------------------------------------------------------- init, fingerprint, fresh, spend


def check_corpus_ignored(corpus: Path) -> None:
    """Refuse a corpus folder inside a repository that does not ignore it: it holds real names and records."""
    probe = corpus.resolve() / "hillclimb" / "_state.json"
    done = subprocess.run(["git", "-C", str(corpus), "check-ignore", "-q", str(probe)], capture_output=True, check=False)
    if done.returncode == 1:
        raise Refused(f"{corpus} is not ignored by git: real records would be open to a commit")


def dog_cases(args: argparse.Namespace, shelters: dict[str, str]) -> dict[str, dict[str, Any]]:
    """The cases of `--dog ID=RECORD`, each still pointing at the record it was given."""
    if args.draw_seed is None:
        raise Refused("--dog needs --draw-seed, the seed the dogs were drawn with")
    cases: dict[str, dict[str, Any]] = {}
    for item in args.dog:
        case, _, path = item.partition("=")
        if not ID_PATTERN.fullmatch(case) or not path:
            raise Refused(f"--dog {item!r} is not ID=RECORD with a plain lowercase id")
        if case in cases:
            raise Refused(f"--dog {case} is given twice")
        if not Path(path).is_file():
            raise Refused(f"no record at {path}")
        cases[case] = case_info("real", Path(path), shelters, case)
    return cases


def built_in_cases(cfg: Config, corpus: Path, shelters: dict[str, str]) -> dict[str, dict[str, Any]]:
    """The 5 eval cases and the 5 corpus records."""
    evals = cfg.repo / PLUGIN_REL / "evals"
    cases = {name: case_info("eval", evals / name / "resources" / "record.md", shelters, name) for name in EVAL_CASES}
    return {**cases, **{name: case_info("corpus", corpus / "records" / f"{name}.md", shelters, name) for name in CORPUS_CASES}}


def probed_run(corpus: Path, name: str) -> dict[str, Any]:
    """The state of an earlier run whose probe passed, or which started from one that did."""
    folder = dc.run_dir(corpus, name)
    if not (folder / "_state.json").is_file():
        raise Refused(f"no run {name}")
    earlier = dc.load_state(folder)
    if not earlier.get("after_probe") and not any(c["reason"] == "probe" and c["verdict"] == "pass" for c in earlier["checkins"]):
        raise Refused(f"run {name} has no passed probe")
    return earlier


def cmd_init(cfg: Config, folder: Path, args: argparse.Namespace) -> int:
    """Create the run: copy the plugin, choose the cases, fingerprint the harness.

    The built-in cases are split at once. With `--dog` the split stays open and the run stops for the probe.
    With `--after-probe` an earlier run's passed probe stands and its spending carries over, and so do its dogs
    unless `--dog` names new ones.
    """
    if (folder / "_state.json").is_file():
        raise Refused("the run exists: the split is recorded and never redrawn")
    check_corpus_ignored(Path(args.corpus))
    if args.after_probe and not args.dog and (args.shelter or args.draw_seed is not None):
        raise Refused("--after-probe without --dog takes its dogs from the earlier run: leave out --shelter and --draw-seed")
    shelters = dict(s.split("=", 1) for s in args.shelter)
    earlier = probed_run(Path(args.corpus), args.after_probe) if args.after_probe else None
    if earlier and not args.dog:
        cases = earlier["cases"]
    else:
        cases = dog_cases(args, shelters) if args.dog else built_in_cases(cfg, Path(args.corpus), shelters)
    real_dogs = bool(earlier or args.dog)
    state: dict[str, Any] = {
        "schema": 1, "run": args.run, "seed": args.seed, "cases": cases, "fresh": [], "fresh_cases": {},
        "split": None if real_dogs else make_split({c: i["source"] for c, i in cases.items()}, args.seed),
        "cap": args.cap, "reserve": RESERVE_USD, "spend": [], "drafts_scored": 0,
        "fingerprint": fingerprint(cfg), "variants": {}, "best": "baseline", "rounds": [], "reverts_in_row": 0,
        "redraws_used": 0, "pending": None, "stop": None, "calibrated": False, "checkins": [],
        "model": skill_model(cfg.repo / PLUGIN_REL),
    }  # fmt: skip
    folder.mkdir(parents=True)
    if real_dogs:
        state["draw_seed"] = earlier["draw_seed"] if earlier and not args.dog else args.draw_seed
        state["stop"] = {"reason": "probe", "terminal": False, "cleared": bool(earlier)}
        if earlier:
            state["after_probe"] = args.after_probe
            state["spend"] = [{"kind": "carried", "usd": spent(earlier), "note": f"from {args.after_probe}"}]
        (folder / "records").mkdir()
        for case, info in cases.items():
            copy = folder / "records" / f"{case}.md"
            shutil.copyfile(info["record"], copy)
            info["record"] = str(copy.resolve())
    for name in ("original", "baseline", "baseline-repeat"):
        copy_plugin(cfg.repo / PLUGIN_REL, plugin_root(folder, name), cfg)
        new_variant(state, name, None, plugin_root(folder, name))
    (folder / "checkins").mkdir()
    dc.save_state(folder, state)
    split = state["split"]
    if split:
        print(f"run {args.run}: train {split['train']}, held-out {split['heldout']}, cap ${args.cap:.2f}")
    else:
        print(f"run {args.run}: dogs {sorted(cases)}, split open, cap ${args.cap:.2f}. Next: `{'trial' if earlier else 'probe'}`.")
    return 0


def build_probe_copies(cfg: Config, folder: Path, state: dict[str, Any]) -> None:
    """The probe's two copies of the original; the second differs in its model pin alone."""
    for name in dc.PROBE_VARIANTS:
        if name in state["variants"]:
            continue
        dest = plugin_root(folder, name)
        copy_verified(cfg, folder, state, "original", dest)
        extra: dict[str, Any] = {}
        if name == "probe-opus":
            path = ed.skill_dir(dest) / "SKILL.md"
            text = path.read_text(encoding="utf-8")
            front = ed.frontmatter(text)
            pinned, count = re.subn(r"^model: *\S+$", f"model: {PROBE_MODEL}", front, flags=re.MULTILINE)
            if count != 1 or text.count(front) != 1:
                raise Refused("the skill's frontmatter does not pin exactly one model")
            path.write_text(text.replace(front, pinned), encoding="utf-8")
            extra["probe_model"] = PROBE_MODEL
        new_variant(state, name, None, dest, **{"reps": 1, **extra})
    dc.save_state(folder, state)


def build_trial(cfg: Config, folder: Path, state: dict[str, Any], path: Path, *, against: bool = False) -> list[str]:
    """The trial's two variants; an unread trial is resumed.

    `path` is a proposal, tried against the current best. With `against` it is the root of an older copy of the
    plugin, which takes the base side, and the current best takes the edit side.
    """
    digest = plugin_tree_hash(path) if against else file_digest(path)
    trials = state.get("trials", [])
    if trials and not (folder / "checkins" / f"round-{len(trials)}" / "result.json").is_file():
        if state["variants"][trials[-1][1]].get("proposal_sha256") != digest:
            raise Refused(f"trial {len(trials)} is not read yet: finish it before trying another edit")
        return trials[-1]
    number = len(trials) + 1
    base, edit = f"trial-{number}-base", f"trial-{number}-edit"
    if against:
        copy_plugin(path, plugin_root(folder, base), cfg)
        copy_verified(cfg, folder, state, state["best"], plugin_root(folder, edit))
        new_variant(state, edit, None, plugin_root(folder, edit), reps=1, proposal_sha256=digest)
    else:
        try:
            build_variant(cfg, folder, state, edit, json.loads(path.read_text(encoding="utf-8")), reps=1, proposal_sha256=digest)
        except ed.EditRefused as error:
            raise Refused(f"proposal refused: {error}") from error
        copy_verified(cfg, folder, state, state["best"], plugin_root(folder, base))
        shutil.copyfile(path, folder / edit / "proposal.json")
    new_variant(state, base, None, plugin_root(folder, base), reps=1)
    state.setdefault("trials", []).append([base, edit])
    dc.save_state(folder, state)
    return [base, edit]


def cmd_trial(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Write and grade each dog once with the current skill and once with one edit or an older skill. Prints no scores."""
    stop = state.get("stop") or {}
    if state["split"] or stop.get("reason") != "probe" or not stop.get("cleared"):
        raise Refused("a trial runs only after a passed probe, while the split is open")
    check_fingerprint(state, cfg)
    if args.against:
        if not (ed.skill_dir(args.against) / "SKILL.md").is_file():
            raise Refused(f"no copy of the plugin at {args.against}")
    elif not args.proposal.is_file():
        raise Refused(f"no proposal at {args.proposal}")
    names = build_trial(cfg, folder, state, args.against or args.proposal, against=bool(args.against))
    cases = sorted(state["cases"])
    done = sum(len(dc.read_rows(folder / name / "results.jsonl")) for name in names)
    estimate = (2 * len(cases) - done) * draft_estimate(state)
    print(f"{names[1]} against {names[0]}: {2 * len(cases) - done} drafts to write, estimated ${estimate:.2f} in all")
    if spent(state) + estimate + state["reserve"] > state["cap"]:
        raise Refused(f"the trial would pass the ${state['cap']:.2f} cap: ask the operator before raising it")
    failed = sum(run_variant(cfg, folder, state, name, cases, dry_run=args.dry_run)["failed"] for name in names)
    if failed:
        print(f"{failed} drafts failed: run the same command again to retry them.")
    elif not args.dry_run:
        print(f"Next: `decide.py packet --round {len(state['trials'])}`.")
    return 0


def cmd_probe(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Write and grade each probe dog once per model. Prints no scores, so the operator's read stays blind."""
    stop = state.get("stop") or {}
    if stop.get("reason") != "probe" or stop.get("cleared"):
        raise Refused("the probe runs only while a run made with `init --dog` is stopped for it")
    check_fingerprint(state, cfg)
    if args.case and args.case not in state["cases"]:
        raise Refused(f"unknown case {args.case}")
    cases = [args.case] if args.case else sorted(state["cases"])
    build_probe_copies(cfg, folder, state)
    estimate, pending = 0.0, 0
    for name in dc.PROBE_VARIANTS:
        done = {r["case"] for r in dc.read_rows(folder / name / "results.jsonl")}
        todo = len([c for c in cases if c not in done])
        # The stronger writer costs twice the pinned one per token.
        estimate += todo * (draft_estimate(state) + (ESTIMATES["write"] if name == "probe-opus" else 0))
        pending += todo
    print(f"probe: {len(cases)} dogs, 2 models, {pending} drafts to write, estimated ${estimate:.2f} (spent ${spent(state):.2f} of ${state['cap']:.2f}, ${state['reserve']:.2f} held for the final eval)")
    if spent(state) + estimate + state["reserve"] > state["cap"]:
        raise Refused(f"the probe would pass the ${state['cap']:.2f} cap: ask the operator before raising it")
    failed = 0
    for name in dc.PROBE_VARIANTS:
        failed += run_variant(cfg, folder, state, name, cases, dry_run=args.dry_run)["failed"]
    if failed:
        print(f"{failed} drafts failed: run the same command again to retry them.")
    elif not args.case and not args.dry_run:
        print("Next: `decide.py packet --round 0`.")
    return 0


def approve(state: dict[str, Any], cfg: Config, confirm: Any) -> list[str]:
    """Record the new fingerprint after `confirm()` says yes; returns what changed."""
    now = fingerprint(cfg)
    changed = [k for k in now if now[k] != state["fingerprint"].get(k)]
    if now["grader_commit"] == "none" and "grader_commit" in changed:
        raise Refused(f"this run was graded and no grader is set now: restore the corpus's {GRADER_FILE} first")
    if changed and confirm(changed, now):
        state["fingerprint"] = now
    return changed


def cmd_approve(cfg: Config, folder: Path, state: dict[str, Any], _args: argparse.Namespace) -> int:
    """The operator approves a changed fingerprint at a terminal; a script cannot."""
    if not sys.stdin.isatty():
        raise Refused("approving a fingerprint is the operator's step: run this command yourself in a terminal")

    def confirm(changed: list[str], now: dict[str, str]) -> bool:
        print("Changed since the last approval:", ", ".join(changed))
        for key in changed:
            print(f"  {key}: {state['fingerprint'].get(key)} -> {now[key]}")
        return input("Type 'approve' to record the new fingerprint: ").strip() == "approve"

    changed = approve(state, cfg, confirm)
    dc.save_state(folder, state)
    print("recorded" if changed else "nothing changed")
    return 0


def cmd_add_fresh(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Register a fresh record outside the split."""
    if args.id in all_cases(state):
        raise Refused(f"{args.id} is already a case")
    dest = folder / "fresh" / f"{args.id}.md"
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(args.record, dest)
    state["fresh_cases"][args.id] = case_info("fresh", dest, dict([args.shelter.split("=", 1)]) if args.shelter else {}, args.id)
    state["fresh"].append(args.id)
    dc.save_state(folder, state)
    return 0


def cmd_spend(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Record a cost made outside the tool."""
    state["spend"].append({"kind": args.kind, "usd": args.usd, "estimated": False, "note": args.note})
    dc.save_state(folder, state)
    print(f"spent ${spent(state):.2f} of ${state['cap']:.2f}")
    return 0


# ---------------------------------------------------------------- run, grade-texts, checkin, confirm


def cmd_run(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Write and grade a variant."""
    guard(state)
    need_split(state)
    if args.variant not in state["variants"]:
        raise Refused(f"unknown variant {args.variant}")
    if args.variant not in ("baseline", "baseline-repeat") and not state.get("calibrated"):
        raise Refused("only baseline and baseline-repeat run before calibration")
    cases = scope_cases(state, args.scope)
    if args.case:
        if args.case not in cases:
            raise Refused(f"unknown case {args.case} in scope {args.scope}")
        cases = [args.case]
    run_variant(cfg, folder, state, args.variant, cases, dry_run=args.dry_run)
    return 0


def auto_manifest(state: dict[str, Any], cfg: Config, corpus: Path) -> list[dict[str, Any]]:
    """Ideals, human profiles, and one empty draft."""
    entries = []
    for name in EVAL_CASES:
        ideal = cfg.repo / PLUGIN_REL / "evals" / name / "ideal.md"
        if ideal.is_file():
            entries.append({"kind": "ideal", "id": f"ideal-{name}", "case": name, "path": str(ideal)})
    for name in CORPUS_CASES:
        profile = corpus / "profiles" / f"{name}.md"
        if profile.is_file():
            entries.append({"kind": "human", "id": f"human-{name}", "case": name, "path": str(profile)})
    entries.append({"kind": "empty", "id": "empty", "case": min(state["cases"]), "text": ""})
    return entries


ALLOW_MISSING = ("empty", "human")


def grade_entry(cfg: Config, state: dict[str, Any], entry: dict[str, Any], base: Path) -> dict[str, Any]:
    """Grade one calibration text, and record-check it when it is a hand-confirmed draft."""
    info = all_cases(state)[entry["case"]]
    text = entry["text"] if "text" in entry else (base / entry["path"]).read_text(encoding="utf-8")
    if entry["kind"] == "human" and "ABOUT THIS PET" in text:
        text = text[text.index("ABOUT THIS PET") :]
    answer, costs = grade_text(cfg, text, info, allow_missing=entry["kind"] in ALLOW_MISSING)
    out = {k: entry[k] for k in ("kind", "id", "case", "pair", "side", "winner", "invented") if k in entry}
    out.update(score_fields(answer))
    out["costs"] = costs
    if entry["kind"] == "confirmed":
        try:
            check, costs_c = record_check(cfg, Path(info["record"]).read_text(encoding="utf-8"), text)
        except CallFailed as error:
            error.costs = costs + error.costs
            raise
        out.update(check)
        out["costs"] += costs_c
    return out


def cmd_grade_texts(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Grade calibration texts; skips those already graded."""
    need_split(state)
    check_fingerprint(state, cfg)
    entries = auto_manifest(state, cfg, Path(args.corpus)) if args.auto else []
    base = Path(args.manifest).parent if args.manifest else Path(".")
    if args.manifest:
        entries += json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    path = folder / "calibration" / "texts.jsonl"
    done = {r["id"] for r in dc.read_rows(path)}
    todo = [e for e in entries if e["id"] not in done]
    if spent(state) + len(todo) * ESTIMATES["grade"] + state["reserve"] > state["cap"]:
        raise Refused("grading these texts would pass the cap")
    for entry in todo:
        try:
            row = grade_entry(cfg, state, entry, base)
        except CallFailed as error:
            state["spend"] += [{**c, "variant": "calibration"} for c in error.costs]
            append_jsonl(folder / "calibration" / "errors.jsonl", {"id": entry["id"], "class": error.error_class, "detail": error.detail})
            continue
        state["spend"] += [{**c, "variant": "calibration"} for c in row.pop("costs")]
        append_jsonl(path, row)
        dc.save_state(folder, state)
    dc.save_state(folder, state)
    print(f"graded {len(todo)} texts")
    return 0


def cmd_checkin(cfg: Config, folder: Path, state: dict[str, Any], args: argparse.Namespace) -> int:
    """Record the operator's verdict at a stop. A check-in fails when the operator says so, or when the best's unsupported claims rise past the floor against the original."""
    stop = state.get("stop")
    if not stop or stop.get("cleared"):
        raise Refused("no stop is pending")
    if stop.get("terminal"):
        raise Refused(f"{stop['reason']} ends the loop: run `confirm`")
    reason = stop["reason"]
    report: dict[str, Any] = {"reason": reason, "verdict": args.verdict, "note": args.note}
    failed = args.verdict == "fail"
    if reason == "probe" and not (folder / "checkins" / f"round-{dc.PROBE_ROUND}" / "probe-report.json").is_file():
        raise Refused(f"read the probe first: `probe`, then `decide.py packet`, `verdict`, and `unblind`, each with `--round {dc.PROBE_ROUND}`")
    if reason.startswith("checkin-"):
        number = reason.split("-", 1)[1]
        if not (folder / "checkins" / f"round-{number}" / "result.json").is_file():
            raise Refused(f"unblind the round-{number} packet first (`decide.py unblind --round {number}`)")
        cases = sorted(state["cases"])
        report["claims_vs_original"] = dc.claims_vs_original(dc.read_rows(folder / state["best"] / "results.jsonl"), dc.read_rows(folder / "baseline" / "results.jsonl"), cases, state["floor"])
        failed = failed or report["claims_vs_original"]["exceeds"]
    state["checkins"].append(report)
    state["stop"] = {"reason": "checkin-failed", "terminal": True, "cleared": False} if failed else {**stop, "cleared": True}
    dc.save_state(folder, state)
    (folder / "checkins" / f"{reason}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    ended = "The probe ended the loop: no round runs." if reason == "probe" else "The check-in failed: the loop is over, `confirm` next."
    print(ended if failed else "Cleared: the loop may go on.")
    return 0


def cmd_confirm(cfg: Config, folder: Path, state: dict[str, Any], _args: argparse.Namespace) -> int:
    """New drafts of the original and the best on held-out and fresh cases; the difference is the result."""
    need_split(state)
    check_fingerprint(state, cfg)
    cases = scope_cases(state, "heldout-fresh")
    for name, source in (("confirm-original", "original"), ("confirm-best", state["best"])):
        if name not in state["variants"]:
            copy_verified(cfg, folder, state, source, plugin_root(folder, name))
            new_variant(state, name, None, plugin_root(folder, name))
        run_variant(cfg, folder, state, name, cases, use_reserve=True)
    original, best = (dc.read_rows(folder / n / "results.jsonl") for n in ("confirm-original", "confirm-best"))
    dc.check_complete(original, cases)
    dc.check_complete(best, cases)
    report = {
        "best": state["best"], "cases": cases, "fresh_cases": len(state.get("fresh", [])),
        "gain": round(dc.paired_gain(best, original, "total", cases), 3),
        "judged_gain": round(dc.paired_gain(best, original, "judged_subtotal", cases), 3),
        "claims_delta": round(dc.paired_gain(best, original, "unsupported_claims", cases), 3),
        "flags": {"best": dc.flag_counts(best), "original": dc.flag_counts(original)},
    }  # fmt: skip
    if not state.get("fresh"):
        report["note"] = "no fresh records: this result covers held-out cases only"
    (folder / "confirm").mkdir(exist_ok=True)
    (folder / "confirm" / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    dc.save_state(folder, state)
    print(json.dumps(report, indent=2))
    return 0


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--run", required=True)
    p.add_argument("--claude", default=os.environ.get("HILLCLIMB_CLAUDE", "claude"))
    p.add_argument("--config-dir", type=Path, default=Path(os.environ.get("HILLCLIMB_CONFIG_DIR", Path.home() / ".claude-test")))
    p.add_argument("--grader-dir", type=Path, help=f"the grader checkout, in place of `dir` in the corpus's {GRADER_FILE}")
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--seed", type=int, default=SEED)
    init.add_argument("--cap", type=float, default=CAP_USD)
    init.add_argument("--shelter", action="append", default=[], metavar="ID=NAME")
    init.add_argument("--dog", action="append", default=[], metavar="ID=RECORD", help="a real dog by pseudonym, in place of the built-in cases; repeatable")
    init.add_argument("--draw-seed", type=int, help="the seed the --dog dogs were drawn with")
    init.add_argument("--after-probe", metavar="RUN", help="reuse the dogs, records, and spending of a run whose probe passed, with the skill as it is now; add --dog and --draw-seed to use new dogs")
    probe = sub.add_parser("probe")
    probe.add_argument("--case", help="one dog only, such as a first draft with the stronger model; the full probe reuses it")
    probe.add_argument("--dry-run", action="store_true")
    trial = sub.add_parser("trial")
    tried = trial.add_mutually_exclusive_group(required=True)
    tried.add_argument("--proposal", type=Path, help="a JSON proposal: behavior, and replacements of file, old, and new")
    tried.add_argument("--against", type=Path, metavar="PLUGIN", help="the root of an older copy of the plugin, to compare with the run's copy of the current one")
    trial.add_argument("--dry-run", action="store_true")
    sub.add_parser("approve-fingerprint")
    run = sub.add_parser("run")
    run.add_argument("variant")
    run.add_argument("--scope", choices=("all", "heldout-fresh"), default="all")
    run.add_argument("--case", help="one case only, such as a smoke run; a later full run skips its finished drafts")
    run.add_argument("--dry-run", action="store_true")
    grade = sub.add_parser("grade-texts")
    grade.add_argument("--manifest")
    grade.add_argument("--auto", action="store_true")
    fresh = sub.add_parser("add-fresh")
    fresh.add_argument("id")
    fresh.add_argument("record", type=Path)
    fresh.add_argument("--shelter", metavar="ID=NAME")
    sub.add_parser("analyze")
    sub.add_parser("apply").add_argument("--proposal")
    sub.add_parser("plant")
    check = sub.add_parser("checkin")
    check.add_argument("--verdict", choices=("pass", "fail"), required=True)
    check.add_argument("--note", default="")
    sub.add_parser("confirm")
    spend = sub.add_parser("spend")
    spend.add_argument("--kind", required=True)
    spend.add_argument("--usd", type=float, required=True)
    spend.add_argument("--note", default="")
    return p


def load_grader(corpus: Path, grader_dir: Path | None) -> dict[str, Any] | None:
    """The corpus's grader settings with their paths resolved, or None without a file. `grader_dir` replaces `dir`."""
    path = corpus / GRADER_FILE
    if not path.is_file():
        if grader_dir:
            raise Refused(f"--grader-dir replaces one setting, and there is no {path} to hold the others")
        return None
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise Refused(f"{path} cannot be read: {error}") from error
    except ValueError as error:
        raise Refused(f"{path} is not valid JSON: {error}") from error
    if not isinstance(settings, dict):
        raise Refused(f"{path} must hold a JSON object")
    if grader_dir:
        settings["dir"] = str(grader_dir.resolve())
    for key in ("dir", "env_file", "shelter"):
        if not isinstance(settings.get(key), str) or not settings[key].strip():
            raise Refused(f"{path}: `{key}` is missing or is not text")
    wording = settings.setdefault("wording", {})
    if not isinstance(wording, dict) or not all(old.strip() and isinstance(new, str) for old, new in wording.items()):
        raise Refused(f"{path}: `wording` must map text to text")
    for key, exists in (("dir", Path.is_dir), ("env_file", Path.is_file)):
        try:
            settings[key] = (corpus / Path(settings[key]).expanduser()).resolve()
            found = exists(settings[key])
        except (OSError, RuntimeError) as error:
            raise Refused(f"{path}: `{key}` cannot be read: {error}") from error
        if not found:
            raise Refused(f"{path}: `{key}` names {settings[key]}, which does not exist")
    return settings


def check_grader(cfg: Config) -> None:
    """Refuse unless the grader loads and has its API key. Calls no model.

    uv stops reading a key file at the first line it cannot parse, so a key below that line is never set.
    """
    try:
        done = subprocess.run(cfg.grader_cmd, input=json.dumps({"ready": True}), env=cfg.grader_env(), capture_output=True, text=True, timeout=cfg.timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        answer = {"detail": str(error)}
    else:
        try:
            answer = json.loads(done.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            answer = {"detail": f"exit {done.returncode}: {done.stderr[-300:].strip()}"}
    if not answer.get("ok"):
        raise Refused(f"the grader is not ready: {answer.get('detail')}. Check `dir` and `env_file` in {GRADER_FILE} (voice-loop/README.md)")


def make_config(args: argparse.Namespace) -> Config:
    """The Config the command line asks for: the grader runs through `uv` in its own project, with its own key file.

    A command that grades is refused here without a working grader, before it pays for a draft or copies a plugin.
    `--quiet` holds back uv's warning about a key file, which can print the key.
    """
    cfg = Config(claude=args.claude.split(), config_dir=args.config_dir)
    if args.command in NEVER_GRADING:
        return cfg
    grader = load_grader(args.corpus, args.grader_dir)
    if grader:
        cfg.grader_cmd = ["uv", "--quiet", "run", "--frozen", "--env-file", str(grader["env_file"]), "--project", str(grader["dir"]), "python", str(HERE / "grade_draft.py")]
        cfg.grader_dir, cfg.grader_shelter, cfg.grader_wording = grader["dir"], grader["shelter"], grader["wording"]
        if args.command in GRADING:
            check_grader(cfg)
    elif args.command in GRADING:
        raise Refused(f"`{args.command}` needs the grader: write {args.corpus / GRADER_FILE} (voice-loop/README.md shows it)")
    return cfg


HANDLERS = {
    "run": cmd_run, "probe": cmd_probe, "trial": cmd_trial, "grade-texts": cmd_grade_texts, "add-fresh": cmd_add_fresh, "analyze": cmd_analyze, "apply": cmd_apply,
    "plant": cmd_plant, "checkin": cmd_checkin, "confirm": cmd_confirm, "spend": cmd_spend, "approve-fingerprint": cmd_approve,
}  # fmt: skip


def main(argv: list[str] | None = None, cfg: Config | None = None) -> int:
    """Run one subcommand."""
    args = build_parser().parse_args(argv)
    folder = dc.run_dir(args.corpus, args.run)
    try:
        cfg = cfg or make_config(args)
        if args.command == "init":
            return cmd_init(cfg, folder, args)
        state = dc.load_state(folder)
        return HANDLERS[args.command](cfg, folder, state, args)
    except (Refused, CallFailed, dc.DecideError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
