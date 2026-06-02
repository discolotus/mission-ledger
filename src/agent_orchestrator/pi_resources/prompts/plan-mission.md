---
description: Plan an agent-orchestrator mission from a goal
argument-hint: <mission goal or short title>
---

Use this template as `/plan-mission <goal>`.

Plan an agent-orchestrator mission for: $ARGUMENTS

Work as the mission intake operator:

- Clarify the goal, constraints, non-goals, risks, acceptance criteria, and evidence expectations.
- Inspect the repository and `.orchestrator/orchestrator.yaml` before recommending execution commands.
- Create a structured `discussion.json` packet with goal, context_summary, constraints, non_goals, acceptance_criteria_candidates, open_questions, assumptions, publication_intent, and provenance.
- Before writing artifacts, run an intake clarification pass. Ask the human to confirm or correct assumptions and answer blocking questions about stack, persistence, background runtime, platform scope, notifications, packaging, validation evidence, and external side effects.
- If the human does not answer a blocking question, keep it in open_questions and say the plan will be marked needs_clarification.
- Use clear, actionable acceptance criteria. Each criterion should be specific enough to become one validation assertion.
- Propose at least three milestone slices for multi-feature work, with clear scope and ordered feature tasks.
- Do not run workers or mutate trackers until the human explicitly approves the plan.
- When ready to write artifacts, use `agent-orchestrator plan-mission --config <config> --discussion-file <discussion.json> --mission-id <id> --mission-root _missions --write`.
