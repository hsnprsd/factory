"""Git, GitHub CLI, and Herdr adapters for the factory workflow."""

import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit


ROLES = {
    "clarifier": ("gpt-6.2-sol", "xhigh"),
    "implementer": ("gpt-6.1-terra", "medium"),
    "reviewer": ("gpt-6.2-sol", "xhigh"),
}
ISSUE_PATH = re.compile(
    r"/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)/"
    r"([A-Za-z0-9_.-]{1,100})/issues/([1-9][0-9]{0,18})/?"
)


class FactoryError(RuntimeError):
    """A failure that the CLI can report without a traceback."""


class WorkerStartError(FactoryError):
    def __init__(self, pane: str, reason: FactoryError):
        super().__init__(f"Could not start Codex in Herdr pane {pane}. {reason}")
        self.pane = pane


def issue_url(value: str) -> tuple[str, str, int]:
    try:
        url = urlsplit(value)
    except ValueError as error:
        raise FactoryError("Expected a GitHub issue URL.") from error
    match = ISSUE_PATH.fullmatch(url.path)
    if url.scheme != "https" or url.netloc.lower() != "github.com" or match is None:
        raise FactoryError("Expected https://github.com/<owner>/<repo>/issues/<number>.")
    owner, repo, number = match.groups()
    if repo in (".", ".."):
        raise FactoryError("Expected a repository name in the GitHub issue URL.")
    return owner, repo, int(number)


def _run(*arguments: str, cwd: Path | None = None) -> str:
    try:
        result = subprocess.run(
            arguments, cwd=cwd, capture_output=True, text=True, check=False
        )
    except OSError as error:
        raise FactoryError(f"Could not run {arguments[0]}. {error}") from error
    if result.returncode:
        details = (result.stderr or result.stdout).strip()
        command = " ".join(arguments[:3])
        raise FactoryError(f"{command} exited with status {result.returncode}. {details}")
    return result.stdout


def _json(*arguments: str, cwd: Path | None = None) -> dict:
    try:
        value = json.loads(_run(*arguments, cwd=cwd))
    except ValueError as error:
        raise FactoryError(f"Invalid JSON from {arguments[0]}.") from error
    if not isinstance(value, dict):
        raise FactoryError(f"Expected a JSON object from {arguments[0]}.")
    return value


def gh_json(*args: str, cwd: Path | None = None) -> dict:
    return _json("gh", *args, cwd=cwd)


def get_pr(pr_url: str, cwd: Path) -> dict:
    return gh_json(
        "pr", "view", pr_url, "--json",
        "author,url,state,number,headRefOid,headRefName,baseRefName,"
        "isCrossRepository,reviewDecision,comments,reviews",
        cwd=cwd,
    )


def gh_items(endpoint: str, filter_expression: str, cwd: Path) -> list:
    output = _run(
        "gh", "api", "--hostname", "github.com", endpoint, "--paginate",
        "--jq", f".[] | {filter_expression} | @json", cwd=cwd,
    )
    try:
        return [json.loads(line) for line in output.splitlines() if line]
    except ValueError as error:
        raise FactoryError("Invalid paginated response from GitHub.") from error


def prepare(issue: str, root: Path) -> tuple[Path, dict]:
    owner, repo, number = issue_url(issue)
    repository = f"https://github.com/{owner}/{repo}"
    snapshot = gh_json(
        "issue", "view", f"{repository}/issues/{number}", "--json",
        "url,number,title,body,comments,state",
    )

    root = root.expanduser().resolve()
    repository_dir = root / "repositories" / owner.lower() / repo.lower()
    repository_dir.mkdir(parents=True, exist_ok=True)
    checkout = repository_dir / "checkout"
    runs = root / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    remote = f"git@github.com:{owner}/{repo}.git"
    lock_path = repository_dir / "setup.lock"
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not checkout.exists():
            with tempfile.TemporaryDirectory(prefix=".clone-", dir=repository_dir) as temp:
                staged = Path(temp) / "repo"
                _run("git", "clone", "--quiet", "--no-checkout", "--", remote, str(staged))
                staged.rename(checkout)
        configured_remote = _run("git", "config", "--get", "remote.origin.url", cwd=checkout)
        if configured_remote.strip().lower() != remote.lower():
            raise FactoryError(f"The cached repository has a different origin at {checkout}.")
        _run(
            "git", "fetch", "--quiet", "--prune", "origin",
            "+refs/heads/*:refs/remotes/origin/*", "+HEAD:refs/factory/base",
            cwd=checkout,
        )
        run = Path(tempfile.mkdtemp(prefix=f"{repo.lower()}-{number}-", dir=runs))
        _add_worktrees(checkout, run, number)
    return run, snapshot


