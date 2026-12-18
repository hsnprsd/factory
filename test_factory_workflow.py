import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import factory_workflow as factory


ISSUE = "https://github.com/example/project/issues/1"
PR = "https://github.com/example/project/pull/2"
HEAD = "1" * 40


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        run = Path(temporary.name)
        (run / "state").mkdir()
        self.workflow = factory.Workflow(run, Path(__file__).with_name("factory"))
        self.workflow.initialize(ISSUE, {"comments": [{"body": "Issue discussion"}]})
        self.pr = {
            "number": 2,
            "state": "OPEN",
            "author": {"login": "author"},
            "headRefOid": HEAD,
        }
        self.mock(self.workflow, "require_role")
        self.mock(self.workflow, "pr", side_effect=lambda _: self.pr)
        self.mock(
            self.workflow, "prepare_review",
            side_effect=lambda pr: {"head": pr["headRefOid"], "base": "0" * 40},
        )
        self.mock(factory, "start_worker", side_effect=lambda role, _: f"pane-{role}")
        self.mock(factory, "worker_state", return_value="idle")
        self.prompt = self.mock(factory, "prompt_worker")
        self.items = self.mock(factory, "gh_items", return_value=[])

    def mock(self, target, name, **kwargs):
        mock = patch.object(target, name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def status(self):
        self.workflow.tick()
        return self.workflow.status(0)

    def agree(self):
        self.workflow.agree({"what": "Fix", "why": "Bug", "how": "Small patch", "quality": "Test"})

    def to_review(self, turn):
        result = self.workflow.submit(
            turn, {"outcome": "pull_request", "pull_request": PR, "tests": "Tests passed"}
        )
        self.assertEqual(result["role"], "reviewer")
        self.assertEqual(self.status()["phase"], "working")

    def review(self, turn, head=HEAD, blockers=()):
        return self.workflow.submit(turn, {
            "outcome": "review", "head": head,
            "blockers": list(blockers), "non_blockers": [],
        })

    def test_blockers_return_to_implementer_and_only_merge_completes_run(self):
        publish = self.mock(
            self.workflow, "publish_review",
            side_effect=lambda state, pr, head, findings: {"approved": not findings["blockers"]},
        )
        self.agree()
        self.status()
        self.to_review(1)
        self.assertEqual(self.review(2, blockers=["Regression"])["role"], "implementer")
        self.status()
        self.to_review(3)
        self.assertEqual(self.review(4)["phase"], "awaiting_merge")
        self.assertEqual(publish.call_count, 2)
        self.pr["state"] = "CLOSED"
        self.assertEqual(self.status()["phase"], "awaiting_merge")
        self.assertIsNone(self.workflow.completed_pull_request())
        self.pr["state"] = "MERGED"
        self.assertEqual(self.status()["phase"], "merged")
        self.assertEqual(self.workflow.completed_pull_request(), PR)

    def test_stale_review_never_publishes_an_approval(self):
        publish = self.mock(self.workflow, "publish_review")
        self.agree()
        self.status()
        self.to_review(1)
        self.pr["headRefOid"] = "2" * 40
        result = self.review(2)
        self.assertEqual((result["phase"], result["role"], result["turn"]), ("queued", "reviewer", 3))
        publish.assert_not_called()

    def test_blocked_delivery_requeues_without_restarting_worker(self):
        self.prompt.side_effect = [factory.FactoryError('{"code":"agent_blocked"}'), None]
        self.agree()
        self.assertEqual(self.status()["phase"], "queued")
        status = self.status()
        self.assertEqual((status["phase"], status["turn"]), ("working", 1))
        self.assertEqual(self.prompt.call_count, 2)
        factory.start_worker.assert_called_once()

    def test_resumes_on_new_reply_in_same_inline_thread(self):
        timestamp = "2026-01-01T00:00:00Z"
        self.mock(factory, "gh_json", return_value={
            "id": 20, "in_reply_to_id": 10, "created_at": timestamp,
            "pull_request_url": "https://api.github.com/repos/example/project/pulls/2",
        })
        self.agree()
        self.status()
        result = self.workflow.submit(1, {
            "outcome": "wait_for_reply",
            "question_url": f"{PR}#discussion_r20",
            "question": "Which behavior do you want?",
        })
        self.assertEqual(result["phase"], "awaiting_reply")
        self.items.return_value = [{
            "id": 21, "in_reply_to_id": 11, "created_at": timestamp,
            "html_url": f"{PR}#discussion_r21",
        }]
        self.assertEqual(self.status()["phase"], "awaiting_reply")
        self.items.return_value.append({
            "id": 22, "in_reply_to_id": 10, "created_at": timestamp,
            "html_url": f"{PR}#discussion_r22",
        })
        result = self.status()
        self.assertEqual((result["phase"], result["role"], result["turn"]), ("queued", "implementer", 2))
        self.status()
        handoff = factory.read_json(self.workflow.directory / "turn-2.json")
        self.assertEqual(handoff["reply"]["replies"], [f"{PR}#discussion_r22"])


if __name__ == "__main__":
    unittest.main()
