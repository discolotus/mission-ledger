# Decomposition policy

- Split missions into milestones with observable outcomes, not implementation layers.
- Feature tasks must be atomic: one feature task delivers exactly one observable behavior that a validator can confirm or reject on its own.
- A feature task carries at most three validation assertions; if a candidate task needs more, split it — never bundle a list of behaviors into one task.
- The test for atomicity: a single worker, in a single isolated run, can complete the task and demonstrate every linked assertion without touching unrelated behaviors. If the title needs an "and", split it.
- Split milestones into feature tasks small enough for one isolated worker run.
- Attach every required acceptance criterion to at least one feature task and validation assertion.
- Order tasks so earlier slices land the foundations later slices build on; a task may assume previously landed work but never future work.
- Preserve context, constraints, and non-goals as task guidance instead of turning them into fake work.
- Mark dependencies explicitly; defer broad follow-ups instead of expanding active tasks.
