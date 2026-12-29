# Swarm Specialists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the known hole in the dry run, measure whether any bad plans still get past it, and only then build and test specialist agents that try to break plans.

**Architecture:** Tasks 1 and 2 use no model. They improve the dry run and measure its misses on saved plans. A gate follows. Tasks 3 to 5 are built only if the gate opens: code that runs a specialist's test on a throwaway database, the specialist prompts, and an offline evaluation against known runner verdicts. Adding specialists to the live swarm is a separate, later plan.

**Tech Stack:** Python 3.12, psycopg 3, Postgres 15 (local Docker), pytest, Qwen3.8-27B on vLLM 0.27.1 (Task 5 only).

**Spec:** [docs/decisions/swarm-specialists.md](../../../decisions/swarm-specialists.md)

## Global Constraints

- Agents propose, the runner decides. Nothing here sets or changes a runner verdict.
- Never show agents scripted solutions, expected verdicts, reference patches, `examples/` outcomes, or results of Saleor's tests.
- Plan SQL runs only on local databases named `migproto_run_*`, through `db.run_guarded`.
- `solo` and `swarm` get the same dry run. Task 1 must be finished before any comparison review starts.
- New agent behaviour is off by default. Results go to new files; never overwrite old ones.
- Total model parameters stay at or below 33B. NVIDIA Brev is prohibited.
- Task 5 uses a GPU on the Slurm cluster: ask the user first, use `salloc`, check the time limit, release the node when done.
- Commit locally; never push. Never stage `migproto/ui/static/` or `.claude/`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus

- **Empty text and NULL are different values.** A write of `""` read back as NULL is a lost write. (Task 3)
- **A test that names a stage the plan does not have** is an invalid test, not a broken plan. (Task 3)
- **A value containing quotes, `%` or non-ASCII text** is stored and compared exactly. (Task 3)
- **A stage that fails only because of a row a test wrote** is a real finding and must name that stage. (Task 3)
- **A specialist that returns no tests** means "found nothing", not an error. (Task 4)

---

### Task 1: The dry run flags a write that is not kept

Today a plan passes the dry run if a trigger puts the old value back after a write: both columns agree, so nothing is flagged. Two real cases, both in `runs/sweep-20261225-thinking/`: `raw-sql-rename-t2048` plan 1 loses edits made by the new version, and `rename-note-t2048` plan 2 loses the note when the new version creates a customer. The runner failed both.

**Files:**
- Modify: `migproto/preflight.py` (`probe`, `probe_inserts`, `_Facts.after_probe`)
- Test: `tests/migrations/test_dry_run_facts.py`

**Interfaces:**
- Produces: with `FACTS` on, each entry in `report["probes"][i]["writes"]` has `"written": {column: value}`. New flag text: `"{point}, the value written to {column} is not kept: {write}"`.

- [ ] **Step 1: Write the failing tests**

```python
ADD_COPY = ("ALTER TABLE account_user ADD COLUMN customer_note text",
            "UPDATE account_user SET customer_note = note")
OLD_WINS = ("CREATE FUNCTION s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "NEW.customer_note := NEW.note; RETURN NEW; END; $$",
            "CREATE TRIGGER s BEFORE INSERT OR UPDATE ON account_user FOR EACH ROW "
            "EXECUTE FUNCTION s()")


def test_a_new_version_write_that_is_put_back_is_flagged(monkeypatch):
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *OLD_WINS),
                   DEPLOY, RETIRE)
    assert any("the value written to customer_note is not kept" in f for f in flags), flags


def test_a_lost_value_on_insert_is_flagged(monkeypatch):
    fn, trigger = OLD_WINS
    insert_only = (fn, trigger.replace("INSERT OR UPDATE", "INSERT"))
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *insert_only),
                   DEPLOY, RETIRE)
    assert any("customer_note is not kept: INSERT" in f for f in flags), flags


def test_the_new_column_may_ignore_writes_before_the_deploy(monkeypatch):
    flags = _flags(monkeypatch, "rename-note", _sql("expand", *ADD_COPY, *OLD_WINS),
                   DEPLOY, RETIRE)
    assert not any(f.startswith("before deploy") for f in flags), flags
```

