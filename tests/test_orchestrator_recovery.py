from types import SimpleNamespace

from src.orchestrator import Orchestrator
from src.state import PlanStep, ToolTier, Verdict, SensorReport


class FakePlanner:
    def plan(self, task, lessons=None):
        return [PlanStep(id="1", description="Create output", verify_criteria="output exists", tool_tier=ToolTier.shell)]


class FakeExecutor:
    def __init__(self, fail=False):
        self.fail = fail
    def execute(self, step, state, sandbox, browser):
        result = {"ok": not self.fail, "error_code": "EXIT_NONZERO" if self.fail else None, "summary": "failed" if self.fail else "created", "output": "error" if self.fail else "ok"}
        return {"calls": [{"tool_call_id": "1", "name": "run_shell", "result": result}], "message": ""}


class FakeVerifier:
    def __init__(self, pass_):
        self.pass_ = pass_
    def verify(self, criteria, sandbox, browser, sensor_report=None, original_task=None):
        return Verdict(verdict="PASS" if self.pass_ else "FAIL", evidence="evidence")


class FakeReplanner:
    def replan(self, task, failed_step, evidence, sensor_report, remaining_steps):
        revised = [PlanStep(id="2", description="Retry safely", verify_criteria="retry succeeds", tool_tier=ToolTier.shell)]
        return "retry with shell", revised


class FakeSandbox:
    def take_screenshot(self):
        return None
    def run_shell(self, command, timeout=30):
        return {"ok": True, "error_code": None, "summary": "ok", "output": "ok"}


class FakeBrowser:
    def read(self):
        return {"ok": True, "error_code": None, "summary": "page", "output": ""}


def test_happy_path():
    state = Orchestrator(
        sandbox=FakeSandbox(), browser=FakeBrowser(), planner=FakePlanner(),
        executor=FakeExecutor(False), verifier=FakeVerifier(True), replanner=FakeReplanner(),
    ).run("test task")
    assert state.status.value == "SUCCESS"


def test_replan_on_failure():
    verifications = iter([Verdict(verdict="FAIL", evidence="wrong file"), Verdict(verdict="PASS", evidence="fixed")])
    class SequenceVerifier:
        def verify(self, *args, **kwargs):
            try:
                return next(verifications)
            except StopIteration:
                return Verdict(verdict="PASS", evidence="final fixed")
    executor = FakeExecutor(True)
    original_execute = executor.execute
    call_count = {"value": 0}

    def execute_then_succeed(step, state, sandbox, browser):
        call_count["value"] += 1
        if call_count["value"] == 1:
            return original_execute(step, state, sandbox, browser)
        return {
            "calls": [{"tool_call_id": "2", "name": "run_shell", "result": {
                "ok": True, "error_code": None, "summary": "fixed", "output": "ok",
            }}],
            "message": "",
        }

    executor.execute = execute_then_succeed
    state = Orchestrator(
        sandbox=FakeSandbox(), browser=FakeBrowser(), planner=FakePlanner(),
        executor=executor, verifier=SequenceVerifier(), replanner=FakeReplanner(),
    ).run("test task")
    assert state.replan_count == 1
    assert state.status.value == "SUCCESS"
