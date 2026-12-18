# Software factory

Run the workflow in [notes.md](notes.md) for a GitHub issue. The Clarifier handles the conversation in the current terminal. The Implementer and Reviewer run in their own Herdr panes and Git worktrees.

## Run a task

Install Python 3.10 or newer, Git, GitHub CLI, Codex and Herdr. Authenticate GitHub CLI and configure Git to clone and push to the issue's repository. The Implementer needs permission to push a branch and open a pull request.

In a Herdr-managed terminal, make the executable available on your path. Then run it from any directory.

```sh
export PATH="/absolute/path/to/factory-checkout:$PATH"
factory work-on 'https://github.com/OWNER/REPO/issues/123'
```

Answer the Clarifier's questions in the current terminal. Once you agree on the scope, the factory hands off the work, sends review blockers back for fixes and waits for you to decide which non-blockers to address. Merge the pull request on GitHub to complete the run. Exiting the Clarifier early ends the run and closes its worker panes.

The workspace defaults to `~/dev/agents/workspace`. Set `FACTORY_WORKSPACE` to use a different directory. The checkout cache lives in `repositories/`. Each directory in `runs/` contains the three worktrees and local handoffs for one run.

To give the Reviewer a separate GitHub identity, set `FACTORY_REVIEWER_GH_CONFIG_DIR` to a GitHub CLI configuration directory authenticated as a reviewer with access to the repository. When the Reviewer shares the PR author's account, the review is posted as a comment and approval can come from another GitHub account.