- [ ] **Step 2: Run them and see the first two fail**

Run: `uv run pytest -q tests/migrations/test_dry_run_facts.py -k "put_back or lost_value or may_ignore_writes"`
Expected: `2 failed, 1 passed`

- [ ] **Step 3: Implement**

  - `probe`: `written` is `{col: value}`.
  - `probe_inserts`: `written` holds every named text column the INSERT lists, with its value.
  - `after_probe`: for a write with no error, flag each `written` column whose value in `after` differs. Skip the new column before the deploy, as the existing error rule does.
  - Leave reports unchanged when `FACTS` is off.

- [ ] **Step 4: Run the dry-run tests**

Run: `uv run pytest -q tests/migrations/test_dry_run_facts.py tests/migrations/test_preflight.py`
Expected: all pass

- [ ] **Step 5: Commit** `migproto/preflight.py tests/migrations/test_dry_run_facts.py` as "Dry run: flag a write that is not kept"

---

### Task 2: Measure what the dry run still misses

**Files:**
- Create: `scripts/dry_run_accuracy.py`
- Test: `tests/migrations/test_dry_run_accuracy.py`

**Interfaces:**
- Consumes: rows from `scripts/replay_candidates.py` (`review`, `candidate`, `scenario`, `verdict`) and its `jobs(review: Path) -> list[dict]`.
- Produces: `tally(rows: list[dict]) -> dict` with keys `bad`, `bad_flagged`, `bad_missed`, `good`, `good_flagged`, `not_judged`. Each input row has `verdict` and `problems: int`. The command writes one JSON line per plan, with `review`, `candidate`, `scenario`, `verdict`, `problems` and `flags`.

Usage: `uv run python scripts/dry_run_accuracy.py --replay <replay.jsonl> --out <new.jsonl> [--workers 3] <review folder> ...`

- [ ] **Step 1: Write the failing test**

```python
def test_tally_separates_misses_from_false_alarms_and_unjudged_plans():
    rows = [{"verdict": v, "problems": p} for v, p in
            [("FAIL", 2), ("FAIL", 0), ("PASS", 0), ("PASS", 1), ("TIMEOUT", 0), ("ERROR", 0)]]
    assert tally(rows) == {"bad": 2, "bad_flagged": 1, "bad_missed": 1,
                           "good": 2, "good_flagged": 1, "not_judged": 2}
```

- [ ] **Step 2: Run it and see it fail** with an import error

Run: `uv run pytest -q tests/migrations/test_dry_run_accuracy.py`

- [ ] **Step 3: Implement** the script. Set `MIGPROTO_DRY_RUN_FACTS=1` before importing `migproto`, call `runner_api.dry_run`, count problems with `swarm.problems`, and refuse to overwrite `--out`.

- [ ] **Step 4: Run the test**, expected `1 passed`, then run the script on every saved plan with a runner verdict: the 59 pilot plans and the 49 plans from this morning's sweep.

Required before continuing: `good_flagged` is 0. A false alarm means Task 1 is wrong; fix it there.

- [ ] **Step 5: Run the full suite and the end-to-end loop**

Run: `uv run pytest -q` and `uv run migproto agent-loop --proposals scripted`
Expected: no failures, and `PASS`

- [ ] **Step 6: Commit** the script, its test and the result file `docs/research/dry-run-accuracy-20261225.jsonl` as "Measure dry-run misses on saved plans"

---

### Gate: is there anything left for specialists to find?

The saved plans above cannot answer this, because the dry run has been improved using them. The `solo` against `swarm` comparison will produce new plans: every swarm review saves all of its candidates.

1. After that comparison, run `replay_candidates.py` and `dry_run_accuracy.py` on its swarm reviews.
2. **`bad_missed` of 5 or more: build Tasks 3 to 5.**
3. **Fewer than 5: stop.** Look at each miss, and add a rule to the dry run if one would catch it. Record the count in the spec.

The number 5 is a judgement: with fewer, Task 5 could not show whether specialists help.

---

### Task 3: Run a specialist's test on a throwaway database

