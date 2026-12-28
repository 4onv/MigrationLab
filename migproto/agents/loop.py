"""Budgeted Investigator -> Planner -> Tester controller."""

import contextvars
import copy
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from .. import runner_api
from ..definitions import plans, scenarios
from ..dry_run import failure_context
from ..runner import strict as strict_checks
from ..core.config import PROPOSALS, WORKTREES
from ..core.runlog import SCRIPTED, RunLog, agent
from .prompts import facts as scenario_facts
from .client import tracing
from .prompts import roles
from .repair import context_tool, sql_retry
from .topologies import single, solo, swarm
from .client.budget import BudgetExceeded, PreDispatchBudgetRefusal, ReviewBudget
from .client.llm import LLM, LLMError, VALIDATION_RETRIES
from .prompts.request import load_review_request, scenario_text

# Topology `parallel`: independent planners per round, each with its own isolated context.
PARALLEL_PLANNERS = 3
# Configuration I: a revision starts from the lineage's best executed attempt, not its latest.
# In configuration H's first 64 revisions, 32 did worse than the best plan the review already
# had (17 better, 15 same); e.g. rename-note single 1 -> 15 -> 17 -> 22 failed checks.
REVISION_BASE = "best"
REVISION_RULE = ("Keep every stage of the previous plan that no failed check implicates exactly "
                 "as it is. Change only what the failed checks (step_id, expected, observed, "
                 "error) point to, and say which stage you changed and why in revision_notes.")

# Configuration J: the planner and tester prompts carry a read-only S0 schema/data profile.
SCHEMA_PROFILE = os.environ.get("MIGPROTO_SCHEMA_PROFILE", "") == "1"
# Configuration J: say which failures (check name or identical error text) the latest attempt
# repeated from the attempt before it.
REPEAT_NOTICE = os.environ.get("MIGPROTO_REPEAT_NOTICE", "") == "1"
SOLO_COMPACT = os.environ.get("MIGPROTO_SOLO_COMPACT", "") == "1"
SOLO_REPAIR_FALLBACK = os.environ.get("MIGPROTO_SOLO_REPAIR_FALLBACK", "") == "1"
SOLO_SQL_RETRY = os.environ.get("MIGPROTO_SOLO_SQL_RETRY", "") == "1"
# Offer one fixed read-only look at the failing table's keys and indexes in a solo dry-run repair.
SOLO_FAILURE_CONTEXT = os.environ.get("MIGPROTO_SOLO_FAILURE_CONTEXT", "") == "1"
# Configuration K: before each runner execution, dry-run the plan on a throwaway S0 copy (SQL
# stages, deploy migration, scripted-write probe) and give the planner one chance to fix it.
PREFLIGHT = os.environ.get("MIGPROTO_PREFLIGHT", "") == "1"
# Ask the tester for extra cases before each execution (roles, single). The runner's mandatory
# checks always run. Across H, I and K the extra cases were never the only failing check.
TESTER_CASES = os.environ.get("MIGPROTO_TESTER_CASES", "1") == "1"
# Stop after this many attempts in a row that got no further than the best one; 0 never stops.
STALL_STOP = int(os.environ.get("MIGPROTO_STALL_STOP", "0"))
# Topology `swarm`: planners per round, and whether they learn from each other. With sharing
# off the planners stay independent (no trail, no selector, majority choice only), which is the
# control that separates coordination from simply drawing more samples.
SWARM_SIZE = int(os.environ.get("MIGPROTO_SWARM_SIZE", "6"))
# Send this many planners first and the rest of the round only when those disagree, fail the dry
# run or repeat a failed plan. 0 sends the whole round at once.
SWARM_SCOUTS = int(os.environ.get("MIGPROTO_SWARM_SCOUTS", "0"))
SWARM_SHARE = os.environ.get("MIGPROTO_SWARM_SHARE", "1") == "1"
# Swarm version 2 (research/decisions/swarm.md): no investigator or selector call, choice by dry-run
# facts, one repair wave when every plan has a known problem, and half of the planners told to
# look for a working plan before giving up. Needs MIGPROTO_DRY_RUN_FACTS=1 to be useful.
SWARM_V2 = os.environ.get("MIGPROTO_SWARM_V2", "") == "1"
# Swarm version 3, on top of version 2: start with one planner, which fixes its own plan once, and
# send two more only when that was not enough. After the runner fails a plan, two planners repair
# it and one starts again. Needs MIGPROTO_DRY_RUN_FIXES=2 or more to ever send the extra two.
SWARM_GROW = os.environ.get("MIGPROTO_SWARM_GROW", "") == "1"
GROW_TO = 3
DRY_RUNS_AT_ONCE = 3
# How often per round a plan with a known problem is fixed before anything is executed, in `solo`
# and `swarm` version 2 alike. Every accepted fix is dry-run again.
DRY_RUN_FIXES = int(os.environ.get("MIGPROTO_DRY_RUN_FIXES", "1"))
# Say in every topology's prompt that the change must take effect. The runner does not check it.
STATE_GOAL = os.environ.get("MIGPROTO_STATE_GOAL", "") == "1"
GOAL = ("Goal: after your last stage the change under review is really in effect for data written "
        "from then on, and every check below passed on the way. A plan that passes by leaving the "
        "change out is not a solution.\n")
# Also judge plans by the strict checks (research/scenarios/cases/rename-note.md, rename cases only), and tell the
# agents those rules. The runner adds STRICT_ROWS synthetic customers.
STRICT = os.environ.get("MIGPROTO_STRICT", "") == "1"
STRICT_ROWS = int(os.environ.get("MIGPROTO_STRICT_ROWS", "100000"))
# Rename missing, empty or repeated stage ids instead of rejecting the plan (4 of configuration
# K's 36 reviews ended in ERROR on one). On by default; set to 0 to reproduce runs up to K.
REPAIR_STAGE_IDS = os.environ.get("MIGPROTO_REPAIR_STAGE_IDS", "1") == "1"


def _repeated(latest: dict, previous: dict) -> dict | None:
    """Failures of the latest attempt that the attempt before it also had (runner facts)."""
    names = [n for n in latest["record"]["failed_checks"]
             if n in set(previous["record"]["failed_checks"])]
    errors = {c.get("error") for c in previous["failures"] if c.get("error")}
    same_errors = list(dict.fromkeys(c["error"] for c in latest["failures"]
                                     if c.get("error") in errors))
    if not names and not same_errors:
        return None
    out = {"note": (f"Your attempt {latest['record']['attempt']} repeated failures of your "
                    f"attempt {previous['record']['attempt']}: the change you made did not fix "
                    "them. Make a different, targeted edit to the stages these point to.")}
    if names:
        out["checks"] = names
    if same_errors:
        out["errors"] = [e[:300] for e in same_errors]
    return out


def _tag(obj: dict, attempt: int) -> dict:
    if isinstance(obj, dict):
        raw = re.sub(r"^(a\d+-)+", "", str(obj.get("plan_id") or "plan"))
        obj["plan_id"] = f"a{attempt}-" + (
            re.sub(r"[^a-z0-9-]+", "-", raw.lower())[:24].strip("-") or "plan"
        )
    return obj


# Fields of a runner check record that a model needs to diagnose it. Full records (schema
# hashes, snapshot ids, provenance, timestamps) are ~1.2k chars each; a 13-failure attempt
# used to be cut to 4 visible failures, and the tester summary was cut off entirely.
_CHECK_FIELDS = ("name", "observation_id", "outcome", "app_version", "step_id", "error",
                 "expected", "observed")


def _execute(log: RunLog, prov: str, attempt: int, plan: dict, tests: dict | None,
             scenario_id: str) -> dict:
    extra = {"strict": True, "rows": STRICT_ROWS} if STRICT else {}
    return runner_api.execute_plan(
        scenario_facts.runner_plan(plan),
        run_context=runner_api.RunContext(log, provenance=prov, attempt=attempt),
        extra_tests=tests, scenario=scenario_id, **extra).as_dict()


def _compact_check(check: dict, scenario: str | None = None) -> dict:
    if check["name"].startswith("strict."):
        return strict_checks.for_scenario(scenarios.get(scenario)).feedback(check)
    out = {k: check[k] for k in _CHECK_FIELDS if check.get(k) not in (None, "", [], {})}
    schema = check.get("schema_state") or {}
    if "note_columns" in schema or "triggers" in schema:
        out["schema"] = {k: schema.get(k) for k in ("note_columns", "triggers")}
    return out


