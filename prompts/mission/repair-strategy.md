# Repair strategy

- Generate the smallest repair task that can resolve the failed or unknown required assertions.
- Keep successful scope intact; do not rewrite unrelated code during repair.
- Include validator verdicts and exact missing evidence in the repair prompt.
- Re-run the same required validation after repair.
- Escalate after configured repair caps or repeated failures with the same root cause.