The specialist chooses what to try. **Code decides what is correct:** a read must return the last value written in that test, or the row's original value if nothing was written. A model never supplies the expected answer.

**Files:**
- Create: `migproto/attacks.py`
- Modify: `migproto/preflight.py` (move the row-copy SQL out of `probe_inserts` so both use it)
- Test: `tests/test_attacks.py`

**Interfaces:**
- Produces:
  - A test is `{"id": str, "row": "existing" | "new", "steps": [{"after": "start" | <stage id>, "app": "old" | "new", "op": "create" | "write" | "read", "value": str | None}]}`.
  - `validate_attacks(obj: dict) -> dict` checks `{"attacks": [...]}`: at most 4 tests, at most 8 steps each. Raises `plans.PlanError`.
  - `invalid_reason(attack: dict, plan: dict, scenario: Scenario) -> str | None`
  - `run_attacks(scenario_id: str, plan: dict, attacks: list[dict]) -> dict` returns `{"results": [{"id", "status": "held" | "broken" | "invalid", "finding": str | None}], "stage_error": {"stage", "error"} | None}`

**Rules:**
- Each test uses its own row, and its writes are committed, so a value must survive later stages.
- A version reads and writes `customer_note` if its models have that column (`preflight.model_columns`), else `note`. If it has neither, the test is invalid.
- A test is invalid if it names an unknown stage, runs steps out of stage order, uses the old version from `retire_old` on, uses the new version before `deploy_new`, writes a value over 255 characters from the new version, or has `create` anywhere but first in a `new` row.
- `create` lists exactly the columns that version's models have, like Django's ORM does.

- [ ] **Step 1: Write the failing tests**, on `rename-note`, using `ADD_COPY` and `OLD_WINS` from Task 1 for the bad plan and `proposals/scripted/plan_v2.json` for the good one

```python
def step(after, app, op, value=None):
    return {"after": after, "app": app, "op": op, "value": value}


def test_new_write_put_back_is_broken_and_a_good_plan_holds():
    attack = {"id": "a", "row": "existing", "steps": [
        step("deploy", "new", "write", "x"), step("deploy", "old", "read")]}
    out = run_attacks("rename-note", BAD, [attack])["results"][0]
    assert out["status"] == "broken" and "expected 'x'" in out["finding"]
    good = {**attack, "steps": [{**s, "after": "deploy_new"} for s in attack["steps"]]}
    assert run_attacks("rename-note", GOOD, [good])["results"][0]["status"] == "held"


@pytest.mark.parametrize("value", ["", "it's 100% \"ok\" ✓ 配達", None])
def test_values_come_back_exactly_after_the_last_stage(value):
    attack = {"id": "a", "row": "existing", "steps": [
        step("deploy_new", "old", "write", value), step("contract", "new", "read")]}
    assert run_attacks("rename-note", GOOD, [attack])["results"][0]["status"] == "held"


@pytest.mark.parametrize("bad_step", [
    step("no-such-stage", "old", "read"), step("contract", "old", "read"),
    step("expand", "new", "read"), step("deploy_new", "new", "write", "x" * 256)])
def test_impossible_tests_are_invalid_not_broken(bad_step):
    attack = {"id": "a", "row": "existing", "steps": [bad_step]}
    assert run_attacks("rename-note", GOOD, [attack])["results"][0]["status"] == "invalid"


def test_a_stage_that_fails_on_a_written_row_is_reported():
    plan = {"plan_id": "p", "summary": "s", "stages": [
        {"id": "deploy", "kind": "deploy_new", "migration": "apply"},
        {"id": "retire", "kind": "retire_old"},
        {"id": "limit", "kind": "sql", "phase": "contract", "sql": [
            "ALTER TABLE account_user ADD CHECK (note IS DISTINCT FROM 'boom')"]}]}
    attack = {"id": "a", "row": "existing", "steps": [step("deploy", "old", "write", "boom")]}
    out = run_attacks("rename-db-column", plan, [attack])
    assert out["stage_error"]["stage"] == "limit"
```

- [ ] **Step 2: Run them and see them fail** with an import error

Run: `uv run pytest -q tests/test_attacks.py`