def _evidence(result: dict, failed_checks: list[dict]) -> dict:
    """Runner evidence for model prompts: every failed check, compacted."""
    return {
        "ok": result.get("ok"),
        "plan_id": result.get("plan_id"),
        "halted": result.get("halted"),
        "error": result.get("error"),
        "outcome_counts": result.get("outcome_counts"),
        "stages": result.get("stages"),
        "failed_checks": [_compact_check(c, result.get("scenario")) for c in failed_checks],
    }


def _feedback(result: dict, tester_report: dict, failed_checks: list[dict],
              earlier: list[dict] | None = None, base: dict | None = None,
              repeated: dict | None = None) -> dict:
    """Planner feedback: runner facts first, then the tester's model-written diagnosis labelled
    as unverified, then a factual record of each earlier executed attempt. Run 220028 showed
    both failure modes this order avoids: a wrong tester diagnosis read ahead of the runner
    evidence that contradicted it, and a controller-picked "best attempt" (most passed checks)
    that pointed at a regression instead of the attempt that halted early but was closer."""
    out = {}
    if base is not None:
        out["revision_base"] = base
    if repeated is not None:
        out["repeated_failures"] = repeated
    out.update(_evidence(result, failed_checks))
    if tester_report is not None:
        out["tester_hypothesis"] = {
            "note": ("Model-written diagnosis of the runner evidence above. It is not verified; "
                     "where it disagrees with the runner evidence (expected, observed, schema, "
                     "step_id), the runner evidence is right."),
            "report": tester_report,
        }
    if earlier:
        out["earlier_attempts"] = {
            "note": ("Runner facts for the other executed attempts ('Previous plan' is not "
                     "repeated here). An attempt that halted early ran fewer checks, so its "
                     "failure count is not comparable; you may revise from any of these plans."),
            "attempts": earlier,
        }
    return _fit(out)


def _attempt_record(attempt: int, plan_obj: dict, result: dict,
                    failed_checks: list[dict]) -> dict:
    return {
        "attempt": attempt,
        "halted": result.get("halted"),
        "halted_step": result.get("halted_step"),
        "stages_run": [s.get("stage") for s in result.get("stages") or []],
        "failed_checks": [c["name"] for c in failed_checks],
        "plan": plan_obj,
    }


def _progress(record: dict) -> tuple[int, int]:
    """Runner facts only: how far the plan got (stages executed), then how few checks failed.
    An attempt that halted early ran fewer checks, so it never outranks one that got further
    on failure count alone (run 220028)."""
    return len(record.get("stages_run") or []), -len(record.get("failed_checks") or [])


def _stalled(history: list[dict]) -> bool:
    """True when the last STALL_STOP attempts all got no further than the best before them."""
    if not STALL_STOP or len(history) <= STALL_STOP:
        return False
    scores = [_progress(h["record"]) for h in history]
    return max(scores[-STALL_STOP:]) <= max(scores[:-STALL_STOP])


def _revision_input(history: list[dict], tester_report: dict | None,
                    others: list[dict] = ()) -> tuple[dict, dict]:
    """(base plan, planner feedback) for the next revision of one lineage. `history` holds
    {record, plan, result, failures} per executed attempt, oldest first. The base is the
    attempt with the most progress (latest wins ties); the tester report describes the latest
    attempt, so it is shown only when that is the base."""
    best = max(reversed(history), key=lambda h: _progress(h["record"]))
    latest = history[-1]
    base = {"attempt": best["record"]["attempt"], "rule": REVISION_RULE}
    if best is not latest:
        base["note"] = (
            f"'Previous plan' is your attempt {best['record']['attempt']}: of your executed "
            "attempts it ran the most stages with the fewest failed checks. Your later "
            "attempts did worse (see earlier_attempts). Revise from this plan.")
    earlier = [dict(h["record"]) for h in history if h is not best] + [dict(o) for o in others]
    repeated = (_repeated(latest, history[-2])
                if REPEAT_NOTICE and len(history) >= 2 else None)
    return best["plan"], _feedback(best["result"], tester_report if best is latest else None,
                                   best["failures"], earlier, base=base, repeated=repeated)


def _fit(feedback: dict, limit: int | None = None) -> dict:
    """Keep the feedback under the planner prompt's evidence cap by dropping the bulkiest
    optional parts first (earlier plans, oldest first; then earlier attempts), so the prompt
    slice never cuts the JSON at an arbitrary point."""
    limit = roles.EVIDENCE_CHARS if limit is None else limit

    def size() -> int:
        return len(json.dumps(feedback, indent=1, ensure_ascii=False))

    attempts = (feedback.get("earlier_attempts") or {}).get("attempts") or []
    for rec in attempts:
        if size() <= limit:
            break
        if "plan" in rec:
            rec["plan"] = "(omitted to fit the prompt)"
    while attempts and size() > limit:
        attempts.pop(0)
    if "earlier_attempts" in feedback and not attempts:
        del feedback["earlier_attempts"]
    failed = feedback.get("failed_checks") or []
    dropped = 0
    while failed and size() > limit:
        failed.pop()
        dropped += 1
        feedback["failed_checks_omitted"] = (
            f"{dropped} more failed checks omitted to fit the prompt; see outcome_counts")
    return feedback


def _failure_records(log: RunLog, start: int) -> list[dict]:
    return [dict(check) for check in log.checks[start:] if check["status"] == "FAIL"]


def _emit_claim(log: RunLog, prov: str, attempt: int, report: dict,
                failed_checks: list[dict], model_call: dict | None) -> None:
    if not failed_checks:
        return
    text = report.get("suspected_cause") or report.get("summary")
    if not text:
        return
    evidence = [c["observation_id"] for c in failed_checks if c.get("observation_id")]
    log.event(
        "agent_claim",
        provenance=prov,
        contract_version="migproto.contracts/v1",
        claim_id=f"{log.dir.name}/a{attempt}/tester-report/0",
        role="tester",
        claim_kind="diagnosis",
        text=text,
        evidence=evidence,
        model_call=model_call,
    )


def run(log: RunLog, source: str, request=None, topology: str | None = None,
        scenario: str | None = None) -> dict:
    """Backward-compatible entry point used by the CLI."""
    return run_review(log, source, request=request, topology=topology, scenario=scenario)


def run_review(log: RunLog, source: str, request=None, topology: str | None = None,
               llm: LLM | None = None, scenario: str | None = None) -> dict:
    """Run one review; safe for future CLI and UI callers to share."""
    with tracing.review(log, source) as trace:
        try:
            result = _run_review(log, source, request=request, topology=topology, llm=llm,
                                 scenario=scenario, trace=trace)
        except BaseException as exc:
            tracing.fail(trace, exc)
            raise
        tracing.finish(trace, result)
        return result


def _log_human_feedback(log: RunLog, review: dict) -> None:
    """Human feedback is input to agents, never a runner observation or a verdict."""
    for index, item in enumerate(review.get("human_feedback", [])):
        # The item's own "kind" (issue/suggestion/test) would collide with the event kind.
        log.event("human_feedback", provenance="human", index=index,
                  feedback_kind=item["kind"], text=item["text"], author=item["author"],
                  at=item["at"])


def _continuation_base(log: RunLog, review: dict) -> tuple[dict, dict]:
    """Load one recorded parent plan and its runner outcome for an LLM revision.

    This deliberately reads only the named local run artifact.  Human text is kept separate
    from this runner feedback and is never represented as a check or verdict.
    """
    continuation = review.get("continue_from")
    if not continuation:
        return {}, {}
    run_id, attempt = continuation["run_id"], continuation["attempt"]
    if not re.fullmatch(r"\d{8}-\d{6}-[\w.-]+", run_id):
        raise ValueError("continue_from.run_id is invalid")
    parent = (log.dir.parent / run_id).resolve()
    if parent.parent != log.dir.parent.resolve() or not (parent / "summary.json").is_file():
        raise ValueError("continue_from run is not a finished local review")
    summary = json.loads((parent / "summary.json").read_text())
    record = next((x for x in summary.get("attempts", []) if x.get("attempt") == attempt), None)
    plan_paths = sorted(parent.glob(f"plan-a{attempt}-*.json"))
    if record is None or not plan_paths:
        raise ValueError("continue_from attempt has no recorded plan and runner outcome")
    plan = json.loads(plan_paths[0].read_text())
    feedback = {
        "ok": record.get("ok"), "plan_id": record.get("plan_id"),
        "halted": record.get("halted"), "failed_checks": [
            {"name": name} for name in record.get("failed_checks", [])],
        "note": "Recorded runner outcome from the selected parent attempt.",
    }
    log.event("revision_base", provenance="runner", parent_run_id=run_id,
              parent_attempt=attempt, parent_plan_id=plan.get("plan_id"))
    return plan, feedback


