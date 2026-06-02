# Agent Orchestrator Context

Agent Orchestrator coordinates coding agents across local mission artifacts, isolated runs, evidence capture, merge queues, and external tracker mirrors. This context defines the domain language used when relating local missions to Linear and GitHub.

## Language

**Mission**:
A durable, multi-run goal that owns the approved plan, milestones, feature tasks, validation contract, evidence, and tracker mirrors.
_Avoid_: Epic, parent issue, project ticket

**Linear Project**:
The Linear representation of a mirrored **Mission**.
_Avoid_: Mission issue, parent issue

**Milestone**:
A mission progress boundary that groups feature tasks and validation assertions.
_Avoid_: Phase, release, checkpoint

**Linear Project Milestone**:
The Linear representation of a mirrored **Milestone**.
_Avoid_: Milestone issue, sub-issue group

**Feature Task**:
A worker-sized implementation unit within one milestone.
_Avoid_: Subtask, child issue

**Feature Task Revision**:
A version of a feature task whose implementation scope is stable.
_Avoid_: Silent scope rewrite

**Linear Feature Task Issue**:
The Linear issue representation of a mirrored **Feature Task**.
_Avoid_: Mission issue, milestone issue

**Validation Assertion**:
A named correctness claim that workers and validators must produce evidence for.
_Avoid_: Acceptance text, checklist item

**Assertion Revision**:
A version of a validation assertion whose text and required evidence meaning are stable.
_Avoid_: In-place proof rewrite

**Linear Validation Assertion Issue**:
The Linear issue representation of a mirrored **Validation Assertion**.
_Avoid_: Checklist item, hidden assertion text

**Linear Issue Type**:
The classification that distinguishes Agent Orchestrator feature-task issues from validation-assertion issues in Linear.
_Avoid_: Freeform title prefix

**AO Type Label Group**:
The Linear label group that stores the mutually exclusive Agent Orchestrator issue type for mirrored Linear issues.
_Avoid_: Title prefix, body marker

**AO Type**:
The cross-tracker classification for mirrored mission, milestone, feature-task, validation-assertion, and discovered-issue records.
_Avoid_: Tracker-specific type vocabulary

**Validation Link**:
A Linear related-issue relationship between a feature-task issue and a validation-assertion issue.
_Avoid_: Blocking dependency, checklist reference

**Assertions Bucket**:
The dedicated Linear Project Milestone named `Assertions` for validation-assertion issues in a mirrored mission.
_Avoid_: Task milestone, hidden checklist

**GitHub Milestone Issue**:
The GitHub issue representation of a mirrored mission milestone.
_Avoid_: GitHub milestone, mission issue

**GitHub Mission Issue**:
The top-level GitHub issue representation of a mirrored mission.
_Avoid_: GitHub epic, tracking-only comment thread

**GitHub Feature Task Sub-Issue**:
The GitHub sub-issue representation of a mirrored feature task under a milestone issue.
_Avoid_: Checklist item, body-only task

**GitHub Validation Assertion Issue**:
The GitHub issue representation of a mirrored validation assertion.
_Avoid_: Checklist item, hidden assertion text

**Tracker Mirror**:
An external projection of canonical local mission state into a tracker such as Linear or GitHub.
_Avoid_: Source of truth, tracker-owned mission

**Mirror Health**:
The per-item and mission-level status of tracker publication and reconciliation.
_Avoid_: Mission validity, proof status

**Mission Control Tracker**:
The configured external tracker whose mirror is required for tracker-driven mission execution.
_Avoid_: Optional evidence mirror, canonical source

**PR Traceability Link**:
A link from a GitHub pull request to the AO mission items and validation assertions it satisfies.
_Avoid_: Mission-only PR reference, unlinked evidence

**AO Identity Block**:
A small machine-readable tracker body block that records stable Agent Orchestrator ids for reconciliation and recovery.
_Avoid_: Structural source of truth, human-only title convention

**Tracker Edit**:
A content-level change made in a tracker to an existing mirrored feature task or validation assertion.
_Avoid_: Structural change, mission rewrite

**Tracker Edit Request**:
A tracker comment that may request or discuss a content-level change to an existing feature task or validation assertion.
_Avoid_: Slash command, direct body edit requirement, structural change request

**Tracker Comment Cursor**:
The per-mirrored-item checkpoint used to collect only new human tracker comments during reconciliation.
_Avoid_: Re-reading all comments, treating AO comments as user requests

**Tracker Execution Signal**:
A tracker status change that may pause, start, or stop local execution without proving local completion.
_Avoid_: Proof gate, validation result

**Execution Signal Category**:
The tracker-neutral meaning Agent Orchestrator assigns to a tracker status or label.
_Avoid_: Raw Linear state, raw GitHub label

