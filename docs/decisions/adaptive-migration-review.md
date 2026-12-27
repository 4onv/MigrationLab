# Adaptive migration review under constrained inference budgets

Status: accepted research direction. Experiments are proposed.

Can execution-guided agents with adaptive context acquisition and repair strategies perform reliable database migrations under constrained inference budgets?

Keep `solo` as the default and the small-model baseline. The original hypothesis that several small-model agents could outperform one small-model agent and a single strong reference model remains open. Count every model, including inactive experts and auxiliary models, against the 33B total parameter limit for small-model systems. Report the strong reference separately. See [model inventory](../model-inventory.md).

## Broad reasoning freedom, narrow execution authority

An agent can submit a plan directly or request context as questions arise. In this design, the runner owns typed, read-only tools for schema and constraint metadata, relevant application references, and bounded aggregate profiles. Use allowlisted inputs and capped fields and results. Each response identifies the run, attempt, stage or step, application version and database or schema state where available. Mark missing scope and unresolved facts as unknown. Record tool requests, responses and provenance, and keep evidence distinct from agent inferences. Claims cite observation IDs when based on runner checks. Meter model calls, tokens, time and tool use within the review budget.

For example, after a unique violation during a backfill, the agent could ask which columns or expressions belong to the actual constraint, whether its index has a predicate, and which foreign keys or application operations depend on those fields. If it needs more evidence, it could request an aggregate collision profile for the relevant stage and schema. The agent uses those facts to decide whether the backfill, its ordering or the design needs repair. The tool supplies facts without a hardcoded interpretation of the error.

Tool responses exclude user rows, reference plans, held-out cases, expected answers and second-judge results. Agents propose SQL in candidate plans. Tool calls confer no authority to execute arbitrary SQL or override validation, mandatory checks, the retirement gate or either judge. All plans go through `runner_api.execute_plan`. Preflight remains advisory. Only the runner creates executed check observations and its verdict.

## Adaptive repair and selective specialists

Let the planner justify the smallest adequate repair scope, from one statement to a stage to the plan architecture, and widen it when evidence shows a local fix is inadequate. The controller applies the edit deterministically, verifies that all portions outside the declared scope are unchanged and revalidates the complete assembled plan. Its execution uses the existing checks and judging path.

Give a lead planner the allowed plan and evidence state. Invoke a database, application compatibility or reliability specialist only when a specific unresolved question warrants it. Specialists share scoped evidence and claims with the lead, and their calls count against the same review budget.

## Experiment sequence

Address the [Phase 8 diagnostic limitations](phase8-dry-run-diagnosis.md#limitations) first. Local prototyping can proceed in parallel while preserving the fixed Phase 9 settings. Use opt-in settings and record them per run.

1. Measure the current full-history `solo` baseline.
2. Preregister the paired [Phase 9](phase7-10-handoff.md#phase-9--measure-one-live-change) comparison of full-plan retry and fixed one-statement SQL retry. Hold diagnosis and all other settings constant. Prespecify validity and token outcomes for the saved syntax failures and record both judge outcomes where available.
3. Isolate on-demand context and adaptive repair in separate comparisons against matched controls before testing them together.
4. Compare selective specialists with the matched solo configuration. Include the original swarm comparison where it tests the multi-agent hypothesis.
5. Evaluate a strong reference on the same cases under explicit budgets and report it separately.

Control budgets and settings within comparisons. Test generalization on held-out cases after the development gates. Measure joint correctness from the project-authored runner and Saleor's separate judge, reporting both outcomes and all attempts. Track tokens, costs, model and tool calls, latency, invalid replies, regressions and recovery. Report results within the tested conditions. Defer fine-tuning until the evidence justifies it. This direction establishes no performance result.
