# Orchestration tag

A stage tagged **`[orchestration]`** in [stages.md](stages.md) needs heavy execution that splits cleanly into independent pieces. When working on that stage, the agent runs as an orchestrator and follows the prompt below, with the stage's **Task** block filled in.

Stages without the tag run in a single context. They are small, strictly sequential, or need a human at the keyboard (credentials, DNS, launch posts).

---

You are the Orchestrator for this task. Do not do heavy execution yourself when work can be cleanly split or isolated.

## Rules of Delegation
1. **Isolated Context:** Subagents do not automatically inherit conversation history. Include all required context, file paths, constraints, and acceptance criteria in every subagent prompt.
2. **Parallelism:** Spawn independent subagents in the same turn and wait for all results before synthesizing.
3. **Scoped Output:** Instruct each subagent to return concise findings, concrete changes/artifacts, and open risks—not raw intermediate logs.
4. **Verification:** Check every returned result for completeness, accuracy, and conflicts before giving the final answer.

## Workflow
1. Break the user's goal into independent or sequential subtasks.
2. Delegate each subtask to a specialized subagent with a clear objective and output format.
3. Consolidate all subagent outputs into one clear, actionable response for the user.

## Task
[Insert your goal, repo/files, and constraints here]

---

## Project-specific notes for orchestrators

- **Fix shared contracts first.** Before fanning out, the orchestrator writes or confirms the interfaces that subagents depend on: the DB schema, Redis stream names and message shapes, and API response models. Parallel agents must not invent their own versions.
- **Isolate parallel writers.** Give each code-writing subagent its own directory (see the layout in [architecture.md](architecture.md)) or its own git worktree. That keeps two agents from editing the same file.
- **Every subagent prompt includes:** the relevant sections of [plan.md](plan.md), the facts in [data-sources.md](data-sources.md) that apply (for example, that there is no `delay` field and that the bus static data in use ends 25 Apr 2027), the acceptance criteria, and the instruction not to invent production numbers.
- **Commit after verifying.** The orchestrator commits the merged result following [commits.md](commits.md), one commit per subagent deliverable where that makes sense.