def _add_worktrees(checkout: Path, run: Path, number: int) -> None:
    branch = f"factory/issue-{number}-{run.name.rsplit('-', 1)[-1]}"
    worktrees = run / "worktrees"
    attempted = []
    branch_created = False
    try:
        (run / "state").mkdir()
        worktrees.mkdir()
        _run("git", "branch", branch, "refs/factory/base", cwd=checkout)
        branch_created = True
        for role in ROLES:
            worktree = worktrees / role
            attempted.append(worktree)
            if role == "implementer":
                mode = [str(worktree), branch]
            else:
                mode = ["--detach", str(worktree), "refs/factory/base"]
            _run(
                "git", "worktree", "add", "--quiet", *mode, cwd=checkout,
            )
    except (OSError, FactoryError, KeyboardInterrupt):
        for worktree in reversed(attempted):
            try:
                _run("git", "worktree", "remove", "--force", str(worktree), cwd=checkout)
            except FactoryError:
                pass
        if branch_created:
            try:
                _run("git", "branch", "-D", branch, cwd=checkout)
            except FactoryError:
                pass
        shutil.rmtree(run, ignore_errors=True)
        raise


def require_herdr() -> None:
    if os.environ.get("HERDR_ENV") != "1" or not os.environ.get("HERDR_PANE_ID"):
        raise FactoryError("Run factory work-on from a Herdr-managed terminal pane.")


def codex_args(role: str, state: Path) -> list[str]:
    model, effort = ROLES[role]
    return [
        "--model", model, "-c", f'model_reasoning_effort="{effort}"',
        "--sandbox", "workspace-write", "--add-dir", str(state),
    ]


def _herdr(*args: str) -> dict:
    require_herdr()
    response = _json("herdr", *args)
    result = response.get("result")
    if not isinstance(result, dict):
        raise FactoryError(f"Invalid Herdr response to {' '.join(args[:2])}.")
    return result


def _split_direction(caller: str) -> str:
    try:
        panes = _herdr("pane", "layout", "--pane", caller)["layout"]["panes"]
        rect = next(pane["rect"] for pane in panes if pane["pane_id"] == caller)
        width, height = rect["width"], rect["height"]
    except (KeyError, StopIteration, TypeError) as error:
        raise FactoryError(f"Could not read the Herdr layout for pane {caller}.") from error
    return "right" if width >= max(100, height * 2) else "down"


def start_worker(role: str, run: Path) -> str:
    require_herdr()
    caller = os.environ["HERDR_PANE_ID"]
    options = []
    reviewer_config = os.environ.get("FACTORY_REVIEWER_GH_CONFIG_DIR")
    if role == "reviewer" and reviewer_config:
        options = [
            "--env", f"GH_CONFIG_DIR={Path(reviewer_config).expanduser().resolve()}",
            "--env", "GH_TOKEN=", "--env", "GITHUB_TOKEN=",
        ]
    response = _herdr(
        "pane", "split", "--pane", caller, "--direction", _split_direction(caller),
        "--cwd", str(run / "worktrees" / role), "--no-focus", *options,
    )
    try:
        pane = response["pane"]["pane_id"]
    except (KeyError, TypeError) as error:
        raise FactoryError("Herdr did not return an ID for the new worker pane.") from error
    name = f"factory-{role}-{run.name.rsplit('-', 1)[-1]}"
    try:
        _herdr(
            "agent", "start", name, "--kind", "codex", "--pane", pane,
            "--", *codex_args(role, run / "state"),
        )
    except FactoryError as error:
        raise WorkerStartError(pane, error) from error
    return pane


def prompt_worker(pane: str, prompt: str) -> None:
    _herdr("agent", "prompt", pane, prompt)


def worker_state(pane: str) -> str:
    response = _herdr("agent", "get", pane)
    try:
        return response["agent"]["agent_status"]
    except (KeyError, TypeError) as error:
        raise FactoryError(f"Could not read the Codex status in Herdr pane {pane}.") from error


def close_worker(pane: str) -> None:
    _herdr("pane", "close", pane)