**Proof Gate**:
The local validation requirement that must pass before Agent Orchestrator marks mirrored work complete.
_Avoid_: Tracker done status, manual completion shortcut

**Orchestrator Closure Conversation**:
A structured conversation with Agent Orchestrator that produces an accepted plan to close, cancel, defer, or revise mission work.
_Avoid_: Tracker-only closure, ad hoc done status

**Orchestrator Planning Request**:
A tracker-originated request that may change mission structure and must become an approved local plan change before tracker structure changes.
_Avoid_: Direct tracker structure edit, implicit task creation

**Tracker Inbox**:
The local mission inbox that stores pending tracker comments and interpreted edit requests before they are accepted into mission state.
_Avoid_: Immediate mission mutation, ephemeral sync log

**Tracker-Originated Discovered Issue**:
A discovered issue created from accepted tracker feedback.
_Avoid_: Comment-only problem, automatic structural change

**Mirrored Discovered Issue**:
A tracker issue representing an accepted blocking discovered issue.
_Avoid_: Raw validator note, transient finding

**Repair Task**:
A local execution unit generated to resolve one or more accepted discovered issues.
_Avoid_: Default tracker issue, duplicate discovered issue

## Relationships

- A **Mission** is represented by zero or one **Linear Project** per Linear workspace/team target.
- A **Mission** contains one or more **Milestones**.
- A **Milestone** is represented by zero or one execution **Linear Project Milestone** inside the mirrored **Linear Project**.
- A **Milestone** contains one or more **Feature Tasks**.
- A **Feature Task** has one or more **Feature Task Revisions**.
- A **Feature Task** is represented by zero or one **Linear Feature Task Issue** inside the mirrored **Linear Project** and, when available, its **Linear Project Milestone**.
- A **Validation Assertion** is represented by zero or one **Linear Validation Assertion Issue** inside the mirrored **Linear Project** and the **Assertions Bucket**.
- A **Validation Assertion** has one or more **Assertion Revisions**.
- Every local **Validation Assertion** is mirrored as a tracker assertion issue when mission tracker publication runs.
- A **Linear Feature Task Issue** may link to many **Linear Validation Assertion Issues**.
- A **Linear Validation Assertion Issue** may link to many **Linear Feature Task Issues**.
- An **AO Type** is one of mission, milestone, feature task, validation assertion, or discovered issue.
- In Linear, an **AO Type** is represented by exactly one label from the **AO Type Label Group**.
- In GitHub, an **AO Type** is represented by a native issue type when available, otherwise by an `ao:type/...` label.
- A **Validation Link** means a feature task is expected to produce evidence for a validation assertion.
- A **Tracker Mirror** stores the external ids and URLs needed to reconcile external tracker records back to local mission artifacts.
- **Mirror Health** may be partially degraded without invalidating local mission state.
- An **AO Identity Block** records the local mission id, AO type, local item id, and mirror id in each mirrored tracker item.
- A **Tracker Edit** may update the content of an existing **Feature Task** or **Validation Assertion**, but it does not create, remove, reorder, or reparent mission structure.
- A **Tracker Edit Request** is the preferred pathway for changing mirrored feature-task or validation-assertion content from a tracker.
- A **Tracker Comment Cursor** limits reconciliation to human comments added after the last Agent Orchestrator publication or reconciliation.
- A **Tracker Execution Signal** may control whether local work starts, pauses, resumes, or stops.
- A **Tracker Execution Signal** maps through an **Execution Signal Category** such as ready, paused, blocked, cancel requested, in progress, review, or done.
- Feature-task execution signals control direct worker execution.
- Validation-assertion execution signals control proof/review constraints and may block dependent task completion.
- Milestone and mission execution signals control child work and mission-level closure conversations.
- A tracker-side done status cannot satisfy a **Proof Gate** without local evidence.
- A tracker-side done status without local evidence is reverted to the prior tracker status.
- Externally deleting or archiving an active mirrored tracker item is invalid drift and must be restored or recreated where possible.
- Closing, cancelling, deferring, or materially revising mission work requires an **Orchestrator Closure Conversation**.
- Tracker comments on mission or milestone items may become **Orchestrator Planning Requests**.
- Externally created tracker items inside a mirrored mission become **Orchestrator Planning Requests** until local mission structure accepts them and assigns AO identity.
- A **Tracker Inbox** stores tracker comments and inferred edit requests until an operator or policy accepts, rejects, clarifies, or applies them.
- Accepted **Tracker Edit Requests** may create **Tracker-Originated Discovered Issues**, **Tracker Edits**, or both.
- Editing a proven **Validation Assertion** creates a new **Assertion Revision** and requires revalidation unless explicitly waived.
- Editing a completed **Feature Task** creates a new **Feature Task Revision** and requires revalidation or repair when the scope change affects required evidence.
- A direct **Tracker Edit** is detectable drift until an explicit reconciliation step applies it to local mission artifacts.
- A **Mission** may be represented by a **GitHub Mission Issue** when GitHub mirroring is enabled.
- A **Milestone** may be represented by a **GitHub Milestone Issue** when GitHub sub-issues are available.
- A **GitHub Milestone Issue** is a sub-issue under its **GitHub Mission Issue**.
- A **Feature Task** may be represented by a **GitHub Feature Task Sub-Issue** under its **GitHub Milestone Issue**.
- A **Validation Assertion** may be represented by a separate **GitHub Validation Assertion Issue** linked or referenced from related **GitHub Feature Task Sub-Issues**.
- A mirrored **Validation Assertion** with no feature-task links remains visible and blocks mission pass unless waived or satisfied through another accepted evidence path.
- Accepted blocking discovered issues may become **Mirrored Discovered Issues**.
- New, triaged, waived, deferred, or resolved discovered issues are published in status/evidence unless they already have a tracker mirror.
- **Repair Tasks** remain local by default and publish progress or evidence to related tracker items.
- Tracker publication is idempotent and retries update existing items by AO identity instead of duplicating issues.
- Required mirror failures block tracker-driven execution until repaired; optional mirror failures are reported but do not block local execution.
- A **Mission Control Tracker** is required when configured; other tracker mirrors are optional unless policy says otherwise.
- Linear is the preferred **Mission Control Tracker** for rich mission planning and control.
- A **PR Traceability Link** connects code review to the mission, completed feature tasks, and satisfied validation assertions.