def _emit_addressed_feedback(log: RunLog, prov: str, attempt: int, plan: dict) -> None:
    items = plan.get("addressed_feedback")
    if not items:
        return
    log.event("agent_claim", provenance=prov, contract_version="migproto.contracts/v1",
              claim_id=f"{log.dir.name}/a{attempt}/planner/addressed-feedback",
              role="planner", claim_kind="addressed_feedback",
              text="Planner response to human feedback (an agent claim; runner outcome remains separate).",
              addressed_feedback=items, evidence=[])


def _run_review(log: RunLog, source: str, request=None, topology: str | None = None,
                llm: LLM | None = None, scenario: str | None = None,
                trace: tracing.Review | None = None) -> dict:
    budget = llm.budget if llm else ReviewBudget()
    if source not in {"scripted", "llm"}:
        return _finish(False, "ERROR", source, topology or "roles", None, None, [], budget,
                       reason="source must be 'scripted' or 'llm'")
    try:
        review = load_review_request(request, source, topology, scenario)
        topology = review["agent_topology"]
        scenario_id = review["scenario"]
        sfacts = scenario_facts.for_scenario(scenario_id, roles.SEARCH_ROOTS)
        if STRICT and not strict_checks.for_scenario(scenarios.get(scenario_id)):
            raise ValueError(f"MIGPROTO_STRICT: {scenario_id} has no strict checks")
        if source == "scripted" and not sfacts.is_default:
            raise ValueError(f"scenario {scenario_id}: scripted agent proposals exist only "
                             "for rename-note; run a scenario's scripted plans with "
                             "`migproto staged --scenario`")
        if llm is None:
            budget = ReviewBudget.from_dict(review.get("budget"))
    except ValueError as exc:
        return _finish(False, "ERROR", source, topology or "roles", None, None, [], budget,
                       reason=f"invalid review request: {exc}")
    attempts: list[dict] = []
    score = None
    last_result = None
    model = None

    try:
        if source == "llm":
            llm = llm or LLM(budget=budget)
            model = llm.model
        prov = agent(model) if llm else SCRIPTED
        solution_origin = "generated" if llm else "scripted"
        preflight = {"solo": DRY_RUN_FIXES > 0, "swarm": True, "parallel": None}.get(
            topology, PREFLIGHT)
        history_policy = {"single": single.POLICY, "solo": solo.POLICY if SOLO_COMPACT else None}
        config = {
            "source": source,
            "topology": topology,
            "base_url": llm.base_url if llm else None,
            "model": model,
            "temperature": llm.temperature if llm else None,
            "top_p": llm.top_p if llm else None,
            "reasoning_enabled": llm.reasoning_enabled if llm else None,
            "force_nonempty_content": llm.force_nonempty_content if llm else None,
            "budget": budget.snapshot(),
            "solution_origin": solution_origin,
            "scenario": scenario_id,
            "history_compaction": history_policy.get(topology) if llm else None,
            "solo_repair_fallback": SOLO_REPAIR_FALLBACK if topology == "solo" else None,
            "solo_sql_retry": SOLO_SQL_RETRY if topology == "solo" else None,
            "solo_failure_context": SOLO_FAILURE_CONTEXT if topology == "solo" else None,
            "solo_failure_context_version": (failure_context.VERSION if topology == "solo"
                                             and SOLO_FAILURE_CONTEXT else None),
            "parallel_planners": PARALLEL_PLANNERS if topology == "parallel" else None,
            "swarm_size": SWARM_SIZE if topology == "swarm" else None,
            "swarm_scouts": SWARM_SCOUTS if topology == "swarm" else None,
            "swarm_share": SWARM_SHARE if topology == "swarm" else None,
            "swarm_version": ((3 if SWARM_GROW else 2) if SWARM_V2 else 1) if topology == "swarm" else None,
            "state_goal": STATE_GOAL if llm else None,
            "strict_rows": STRICT_ROWS if STRICT else None,
            "dry_run_facts": runner_api.DRY_RUN_FACTS if llm else None,
            "dry_run_race": runner_api.DRY_RUN_RACE if llm else None,
            "dry_run_all_errors": runner_api.DRY_RUN_ALL_ERRORS if llm else None,
            "dry_run_contract_writes": runner_api.DRY_RUN_CONTRACT_WRITES if llm else None,
            "dry_run_customer_events": runner_api.DRY_RUN_CUSTOMER_EVENTS if llm else None,
            "dry_run_move_locks": runner_api.DRY_RUN_MOVE_LOCKS if llm else None,
            "dry_run_diagnose": runner_api.DRY_RUN_DIAGNOSE if llm else None,
            "dry_run_fixes": DRY_RUN_FIXES if topology in {"solo", "swarm"} else None,
            "revision_base": REVISION_BASE,
            "schema_profile": SCHEMA_PROFILE if llm else None,
            "repeat_notice": REPEAT_NOTICE if llm else None,
            "preflight": preflight if llm else None,
            "dry_run_inserts": runner_api.DRY_RUN_INSERTS if llm else None,
            "tester_cases": (TESTER_CASES if topology in {"roles", "single"} else None)
            if llm else None,
            "stall_stop": STALL_STOP if llm and topology != "parallel" else None,
            "repair_stage_ids": REPAIR_STAGE_IDS if llm else None,
            **(llm.serving_metadata() if llm else {}),
        }
        log.event("agent_config", provenance=prov, **config)
        tracing.configure(trace, topology=topology, model=model,
                          thinking_budget=getattr(llm, "thinking_budget", None),
                          reasoning_enabled=llm.reasoning_enabled if llm else None,
                          max_revisions=budget.max_revisions,
                          request_id=review.get("request_id"),
                          history_compaction=config["history_compaction"])
        log.write_json("agents/review-request.json", review)
        _log_human_feedback(log, review)
        continuation_plan, continuation_feedback = _continuation_base(log, review)

        # The scenario's OLD app version is the code under review (deployed before the
        # change); never a new-version or state-only build.
        old_version = scenario_facts.old_version(scenario_id)
        if sfacts.is_default:
            hits = roles.gather_hits()
        else:
            hits = roles.gather_hits(WORKTREES[old_version],
                                     pattern=scenario_facts.search_regex(sfacts.search_terms))
        log.write_json("agents/search_hits.json", hits)
        terms = ", ".join(f"`{t}`" for t in sfacts.search_terms)
        log.event("tool", name="gather_hits", hits=len(hits), terms=list(sfacts.search_terms),
                  app_version=old_version,
                  msg=f"deterministic search for {terms} in old worktree {old_version!r} "
                      "(runner tool)")
        # Every scenario: agent-side validator (tolerates `recommendation`) and a schema limited
        # to the scenario's builds. Non-default scenarios also get their own facts; rename-note
        # keeps its original prompt text.
        def on_repair(changes: list[dict]) -> None:
            log.event("stage_ids_repaired", provenance="controller", changes=changes,
                      msg="controller gave missing or repeated stage ids a unique one; stage "
                          "contents and order are unchanged")

        plan_kwargs = {"validator": scenario_facts.plan_validator(
                           sfacts, on_repair if llm and REPAIR_STAGE_IDS else None),
                       "schema": roles.plan_schema(sfacts.variants)}
        test_kwargs = {}
        if not sfacts.is_default:
            plan_kwargs["contract"] = sfacts.contract
            test_kwargs.update(contract=sfacts.contract, cases=sfacts.cases,
                               notes=sfacts.tester_notes)

        transcripts: dict[str, list] = {}
        memory = single.Memory(single.SYSTEM) if topology == "single" and llm else None
        scenario = scenario_text(review)
        if llm and SCHEMA_PROFILE:
            # Same generic S0 profile for every scenario and topology (read-only, throwaway clone).
            profile = runner_api.scenario_profile(scenario_id, review["change"])
            log.write_json("agents/schema_profile.json", profile)
            log.event("tool", name="schema_profile", table=profile["table"],
                      columns=[c["column"] for c in profile["columns"]],
                      msg="read-only S0 schema and data profile of the named columns "
                          "(runner tool)")
            scenario += runner_api.render_profile(profile)
        if llm and STATE_GOAL:
            scenario = scenario.rstrip("\n") + "\n" + GOAL
        if llm and STRICT:
            scenario = scenario.rstrip("\n") + "\n" + strict_checks.for_scenario(scenarios.get(scenario_id)).rules(
                STRICT_ROWS)
        plan_kwargs["scenario"] = test_kwargs["scenario"] = scenario

        def call(role: str, fn, *args, client: LLM | None = None, compaction=None, **kwargs):
            client = client or llm
            if client:
                client.trace_name = role
            transcript_role = "single" if memory is not None else role
            tx = transcripts.setdefault(transcript_role, [])
            if memory is not None:
                history, compaction = memory.begin()
                kwargs.update(history=history, system=single.SYSTEM)
            first = len(tx)
            try:
                out = fn(source, client, *args, tx, **kwargs)
            finally:
                if memory is not None:
                    memory.end(role)
                if compaction is not None:
                    for record in tx[first:]:
                        record["history_compaction"] = compaction
                log.write_json(f"agents/transcript-{transcript_role}.json", tx)
            # A lookup request is not a plan, so it never takes the plan's file.
            artifact = (f"agents/context-request-{role}.json" if context_tool.is_request(out)
                        else f"agents/{role}.json")
            log.write_json(artifact, out)
            if len(tx) > first and (repair := tx[-1].get("sql_retry")):
                log.event("solo_sql_retry", provenance=prov, role=role,
                          transcript_path=f"agents/transcript-{transcript_role}.json",
                          assembled_path=artifact, **repair)
            return out

        if topology == "solo":
            if continuation_plan:
                raise ValueError("continue_from is not supported for solo topology")
            last_result, reason = _run_solo(
                log, prov, solution_origin, call, llm, hits, plan_kwargs, sfacts, scenario_id,
                budget, attempts)
            final_ok = bool(last_result and last_result["ok"])
            return _finish(final_ok, "PASS" if final_ok else "FAIL", source, topology, model,
                           score, attempts, budget, reason=reason, scenario=scenario_id)

        if topology == "swarm" and SWARM_V2:
            if continuation_plan:
                raise ValueError("continue_from is not supported for swarm topology")
            last_result, reason = _run_swarm(
                log, prov, solution_origin, call, llm, None, {**plan_kwargs, "code": hits},
                sfacts, scenario_id, budget, attempts)
            final_ok = bool(last_result and last_result["ok"])
            return _finish(final_ok, "PASS" if final_ok else "FAIL", source, topology, model,
                           score, attempts, budget, reason=reason, scenario=scenario_id)

        investigation = call("investigator", roles.investigate, hits, scenario=scenario,
                             **({} if sfacts.is_default else
                                {"task": sfacts.investigator_task}))
        if sfacts.is_default:
            # Ground truth exists for rename-note only (manual label, never shown to agents).
            truth = json.loads(
                (PROPOSALS / "manual" / "investigator_ground_truth.json").read_text())
            score = roles.score_investigator(investigation, hits, truth)
            log.event("investigator_score", provenance=prov, msg=(
                f"precision={score['precision']} recall={score['recall']} vs manual ground "
                "truth"), **score)
        else:
            log.event("investigator_score", provenance=prov, skipped=True,
                      msg=f"no investigator ground truth for scenario {scenario_id}; not scored")

        if topology == "swarm":
            if continuation_plan:
                raise ValueError("continue_from is not supported for swarm topology")
            last_result, reason = _run_swarm(
                log, prov, solution_origin, call, llm, investigation, plan_kwargs, sfacts,
                scenario_id, budget, attempts)
            final_ok = bool(last_result and last_result["ok"])
            return _finish(final_ok, "PASS" if final_ok else "FAIL", source, topology, model,
                           score, attempts, budget, reason=reason, scenario=scenario_id)

        if topology == "parallel":
            if continuation_plan:
                raise ValueError("continue_from is not supported for parallel topology")
            last_result, reason = _run_parallel(
                log, prov, solution_origin, call, llm, investigation, plan_kwargs, test_kwargs,
                sfacts, scenario_id, budget, attempts)
            final_ok = bool(last_result and last_result["ok"])
            return _finish(final_ok, "PASS" if final_ok else "FAIL", source, topology, model,
                           score, attempts, budget, reason=reason, scenario=scenario_id)

        human_items = review.get("human_feedback", [])
        human_plan_feedback = [x for x in human_items if x["kind"] in {"issue", "suggestion"}]
        human_tests = [x for x in human_items if x["kind"] == "test"]
        first_revision = {}
        if source == "llm" and continuation_plan:
            first_revision = {"feedback": continuation_feedback, "previous": continuation_plan,
                              "human_feedback": human_plan_feedback}
        plan_obj = _tag(call("planner-1", roles.plan, investigation, **first_revision,
                             **plan_kwargs), 1)
        _validate_plan(plan_obj, sfacts, log, prov, 1)
        _emit_addressed_feedback(log, prov, 1, plan_obj)
        log.event("proposal", provenance=prov, role="planner", attempt=1,
                  plan_id=plan_obj["plan_id"], solution_origin=solution_origin,
                  parent_plan_id=None, recommendation=plan_obj.get("recommendation"))

        def preflight(plan_obj: dict, attempt: int) -> dict:
            # One dry run and at most one planner fix per attempt, before the runner executes.
            report = runner_api.dry_run(scenario_id, scenario_facts.runner_plan(plan_obj))
            log.write_json(f"agents/preflight-{attempt}.json", report)
            log.event("tool", name="preflight", attempt=attempt, plan_id=plan_obj["plan_id"],
                      first_error=report["first_error"],
                      msg="dry run of the plan on a throwaway S0 copy with a scripted-write "
                          "probe (runner tool, not a verdict)")
            if not report["first_error"] and not any(
                    p.get("writes") for p in report["probes"]):
                return plan_obj
            try:
                fixed = _tag(call(f"planner-{attempt}-preflight", roles.plan, investigation,
                                  previous=plan_obj, preflight=report, **plan_kwargs), attempt)
                if isinstance(fixed, dict) and fixed.get("plan_id") == plan_obj["plan_id"]:
                    fixed["plan_id"] = plan_obj["plan_id"][:26] + "-pf"
                _validate_plan(fixed, sfacts, log, prov, attempt)
            except (LLMError, plans.PlanError) as exc:
                log.event("preflight_fix_invalid", provenance=prov, attempt=attempt,
                          plan_id=plan_obj["plan_id"], error=str(exc)[:500])
                return plan_obj
            log.event("proposal", provenance=prov, role="planner", attempt=attempt,
                      plan_id=fixed["plan_id"], solution_origin=solution_origin,
                      parent_plan_id=plan_obj["plan_id"], preflight_fix=True,
                      recommendation=fixed.get("recommendation"))
            return fixed

        history: list[dict] = []   # every executed attempt: record, plan, result, failures
        for attempt in range(1, budget.max_revisions + 2):
            if llm and PREFLIGHT:
                plan_obj = preflight(plan_obj, attempt)
            tests = None
            if not llm or TESTER_CASES or human_tests:
                tests = call(f"tester-propose-{attempt}", roles.propose_tests, plan_obj,
                             **({"human_tests": human_tests} if source == "llm" else {}),
                             **test_kwargs)
                plans.validate_tests(tests)
            if isinstance(tests, dict):
                tests["provenance"] = prov
            if tests is not None:
                log.event("proposal", provenance=prov, role="tester", attempt=attempt,
                          plan_id=plan_obj["plan_id"], solution_origin=solution_origin)
            log.event("attempt", provenance=prov, name=f"attempt {attempt}",
                      plan_id=plan_obj.get("plan_id"))
            check_start = len(log.checks)
            result = _execute(log, prov, attempt, plan_obj, tests, scenario_id)
            last_result = result
            complete_failures = _failure_records(log, check_start)
            report = call(f"tester-report-{attempt}", roles.report_evidence,
                          _evidence(result, complete_failures))
            transcript_role = "single" if memory is not None else f"tester-report-{attempt}"
            last_call = transcripts.get(transcript_role, [])[-1:] or [None]
            _emit_claim(log, prov, attempt, report, complete_failures, last_call[0])
            attempts.append({
                "attempt": attempt,
                "plan_id": result.get("plan_id"),
                "ok": result["ok"],
                "halted": result.get("halted"),
                "failed_checks": [c["name"] for c in complete_failures],
                "tester_summary": report,
                "planner_recommendation": plan_obj.get("recommendation"),
                "runner_recommendation": result.get("recommendation"),
            })
            tracing.attempt(attempt, result, attempts[-1]["failed_checks"])
            if memory is not None:
                memory.note_attempt(attempt, result.get("plan_id"), result["ok"],
                                    result.get("halted"), attempts[-1]["failed_checks"])
            log.event("attempt_result", provenance="runner", name=f"attempt {attempt}",
                      status="PASS" if result["ok"] else "FAIL",
                      failed=attempts[-1]["failed_checks"])
            if result["ok"] or attempt > budget.max_revisions:
                break
            if (plan_obj.get("recommendation") == "reject"
                    and result.get("recommendation") == "reject"):
                # The planner concluded no safe plan exists and the runner rejected the plan
                # it submitted as evidence: nothing for a revision to fix.
                log.event("revision_skipped", provenance=prov, name=f"attempt {attempt}",
                          msg="planner recommended reject and the runner rejected the plan")
                break
            history.append({"record": _attempt_record(attempt, plan_obj, result,
                                                      complete_failures),
                            "plan": plan_obj, "result": result, "failures": complete_failures})
            if llm and _stalled(history):
                log.event("stalled", provenance=prov, attempt=attempt, limit=STALL_STOP)
                return _finish(False, "FAIL", source, topology, model, score, attempts, budget,
                               reason=f"no progress in {STALL_STOP} attempts",
                               scenario=scenario_id)
            base_plan, feedback = _revision_input(history, report)
            previous_id = base_plan["plan_id"]
            log.event("revision_base", provenance=prov, attempt=attempt + 1,
                      base_attempt=feedback["revision_base"]["attempt"], plan_id=previous_id)
            try:
                plan_obj = _tag(call(
                    f"planner-{attempt + 1}", roles.plan, investigation,
                    feedback=feedback,
                    previous=base_plan,
                    **plan_kwargs,
                ), attempt + 1)
                _validate_plan(plan_obj, sfacts, log, prov, attempt + 1)
                _emit_addressed_feedback(log, prov, attempt + 1, plan_obj)
            except (LLMError, plans.PlanError) as exc:
                # The runner already failed every executed plan; an unusable revision does
                # not make that an infrastructure error. BudgetExceeded still means INCOMPLETE.
                log.event("revision_invalid", provenance=prov, attempt=attempt + 1,
                          parent_plan_id=previous_id, error=str(exc)[:500])
                return _finish(False, "FAIL", source, topology, model, score, attempts,
                               budget, reason=f"revision invalid: {exc}",
                               scenario=scenario_id)
            log.event("proposal", provenance=prov, role="planner", attempt=attempt + 1,
                      plan_id=plan_obj["plan_id"], solution_origin=solution_origin,
                      parent_plan_id=previous_id,
                      recommendation=plan_obj.get("recommendation"))
    except BudgetExceeded as exc:
        return _finish(False, "INCOMPLETE", source, topology, model, score, attempts, budget,
                       reason=str(exc), scenario=scenario_id)
    except LLMError as exc:
        return _finish(False, "ERROR", source, topology, model, score, attempts, budget,
                       reason=f"LLM call failed: {exc}", scenario=scenario_id)
    except (ValueError, plans.PlanError) as exc:
        return _finish(False, "ERROR", source, topology, model, score, attempts, budget,
                       reason=f"invalid controller input or proposal: {exc}",
                       scenario=scenario_id)

    final_ok = bool(last_result and last_result["ok"])
    return _finish(final_ok, "PASS" if final_ok else "FAIL", source, topology, model,
                   score, attempts, budget, scenario=scenario_id)