- [ ] **Step 3: Implement.** Clone with `db.new_run_db("attacks")` and always drop it. Pass every value as a query parameter.

- [ ] **Step 4: Run** `uv run pytest -q tests/test_attacks.py tests/migrations/test_preflight.py tests/migrations/test_dry_run_facts.py`, expected: all pass

- [ ] **Step 5: Commit** as "Run a specialist's test on a throwaway database"

---

### Task 4: The specialist prompts

**Files:**
- Create: `migproto/agents/specialists.py`
- Test: `tests/agents/test_specialists.py`

**Interfaces:**
- Consumes: `validate_attacks` from Task 3, and `roles._llm_call`.
- Produces: `SPECIALISTS: tuple[tuple[str, str], ...]`, `ATTACK_SCHEMA: dict`, and `attack(source: str, llm: LLM, name: str, plan: dict, transcript: list, scenario: str, contract: str) -> dict` returning `{"attacks": [...]}`.

`SPECIALISTS`, exactly:

| Name | Question |
|---|---|
| `old_writes` | Can a value written by the OLD version be lost, changed, or not seen by the NEW version, now or after a later stage? |
| `new_writes` | Can a value written by the NEW version be lost, changed, or not seen by the OLD version, now or after a later stage? |
| `existing_rows` | Can a row that existed before the rollout lose or change its value, or make a stage fail? |
| `new_rows` | Can either version fail to create a customer at some stage, or lose what it created? |

The prompt gives the scenario, the contract, the plan, the one question, the test format and the Task 3 rules for a valid test. It says that code computes the expected values, and that returning no tests is right when the specialist finds no weakness.

- [ ] **Step 1: Write the failing tests**
  - `test_each_specialist_sees_only_its_own_question`: each prompt contains its own question and none of the other three.
  - `test_no_tests_is_a_valid_answer`: a reply of `{"attacks": []}` is returned unchanged.
  - `test_prompts_contain_no_answers`: for every scenario, no prompt contains a value from `_scripted_answers()` or `_verdict_labels()`, or any of `FORBIDDEN_PATHS`. All three are in `tests/agents/test_prompt_isolation.py`.

- [ ] **Step 2: Run them and see them fail** with an import error: `uv run pytest -q tests/agents/test_specialists.py`

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run** `uv run pytest -q tests/agents`, expected: all pass

- [ ] **Step 5: Commit** as "Specialist prompts: one kind of failure each"

---

### Task 5: Do specialists find what the dry run misses?

**Files:**
- Create: `scripts/arc/eval_specialists.py`
- Test: `tests/test_eval_specialists.py`
- Modify: `docs/decisions/swarm-specialists.md` (results)

**Interfaces:**
- Consumes: Task 2's rows, Task 3's `run_attacks`, Task 4's `attack`.
- Produces: `score(rows: list[dict]) -> dict` with `missed_bad`, `found`, `good`, `false_alarms`, `invalid_tests`, `tests`, `tokens`. A plan counts as broken if any test is `broken` or `stage_error` is set.

**Plans used:** only those the dry run called clean, from the comparison batch: every bad one, and the same number of good ones chosen with `random.Random(0)`.

**Decision rule, fixed now:** plan the live integration only if `found` is at least half of `missed_bad` and `false_alarms` is at most 10% of `good`. Otherwise record the result and stop.

- [ ] **Step 1: Write the failing test** `test_score_counts_plans_not_tests`: a bad plan broken by two tests adds 1 to `found`, a good plan with a `stage_error` adds 1 to `false_alarms`, and an `invalid` test changes neither.

- [ ] **Step 2: Run it and see it fail:** `uv run pytest -q tests/test_eval_specialists.py`

- [ ] **Step 3: Implement** the script. Save each reply and result as it arrives. Refuse to overwrite `--out`.

- [ ] **Step 4: Run** the test, expected: pass

- [ ] **Step 5: Ask the user for the GPU time.** Four calls per plan. State the plan count and an estimate from the comparison batch's speed.

- [ ] **Step 6: Run it, release the GPU, and write the result** in the spec, whatever it is

- [ ] **Step 7: Commit** as "Specialists: offline evaluation"