## Example Dialogue

> **Dev:** "Should we create one Linear issue for the whole mission and then add sub-issues?"
> **Domain expert:** "No. A **Mission** mirrors to a **Linear Project**. Its **Milestones** mirror to **Linear Project Milestones**, each **Feature Task** mirrors to a **Linear Feature Task Issue**, and each **Validation Assertion** mirrors to a **Linear Validation Assertion Issue**."
>
> **Dev:** "If someone edits a mirrored Linear issue, does that change the mission?"
> **Domain expert:** "Only as a **Tracker Edit** to that existing **Feature Task** or **Validation Assertion**. It cannot add, remove, reorder, or move tasks between milestones without explicit host reconciliation."
>
> **Dev:** "How do we know whether a Linear issue is a task or an assertion?"
> **Domain expert:** "It has exactly one label from the **AO Type Label Group**: feature task or validation assertion."
>
> **Dev:** "Do GitHub and Linear use different type names?"
> **Domain expert:** "No. They share the same **AO Type** vocabulary; each tracker adapter maps it to the best native metadata."
>
> **Dev:** "Are mirrored discovered issues part of the same type system?"
> **Domain expert:** "Yes. **Discovered Issue** is an **AO Type** alongside mission, milestone, feature task, and validation assertion."
>
> **Dev:** "If tracker relationships are native, do issue bodies need AO ids?"
> **Domain expert:** "Yes. Every mirrored item carries an **AO Identity Block** for reconciliation and recovery, but native tracker relationships remain the structural representation."
>
> **Dev:** "Should people edit mirrored issue bodies directly?"
> **Domain expert:** "Prefer a **Tracker Edit Request** comment. Direct body edits are allowed but treated as drift until explicitly reconciled."
>
> **Dev:** "Do edit request comments need a special command format?"
> **Domain expert:** "No. Ordinary GitHub or Linear comments are collected as **Tracker Edit Requests** and interpreted during reconciliation."
>
> **Dev:** "Should every old tracker comment be reconsidered on every sync?"
> **Domain expert:** "No. Use a **Tracker Comment Cursor** and ignore Agent Orchestrator-authored evidence or status comments."
>
> **Dev:** "Can tracker status prove that a task is done?"
> **Domain expert:** "No. Tracker status is a **Tracker Execution Signal** only; local proof gates decide pass/fail and then update tracker status."
>
> **Dev:** "Do we hard-code Linear workflow state names?"
> **Domain expert:** "No. Tracker adapters map raw tracker statuses or labels to **Execution Signal Categories**."
>
> **Dev:** "Does every AO type execute the same way?"
> **Domain expert:** "No. Feature tasks execute directly; assertions constrain proof; milestones and missions control child work."
>
> **Dev:** "Can someone mark a tracker task done to complete local work?"
> **Domain expert:** "No. A tracker-side done status cannot satisfy a **Proof Gate** without local evidence."
>
> **Dev:** "What happens if someone marks a tracker task done anyway?"
> **Domain expert:** "Agent Orchestrator moves it back to its prior status. Closure requires an **Orchestrator Closure Conversation** that formulates an accepted plan."
>
> **Dev:** "Can someone archive a mirrored tracker item to remove it?"
> **Domain expert:** "No. Active mirrored tracker items are restored or recreated when deleted or archived externally. Legitimate removal starts with local closure planning."
>
> **Dev:** "How does someone request a new task from a tracker?"
> **Domain expert:** "Leave a comment on the mission or milestone item. It becomes an **Orchestrator Planning Request**, not an immediate tracker-created task."
>
> **Dev:** "What if someone creates a new issue directly inside the Linear project?"
> **Domain expert:** "It is planning input until Agent Orchestrator accepts it, creates local mission structure, and writes AO identity back to the tracker item."
>
> **Dev:** "Where do tracker comments live before they change the mission?"
> **Domain expert:** "They go into the mission's **Tracker Inbox**. They are input records, not mission state, until accepted."
>
> **Dev:** "Is accepted tracker feedback an issue or an edit?"
> **Domain expert:** "It can be both: a **Tracker-Originated Discovered Issue** records the problem, and a **Tracker Edit** records the accepted content change."
>
> **Dev:** "Can old evidence prove an assertion after the assertion text changes?"
> **Domain expert:** "No. A changed assertion creates a new **Assertion Revision**. Prior evidence remains attached to the old revision unless revalidation is waived."
>
> **Dev:** "Does changing a completed task always invalidate it?"
> **Domain expert:** "Only semantic scope changes require revalidation or repair. Non-semantic wording edits can be accepted without invalidating evidence."
>
> **Dev:** "Should task/assertion links use Linear blocking relations?"
> **Domain expert:** "No. Use a **Validation Link** through Linear's related-issue relation. Blocking relations are reserved for actual work dependencies."
>
> **Dev:** "Where do assertion issues live if they apply to several tasks or milestones?"
> **Domain expert:** "They live in the mission project's **Assertions Bucket**, with **Validation Links** connecting them to the feature-task issues they constrain."
>
> **Dev:** "Does GitHub only receive comments and PR evidence?"
> **Domain expert:** "No. When GitHub sub-issues are available, **Milestones** can mirror to **GitHub Milestone Issues**, **Feature Tasks** to sub-issues, and **Validation Assertions** to linked assertion issues."
>
> **Dev:** "Should assertion issues be sub-issues under milestone issues too?"
> **Domain expert:** "No. Assertions are separate issues because one assertion can constrain many feature tasks across milestone boundaries."
>
> **Dev:** "Do we publish assertion issues even if no task currently links to them?"
> **Domain expert:** "Yes. Every validation assertion is mirrored immediately; unlinked required assertions remain visible and block mission pass."
>
> **Dev:** "Does every discovered issue get a tracker issue?"
> **Domain expert:** "No. Only accepted blocking discovered issues become **Mirrored Discovered Issues** by default."
>
> **Dev:** "Do repair attempts become their own tracker issues?"
> **Domain expert:** "No. **Repair Tasks** stay local by default; their progress is published to the related discovered issue, feature task, and assertion tracker items."
>
> **Dev:** "Does one failed tracker issue creation invalidate the local mission?"
> **Domain expert:** "No. It degrades **Mirror Health**. Required mirror failures block tracker-driven execution, while optional failures are reported."
>
> **Dev:** "If both Linear and GitHub are configured, which one controls execution?"
> **Domain expert:** "The configured **Mission Control Tracker**. Linear is preferred for rich planning/control; GitHub mirrors can remain optional unless policy requires them."
>
> **Dev:** "Should PRs link only to the mission?"
> **Domain expert:** "No. Use **PR Traceability Links** to the mission, affected feature tasks, and satisfied validation assertions."
>
> **Dev:** "What is the GitHub root for a mirrored mission?"
> **Domain expert:** "Use a **GitHub Mission Issue** with milestone issues as sub-issues. It owns the mission-level summary and evidence links."

## Flagged Ambiguities

- "Issue" can mean a local discovered issue, a GitHub issue, or a Linear issue. Resolved: say **Linear Issue**, **GitHub Issue**, or **Discovered Issue** when the distinction matters.
- "Project" can mean a repository/project checkout or a **Linear Project**. Resolved: say **Linear Project** for the tracker object.
- "Edit" can mean a content-level **Tracker Edit** or a structural mission change. Resolved: tracker-originated edits may change existing feature/assertion content, while structural changes require explicit host reconciliation.
- "Ticket type" should resolve to **Linear Issue Type** for Agent Orchestrator classification, not to title prefixes or markdown-only structure.
- "Related" can mean an arbitrary human association or a **Validation Link**. Resolved: Agent Orchestrator treats related links between its feature-task and validation-assertion issue types as validation links.
- "GitHub milestone" is ambiguous because GitHub has a native milestone feature and Agent Orchestrator has mission milestones. Resolved: use **GitHub Milestone Issue** for the issue that mirrors an AO milestone.