def _parallel(jobs: list, keep_partial: bool = False) -> list[tuple]:
    """Run zero-argument callables at once (vLLM batches the requests); returns one
    (value, exception) pair per job, in order. Each thread gets a copy of the caller's context
    so tracing spans stay under the review's trace. A spent budget raises, unless the caller asks
    to keep the replies that arrived before it."""
    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = [pool.submit(contextvars.copy_context().run, job) for job in jobs]
        out = []
        for future in futures:
            try:
                out.append((future.result(), None))
            except Exception as exc:  # noqa: BLE001 - sorted by the caller
                out.append((None, exc))
    for _, exc in out:
        if isinstance(exc, BudgetExceeded) and not keep_partial:
            raise exc
    return out


def _run_parallel(log: RunLog, prov: str, solution_origin: str, call, llm: LLM | None,
                  investigation: dict, plan_kwargs: dict, test_kwargs: dict, sfacts,
                  scenario_id: str, budget: ReviewBudget,
                  attempts: list[dict]) -> tuple[dict | None, str | None]:
    """Topology `parallel` (decision D5): PARALLEL_PLANNERS planners per round, each an
    isolated role call with its own lineage. Every valid plan gets its own tester proposal
    and is executed by the runner, one at a time; the first runner PASS ends the review. A
    revision sees its own runner evidence plus the runner facts and plans of the other
    planners' attempts in the same round, never their model-written diagnosis (there is no
    tester report: on Lightning a wrong tester diagnosis misled revisions, D3). Shares the
    review budget with every other topology. Returns (last runner result, FAIL reason)."""
    k = PARALLEL_PLANNERS
    labels = "abcdefgh"[:k]
    # One client per planner (same endpoint and shared budget) so each thread names its own
    # role in traces.
    clients = [copy.copy(llm) if llm else None for _ in range(k)]
    lineages = [{"plan": None, "feedback": None, "history": []} for _ in range(k)]
    log.event("parallel_planners", provenance=prov, planners=k,
              msg=f"{k} planners per round; the runner executes every valid plan")
    attempt_no = 0
    last_result = None
    for rnd in range(1, budget.max_revisions + 2):
        active = _affordable(lineages, budget, log, prov, rnd) if rnd > 1 else list(range(k))

        def plan_job(i: int):
            lin = lineages[i]
            extra = ({} if lin["plan"] is None
                     else {"feedback": lin["feedback"], "previous": lin["plan"]})
            return lambda: call(f"planner-{rnd}{labels[i]}", roles.plan, investigation,
                                client=clients[i], **extra, **plan_kwargs)

        candidates = []
        for i, (obj, exc) in zip(active, _parallel([plan_job(i) for i in active])):
            if exc is None:
                candidates.append((i, obj))
            elif isinstance(exc, (LLMError, plans.PlanError)):
                log.event("candidate_invalid", provenance=prov, round=rnd, planner=labels[i],
                          error=str(exc)[:500])
            else:
                raise exc
        if not candidates:
            if rnd == 1:
                raise LLMError("no parallel planner produced a valid plan")
            log.event("revision_invalid", provenance=prov, round=rnd,
                      error="no parallel planner produced a valid revision")
            return last_result, "revision invalid: no parallel planner produced a valid revision"

        def test_job(i: int, obj: dict):
            return lambda: call(f"tester-propose-{rnd}{labels[i]}", roles.propose_tests, obj,
                                client=clients[i], **test_kwargs)

        proposals = _parallel([test_job(i, obj) for i, obj in candidates])
        executed = []
        for (i, plan_obj), (tests, exc) in zip(candidates, proposals):
            attempt_no += 1
            lin = lineages[i]
            parent = lin["plan"]["plan_id"] if lin["plan"] else None
            plan_obj = _tag(plan_obj, attempt_no)
            _validate_plan(plan_obj, sfacts, log, prov, attempt_no)
            log.event("proposal", provenance=prov, role="planner", attempt=attempt_no,
                      plan_id=plan_obj["plan_id"], solution_origin=solution_origin,
                      parent_plan_id=parent, recommendation=plan_obj.get("recommendation"),
                      round=rnd, planner=labels[i])
            if exc is not None:
                if not isinstance(exc, (LLMError, plans.PlanError)):
                    raise exc
                # The mandatory runner checks still run; only the extra cases are missing.
                log.event("tester_invalid", provenance=prov, attempt=attempt_no,
                          error=str(exc)[:500])
                tests = None
            else:
                plans.validate_tests(tests)
                if isinstance(tests, dict):
                    tests["provenance"] = prov
                log.event("proposal", provenance=prov, role="tester", attempt=attempt_no,
                          plan_id=plan_obj["plan_id"], solution_origin=solution_origin)
            log.event("attempt", provenance=prov, name=f"attempt {attempt_no}",
                      plan_id=plan_obj.get("plan_id"), round=rnd, planner=labels[i])
            check_start = len(log.checks)
            result = _execute(log, prov, attempt_no, plan_obj, tests, scenario_id)
            last_result = result
            failures = _failure_records(log, check_start)
            attempts.append({
                "attempt": attempt_no,
                "round": rnd,
                "planner": labels[i],
                "plan_id": result.get("plan_id"),
                "ok": result["ok"],
                "halted": result.get("halted"),
                "failed_checks": [c["name"] for c in failures],
                "tester_summary": None,
                "planner_recommendation": plan_obj.get("recommendation"),
                "runner_recommendation": result.get("recommendation"),
            })
            tracing.attempt(attempt_no, result, attempts[-1]["failed_checks"])
            log.event("attempt_result", provenance="runner", name=f"attempt {attempt_no}",
                      status="PASS" if result["ok"] else "FAIL",
                      failed=attempts[-1]["failed_checks"], round=rnd, planner=labels[i])
            if result["ok"]:
                return result, None
            executed.append((i, attempt_no, plan_obj, result, failures))
        if rnd > budget.max_revisions:
            break
        rejects = sum(p.get("recommendation") == "reject" and r.get("recommendation") == "reject"
                      for _, _, p, r, _ in executed)
        if executed and 2 * rejects > len(executed):
            # Configuration I: a majority, not every planner (H: unique-last-name kept revising
            # to the token cap because one lineage would not reject).
            log.event("revision_skipped", provenance=prov, round=rnd, rejects=rejects,
                      executed=len(executed),
                      msg="most planners recommended reject and the runner rejected their plans")
            break
        records = {i: _attempt_record(n, p, r, f) for i, n, p, r, f in executed}
        for i, n, plan_obj, result, failures in executed:
            lin = lineages[i]
            lin["history"].append({"record": records[i], "plan": plan_obj, "result": result,
                                   "failures": failures})
            others = [dict(records[j], author="another planner, same round")
                      for j in records if j != i]
            lin["plan"], lin["feedback"] = _revision_input(lin["history"], None, others)
        # A planner whose reply was invalid this round keeps its lineage and retries; one
        # that has no executed plan yet continues from another planner's.
        done = [i for i, *_ in executed]
        for n, lin in enumerate(lineages):
            if lin["plan"] is None:
                src = lineages[done[n % len(done)]]
                lin.update(plan=src["plan"], feedback=src["feedback"],
                           history=list(src["history"]))
    return last_result, None


