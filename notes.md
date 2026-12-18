# Software factory MVP

## Start a task

Start a task manually from any directory with a GitHub issue URL.

```sh
factory work-on 'https://github.com/<owner>/<repo>/issues/<issue-id>'
```

Use the issue URL to find the repository. Check it out under `~/dev/agents/workspace/` and give each agent a separate Git worktree for the task.

Run all three agents with Codex. Open an interactive Codex session in the terminal for the Clarifier. Keep the same command running through the merge step. An interruption ends the run.

## 1. Clarifier

**Model** `gpt-6.2-sol` (`xhigh`)

Read the GitHub issue and its comments before asking your first question. Act as the user's coworker. Think through the idea or problem together. Ask one question at a time and wait for the answer before asking the next. If you think the request would leave the problem unsolved, explain why and let the user decide whether to proceed.

Agree on these points with the user before handing the task to the Implementer.

- **What** — What should we deliver?
- **Why** — What problem does it solve?
- **How** — What limits must we follow?
- **Quality** — What makes the result excellent? How will we check it?

## 2. Implementer

**Model** `gpt-6.1-terra` (`medium`)

Solve the problem the user described. Before review, run tests to verify that the original problem is fixed and that existing behavior still works. Tell the Reviewer which tests you ran and whether they passed.

Skip tests you can't run locally. Check the affected code paths against the agreed behavior and tell the Reviewer which tests you skipped and why.

Report tests that were already failing before your work and leave those failures alone. If the task has no pull request, open one. Send the pull request to the Reviewer.

If the Reviewer or the user rejects the pull request, read their comments and fix the problems they ask you to resolve. If a comment is unclear or you disagree with it, ask a question in the same thread and wait for the user's reply before acting on that comment. Go back to step 1 if the task itself needs clarification. After fixing the problems, run the tests again and send the pull request back to the Reviewer.

## 3. Reviewer

**Model** `gpt-6.2-sol` (`xhigh`)

Review the pull request as if you maintain the repository. Check that the code works and that the next maintainer can read, debug, and extend it. Prefer a simple solution the user can understand later.

Label each issue **Blocker** or **Non-blocker**. A blocker must be fixed before merge. Incomplete fixes, edge cases that break the code, and regressions are blockers.

Submit your feedback, then send the pull request back to the Implementer if it has blockers. Approve it if there are no blockers.

When the pull request comes back, pick up where you left off. Check the fixes against your earlier feedback.

## 4. Merge

The user decides which non-blockers, if any, to resolve before merging. Return to step 2 if the user asks for a fix.

Wait for the user to merge the pull request, even when the Reviewer reported no issues. The run is complete when GitHub reports the pull request as merged.

## Rules for every step

- Move to the next step when your work is done. Wait for the user only when you need an answer or a decision.
- Assign each agent a role. For example, tell the Reviewer, “Act as the repository maintainer. Check whether you could maintain this code after merging it.”
- Tell the next agent what problem the user raised, what the user agreed to, and what to do next.