def _run_solo(log: RunLog, prov: str, solution_origin: str, call, llm: LLM | None,
              hits: list[dict], plan_kwargs: dict, sfacts, scenario_id: str,
              budget: ReviewBudget, attempts: list[dict]) -> tuple[dict | None, str | None]:
    """Topology `solo` (see solo.py): plan, dry run, fix, execute, repair, in one
    conversation. Same runner executions and budget as `single`."""
    if llm is None:
        raise ValueError("topology solo needs a live model")
    messages: list[dict] = []
    initial = solo.first(plan_kwargs["scenario"],
                         plan_kwargs.get("contract", roles.PLAN_CONTRACT), hits)
    history: list[dict] = []
    best = None

    def ask(name: str, attempt: int, message: str, draft: dict | None = None,
            context: dict | None = None) -> tuple[dict, bool]:
        prefix, compaction = messages, None
        if SOLO_COMPACT:
            prefix, compaction = solo.compact(initial, history, best, draft)
        extra = {}
        if SOLO_SQL_RETRY and (attempt == 1 or draft is not None):
            patched = False

            def retry_strategy(plan, error):
                nonlocal patched   # one SQL retry per ask, also across a context lookup
                if patched:
                    return None
                retry = sql_retry.for_plan(plan, error, scenario_facts.plan_validator(sfacts),
                                           plan_kwargs["schema"])
                patched = retry is not None
                return retry

            extra["retry_strategy"] = retry_strategy
        if context is not None:
            # A private copy, built once: a second compact() would discard the requested facts.
            # Both calls share one transcript, as one repair request.
            prefix = [{"role": "system", "content": context_tool.SYSTEM}, *prefix[1:]]
            calls_before = budget.model_calls
            obj = call(name, context_tool.choose, message,
                       context_tool.SYSTEM, history=prefix, compaction=compaction,
                       validator=plan_kwargs["validator"], plan_schema=plan_kwargs["schema"],
                       **extra)
            if context_tool.is_request(obj):
                # The lookup itself is the only extra call: the follow-up gets what is left of
                # this repair's ordinary allowance (first call + retries).
                failed = budget.model_calls - calls_before - 1
                log.event("tool", provenance="runner", name="inspect_failed_sql", attempt=attempt,
                          plan_id=draft["plan_id"], stage=context["stage"],
                          snapshot_path=context.pop("_artifact_path"),
                          msg="requested bounded post-error catalog facts (not a verdict)")
                obj = call(name, roles.solo_plan, context_tool.facts_message(context),
                           context_tool.SYSTEM, history=prefix, compaction=compaction,
                           validator=plan_kwargs["validator"], schema=plan_kwargs["schema"],
                           retries=VALIDATION_RETRIES - failed, **extra)
            if not SOLO_COMPACT:
                # Later requests see an ordinary repair turn: no offer, wrapper or tool result.
                messages.extend([{"role": "user", "content": message},
                                 {"role": "assistant",
                                  "content": json.dumps(obj, ensure_ascii=False)}])
        else:
            obj = call(name, roles.solo_plan, message, solo.SYSTEM, history=prefix,
                       compaction=compaction, validator=plan_kwargs["validator"],
                       schema=plan_kwargs["schema"], **extra)
        obj = _tag(obj, attempt)
        return obj, _validate_plan(obj, sfacts, log, prov, attempt)

    message = initial
    parent = result = None
    preflight_checks = DRY_RUN_FIXES + 1 if DRY_RUN_FIXES > 0 else 0
    for attempt in range(1, budget.max_revisions + 2):
        draft_role = f"planner-{attempt}"
        try:
            plan_obj, prechecks_passed = ask(draft_role, attempt, message)
        except (LLMError, plans.PlanError) as exc:
            if not history:
                raise
            log.event("revision_invalid", provenance=prov, attempt=attempt,
                      parent_plan_id=parent, error=str(exc)[:500])
            return result, f"revision invalid: {exc}"
        retained = None
        fell_back = False
        for check in range(1, preflight_checks + 1):
            again = f"-{check}" if check > 1 else ""
            captured = [] if (SOLO_FAILURE_CONTEXT and check < preflight_checks
                              and context_tool.can_offer(llm, budget)) else None
            capture_kwargs = {"failure_context_sink": captured} if captured is not None else {}
            report = runner_api.dry_run(scenario_id, scenario_facts.runner_plan(plan_obj), **capture_kwargs)
            dry_run_path = f"agents/preflight-{attempt}{again}.json"
            log.write_json(dry_run_path, report)
            context = None
            if captured:
                snapshot_path = f"agents/failure-context-{attempt}{again}.json"
                log.write_json(snapshot_path, captured[0])
                if captured[0].get("status") == "available" and context_tool.can_offer(llm, budget):
                    context = {**captured[0], "_artifact_path": snapshot_path}
            log.event("tool", name="preflight", attempt=attempt, plan_id=plan_obj["plan_id"],
                      first_error=report["first_error"], problems=swarm.problems(report),
                      msg="dry run of the plan (not a verdict)")
            if SOLO_REPAIR_FALLBACK and prechecks_passed:
                retained = plan_obj, f"agents/{draft_role}.json", dry_run_path
            if check == preflight_checks:
                break
            # With MIGPROTO_DRY_RUN_FACTS the report names its problems, so a clean one needs no
            # call.
            if not (swarm.problems(report) if "flags" in report else
                    report["first_error"] or any(p.get("writes") for p in report["probes"])):
                break
            draft_role = f"planner-{attempt}-preflight{again}"
            try:
                plan_obj, prechecks_passed = ask(draft_role, attempt,
                                                solo.after_dry_run(report), draft=plan_obj,
                                                context=context)
            except PreDispatchBudgetRefusal as exc:
                if retained is None:
                    raise
                budget.check_wall()
                plan_obj, draft_path, dry_run_path = retained
                log.event("solo_repair_fallback", provenance=prov, attempt=attempt,
                          plan_id=plan_obj["plan_id"], draft_path=draft_path,
                          dry_run_path=dry_run_path, limit=exc.limit, reason=str(exc),
                          remaining=budget.snapshot()["remaining"])
                fell_back = True
                break
            except (LLMError, plans.PlanError) as exc:
                log.event("preflight_fix_invalid", provenance=prov, attempt=attempt,
                          plan_id=plan_obj["plan_id"], error=str(exc)[:500])
                break
        log.event("proposal", provenance=prov, role="planner", attempt=attempt,
                  plan_id=plan_obj["plan_id"], solution_origin=solution_origin,
                  parent_plan_id=parent, recommendation=plan_obj.get("recommendation"))
        log.event("attempt", provenance=prov, name=f"attempt {attempt}",
                  plan_id=plan_obj["plan_id"])
        check_start = len(log.checks)
        if fell_back:
            budget.check_wall()
        result = _execute(log, prov, attempt, plan_obj, None, scenario_id)
        failures = _failure_records(log, check_start)
        attempts.append({
            "attempt": attempt, "plan_id": result.get("plan_id"), "ok": result["ok"],
            "halted": result.get("halted"), "failed_checks": [c["name"] for c in failures],
            "tester_summary": None,
            "planner_recommendation": plan_obj.get("recommendation"),
            "runner_recommendation": result.get("recommendation"),
        })
        tracing.attempt(attempt, result, attempts[-1]["failed_checks"])
        log.event("attempt_result", provenance="runner", name=f"attempt {attempt}",
                  status="PASS" if result["ok"] else "FAIL",
                  failed=attempts[-1]["failed_checks"])
        if result["ok"] or fell_back:
            return result, None
        if (plan_obj.get("recommendation") == "reject"
                and result.get("recommendation") == "reject"):
            log.event("revision_skipped", provenance=prov, name=f"attempt {attempt}",
                      msg="planner recommended reject and the runner rejected the plan")
            break
        parent = plan_obj["plan_id"]
        history.append({"record": _attempt_record(attempt, plan_obj, result, failures),
                        "plan": plan_obj, "result": result, "failures": failures})
        if _stalled(history):
            log.event("stalled", provenance=prov, attempt=attempt, limit=STALL_STOP)
            return result, f"no progress in {STALL_STOP} attempts"
        best = max(reversed(history), key=lambda h: _progress(h["record"]))
        message = solo.after_failure(
            _evidence(result, failures), best["record"]["attempt"], attempt,
            _repeated(history[-1], history[-2]) if REPEAT_NOTICE and len(history) > 1 else None)
        history[-1]["feedback"] = message
    return result, None


def _run_swarm(log: RunLog, prov: str, solution_origin: str, call, llm: LLM | None,
               investigation: dict, plan_kwargs: dict, sfacts, scenario_id: str,
               budget: ReviewBudget, attempts: list[dict]) -> tuple[dict | None, str | None]:
    """Topology `swarm` (see swarm.py): many planners, dry-run filter, one runner execution per
    round, facts shared through a trail. Returns (last runner result, FAIL reason)."""
    if llm is None:
        raise ValueError("topology swarm needs a live model")
    if SWARM_SIZE < 1:
        raise ValueError("MIGPROTO_SWARM_SIZE must be at least 1")
    trail: list[dict] = []
    tried: set[str] = set()
    history: list[dict] = []
    last_result = None
    pick = swarm.rank if SWARM_V2 else swarm.shortlist

    def dry_run_all(proposed: list[dict], reports: dict[str, dict], rnd: int) -> list[dict]:
        candidates = swarm.merge(proposed)
        todo = [c for c in candidates if c["key"] not in reports]
        width = DRY_RUNS_AT_ONCE if SWARM_V2 else 1
        for at in range(0, len(todo), width):
            budget.check_wall()
            batch = todo[at:at + width]
            for c, (report, exc) in zip(batch, _parallel([
                    lambda c=c: runner_api.dry_run(scenario_id,
                                                   scenario_facts.runner_plan(c["plan"]))
                    for c in batch])):
                if exc is not None:
                    raise exc
                reports[c["key"]] = report
        for c in candidates:
            c["report"] = reports[c["key"]]
            n = list(reports).index(c["key"]) + 1
            log.write_json(f"agents/swarm-{rnd}-{n}.json", {
                "planners": c["planners"], "plan": c["plan"], "dry_run": c["report"]})
        return candidates

    def repair_job(c: dict, rnd: int, again: str):
        client, i = copy.copy(llm), c["planners"][0] - 1
        return lambda: call(f"planner-{rnd}-{i + 1}-repair{again}", roles.plan, investigation,
                            client=client, focus=swarm.focus(i, persist=True),
                            preflight=c["report"], previous=c["plan"], **plan_kwargs)

    for rnd in range(1, budget.max_revisions + 2):
        size = _swarm_size(budget, log, prov, rnd)
        grow = SWARM_V2 and SWARM_GROW
        if grow:
            size = min(size, 1 if rnd == 1 else GROW_TO)
        base = feedback = None
        if history:
            base, feedback = _revision_input(history, None)
        shown = swarm.render_trail(trail) if SWARM_SHARE and trail else None

        def plan_job(i: int, base=base, feedback=feedback, shown=shown, rnd=rnd):
            client = copy.copy(llm)   # own trace name per thread, shared budget
            extra = {"focus": swarm.focus(i, persist=SWARM_V2), "trail": shown}
            # Even planners repair the best executed plan, odd ones start again.
            if base is not None and i % 2 == 0:
                extra.update(feedback=feedback, previous=base)
            return lambda: call(f"planner-{rnd}-{i + 1}", roles.plan, investigation,
                                client=client, **extra, **plan_kwargs)

        proposed: list[dict] = []
        reports: dict[str, dict] = {}
        spent: BudgetExceeded | None = None   # no more model calls; plans already here still count

        def send(wave) -> None:
            """Ask these planners at once; keep the plans that came back."""
            nonlocal spent
            for i, (obj, exc) in zip(wave, _parallel([plan_job(i) for i in wave], True)):
                if exc is None:
                    proposed.append({"planner": i + 1, "plan": obj})
                elif isinstance(exc, BudgetExceeded):
                    spent = exc
                elif isinstance(exc, (LLMError, plans.PlanError)):
                    log.event("candidate_invalid", provenance=prov, round=rnd, planner=i + 1,
                              error=str(exc)[:500])
                else:
                    raise exc

        waves = ([range(SWARM_SCOUTS), range(SWARM_SCOUTS, size)]
                 if 0 < SWARM_SCOUTS < size else [range(size)])
        for wave in waves:
            send(wave)
            if spent and not proposed:
                raise spent
            candidates = dry_run_all(proposed, reports, rnd)
            options = pick(candidates, tried)
            if spent:
                break
            if len(waves) > 1 and wave is waves[0]:
                agreed = swarm.agreed(options, len(wave))
                log.event("swarm_scouts", provenance=prov, round=rnd, scouts=len(wave),
                          agreed=agreed, msg="scouts agree on one clean behaviour" if agreed
                          else "scouts disagree or failed the dry run; sending the rest")
                if agreed:
                    size = len(wave)
                    break
        for fix in range(1, DRY_RUN_FIXES + 1):
            if grow and size < GROW_TO and not spent and (
                    fix == 2 or not options) and _broken(options):
                more = range(size, GROW_TO)
                size = GROW_TO
                log.event("swarm_grow", provenance=prov, round=rnd, planners=len(more),
                          msg="one planner and its fix were not enough; sending more")
                send(more)
                candidates = dry_run_all(proposed, reports, rnd)
                options = pick(candidates, tried)
            if not (SWARM_V2 and not spent and options and _broken(options)):
                break
            # Every plan has a known problem: each planner sees its own dry run and fixes it
            # before anything is executed. Later waves fix the better half of the newest plans.
            again = f"-{fix}" if fix > 1 else ""
            broken = [c for c in options if swarm.problems(c["report"])]
            if fix > 1:
                newest = {swarm.fingerprint(p["plan"]) for p in
                          {p["planner"]: p for p in proposed}.values()}
                broken = [c for c in broken if c["key"] in newest]
                broken = broken[:(len(broken) + 1) // 2]
                if not broken:
                    break
            log.event("swarm_repair", provenance=prov, round=rnd, plans=len(broken),
                      msg="no plan had a clean dry run; its planner fixes each one first")
            for c, (obj, exc) in zip(broken, _parallel([
                    repair_job(c, rnd, again) for c in broken], True)):
                if exc is None:
                    proposed.append({"planner": c["planners"][0], "plan": obj})
                elif isinstance(exc, BudgetExceeded):
                    spent = exc
                elif isinstance(exc, (LLMError, plans.PlanError)):
                    log.event("candidate_invalid", provenance=prov, round=rnd,
                              planner=c["planners"][0], error=str(exc)[:500])
                else:
                    raise exc
            candidates = dry_run_all(proposed, reports, rnd)
            options = pick(candidates, tried)
        log.event("swarm_round", provenance=prov, round=rnd, planners=size,
                  valid=len(proposed), distinct=len(candidates),
                  dry_run_errors=sum(bool(c["report"].get("first_error")) for c in candidates),
                  options=len(options),
                  problems=([swarm.problems(c["report"]) for c in options]
                            if SWARM_V2 else None),
                  msg="planners proposed, identical plans merged, each distinct plan dry-run")
        if not options:
            if spent:
                raise spent
            if not candidates and rnd == 1:
                raise LLMError("no swarm planner produced a valid plan")
            if rnd > budget.max_revisions:
                break
            continue   # only repeats or invalid replies: explore again
        chosen, how = options[0], "dry-run facts" if SWARM_V2 else "majority"
        if SWARM_SHARE and len(options) > 1 and not SWARM_V2 and not spent:
            try:
                choice = call(f"selector-{rnd}", roles.select_plan, swarm.select_prompt(
                    plan_kwargs["scenario"], plan_kwargs.get("contract", roles.PLAN_CONTRACT),
                    options, trail), swarm.SELECT_SYSTEM,
                    validator=swarm.select_validator(len(options)),
                    schema=swarm.select_schema(len(options)))
                chosen, how = options[choice["choice"] - 1], "selector"
            except LLMError as exc:
                log.event("selector_invalid", provenance=prov, round=rnd, error=str(exc)[:500])
        attempt = len(attempts) + 1
        plan_obj = _tag(chosen["plan"], attempt)
        tried.add(chosen["key"])
        log.event("proposal", provenance=prov, role="planner", attempt=attempt,
                  plan_id=plan_obj["plan_id"], solution_origin=solution_origin,
                  parent_plan_id=base["plan_id"] if base else None,
                  recommendation=plan_obj.get("recommendation"), round=rnd,
                  planner=",".join(map(str, chosen["planners"])), chosen_by=how,
                  support=chosen["support"])
        log.event("attempt", provenance=prov, name=f"attempt {attempt}",
                  plan_id=plan_obj["plan_id"], round=rnd)
        check_start = len(log.checks)
        result = _execute(log, prov, attempt, plan_obj, None, scenario_id)
        last_result = result
        failures = _failure_records(log, check_start)
        attempts.append({
            "attempt": attempt, "round": rnd,
            "planner": ",".join(map(str, chosen["planners"])),
            "plan_id": result.get("plan_id"), "ok": result["ok"],
            "halted": result.get("halted"),
            "failed_checks": [c["name"] for c in failures],
            "tester_summary": None,
            "planner_recommendation": plan_obj.get("recommendation"),
            "runner_recommendation": result.get("recommendation"),
        })
        tracing.attempt(attempt, result, attempts[-1]["failed_checks"])
        log.event("attempt_result", provenance="runner", name=f"attempt {attempt}",
                  status="PASS" if result["ok"] else "FAIL",
                  failed=attempts[-1]["failed_checks"], round=rnd)
        if result["ok"]:
            return result, None
        if spent:
            raise spent
        rejects = sum(c["plan"].get("recommendation") == "reject" for c in proposed)
        if 2 * rejects > len(proposed) and result.get("recommendation") == "reject" \
                and plan_obj.get("recommendation") == "reject" and (rnd > 1 or not SWARM_V2):
            log.event("revision_skipped", provenance=prov, round=rnd, rejects=rejects,
                      msg="most planners recommended reject and the runner rejected the plan")
            break
        record = _attempt_record(attempt, plan_obj, result, failures)
        history.append({"record": record, "plan": plan_obj, "result": result,
                        "failures": failures})
        if _stalled(history):
            log.event("stalled", provenance=prov, attempt=attempt, limit=STALL_STOP)
            return last_result, f"no progress in {STALL_STOP} attempts"
        trail += [swarm.trail_entry(c) for c in candidates if c["key"] != chosen["key"]]
        trail.append(swarm.trail_entry(chosen, record))
    return last_result, None


def _broken(options: list[dict]) -> bool:
    """No plan without a known problem."""
    return not options or bool(swarm.problems(options[0]["report"]))


def _swarm_size(budget: ReviewBudget, log: RunLog, prov: str, rnd: int) -> int:
    """Planners this round: SWARM_SIZE, or as many as the remaining budget pays for at this
    review's average tokens per call, keeping one call back for the selector."""
    if rnd == 1 or not budget.model_calls:
        return max(1, min(SWARM_SIZE, budget.max_model_calls - budget.model_calls))
    per_call = budget.total_tokens / budget.model_calls
    by_tokens = (int((budget.max_total_tokens - budget.total_tokens) // per_call) - 1
                 if per_call else SWARM_SIZE)
    by_calls = budget.max_model_calls - budget.model_calls - 1
    size = max(1, min(SWARM_SIZE, by_tokens, by_calls))
    if size < SWARM_SIZE:
        log.event("round_narrowed", provenance=prov, round=rnd, planners=size,
                  msg=f"remaining budget pays for {size} of {SWARM_SIZE} planners")
    return size


def _affordable(lineages: list[dict], budget: ReviewBudget, log: RunLog, prov: str,
                rnd: int) -> list[int]:
    """Configuration I: indexes of the lineages to revise this round. A round costs a planner
    and a tester call per lineage; when the remaining token or call budget (at this review's
    average tokens per call) cannot pay for every lineage, revise only the ones that got
    furthest, so the budget goes to the closest plans instead of a round cut off mid-way."""
    k = len(lineages)
    per_call = budget.total_tokens / budget.model_calls if budget.model_calls else 0
    by_tokens = (int((budget.max_total_tokens - budget.total_tokens) // (2 * per_call))
                 if per_call else k)
    by_calls = (budget.max_model_calls - budget.model_calls) // 2
    n = max(1, min(k, by_tokens, by_calls))
    order = sorted(range(k), key=lambda i: max(
        (_progress(h["record"]) for h in lineages[i]["history"]), default=(-1, 0)),
        reverse=True)
    active = sorted(order[:n])
    if n < k:
        log.event("round_narrowed", provenance=prov, round=rnd, planners=n,
                  msg=f"remaining budget pays for {n} of {k} planners; revising the ones that "
                      "got furthest")
    return active


def _validate_plan(plan_obj: dict, sfacts, log: RunLog | None = None,
                   prov: str | None = None, attempt: int | None = None) -> bool:
    """Validate hard requirements and report whether the advisory prechecks also passed."""
    try:
        scenario_facts.plan_validator(sfacts)(plan_obj)
    except scenario_facts.PreCheckError as exc:
        # chat_json already let this plan through after its last retry; record it and let
        # the runner judge the plan.
        if log is not None:
            log.event("precheck_not_met", provenance=prov, attempt=attempt,
                      plan_id=plan_obj.get("plan_id"), msg=str(exc)[:500])
        return False
    return True


def _finish(ok: bool, verdict: str, source: str, topology: str, model: str | None,
            score: dict | None, attempts: list[dict], budget: ReviewBudget,
            reason: str | None = None, scenario: str | None = None) -> dict:
    last = attempts[-1] if attempts else {}
    planner_rec = last.get("planner_recommendation")
    runner_rec = last.get("runner_recommendation")
    return {
        "ok": ok,
        "verdict": verdict,
        "scenario": scenario,
        # Planner's conclusion (agent claim) next to the runner's reading of its result.
        "recommendation": planner_rec,
        "runner_recommendation": runner_rec,
        "recommendation_agrees": (planner_rec == runner_rec
                                  if planner_rec and runner_rec else None),
        "source": source,
        "topology": topology,
        "model": model,
        "provenance": agent(model) if model else SCRIPTED,
        "investigator": ({k: score[k] for k in (
            "precision", "recall", "false_positives", "false_negatives", "invalid_refs"
        )} if score else None),
        "attempts": attempts,
        "revision_exercised": len(attempts) > 1,
        "revision_fixed_failures": len(attempts) > 1 and ok and not attempts[0]["ok"],
        "agent_totals": budget.snapshot(),
        "reason": reason,
    }
