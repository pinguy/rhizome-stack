"""Exercise the installed framework through its actual CLI, API, board and journal."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import unittest
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# Rhizome Stack resolves the blackboard from the adjacent skills package.
ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from UnifiedCognitionSystem import UnifiedCognitionSystem
from ucs_security import trusted_verifier_config


@contextmanager
def recording_endpoint():
    """A real loopback endpoint; inspect every body and vary the response."""
    requests = []
    reply = {"choices": [{"message": {"content": "42"}}]}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, payload))
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests, reply
        finally:
            server.shutdown()
            thread.join()


class FrameworkIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "memory.sqlite"
        self.board = self.root / "board.json"

    def command(self, script, *args, status=0):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", NO_PROXY="127.0.0.1",
                   no_proxy="127.0.0.1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        env.pop("UCS_API_KEY", None)
        proc = subprocess.run([sys.executable, str(script), *map(str, args)],
                              capture_output=True, text=True, cwd=self.root, env=env, timeout=90)
        self.assertEqual(proc.returncode, status, proc.stderr + proc.stdout[:500])
        return proc.stdout

    def board_command(self, operation, *args):
        return self.command(ENGINE.parent / "skills/blackboard/scripts/blackboard.py",
                            operation, self.board, *args)

    def init_board(self):
        self.board_command("init", "--goal", "BOARD-GOAL-731: Check a calculation",
                           "--model", "test/host")
        return self.read_board()

    def read_board(self):
        return json.loads(self.board.read_text())

    def cli(self, *args, status=0):
        return json.loads(self.command(ENGINE / "scripts/run_ucs.py", "--memory", self.db, *args,
                                       status=status))

    @contextmanager
    def engine(self, **kwargs):
        system = UnifiedCognitionSystem(memory_db_path=str(self.db), **kwargs)
        system.abm_orchestrator.max_rounds = 1
        try:
            yield system
        finally:
            system.shutdown()

    def assert_sources(self, report, expert_source):
        experts = [r for r in report["contributions"] if r["agent_name"] != "Synthesis Node"]
        syntheses = [r for r in report["contributions"] if r["agent_name"] == "Synthesis Node"]
        self.assertEqual({r["generation_source"] for r in experts}, {expert_source})
        self.assertEqual({r["generation_source"] for r in syntheses}, {"local"})

    def test_cli_model_prompt_report_board_and_fresh_process_handover(self):
        board = self.init_board()
        self.board_command("add", "user_decisions", "--kind", "user", "--model", "user/host",
                           "--source", "fixture", "--content", "DO_NOT_TOUCH: /fixture/golden")
        before = self.read_board()
        skill = ENGINE.parent / "skills/blackboard/SKILL.md"
        context_file = self.root / "context.json"
        context_file.write_text(json.dumps({"rlvr": {"expected_numeric": 42}}))
        with recording_endpoint() as (url, requests, reply):
            endpoint = ["--base-url", url, "--model", "recording-fixture"]
            report = self.cli("--task", "What is six times seven?", "--context", context_file,
                              "--board", self.board, "--skill", "blackboard", *endpoint)
            self.assertTrue(requests)
            for path, body in requests:
                self.assertEqual(path, "/v1/chat/completions")
                self.assertEqual(body["model"], "recording-fixture")
                prompt = body["messages"][0]["content"]
                self.assertNotIn("expected_numeric", prompt)
                self.assertIn(board["goal"], prompt)
                self.assertIn("DO_NOT_TOUCH: /fixture/golden", prompt)
                # A body-only sentence, not merely the skill's name or metadata.
                self.assertIn("Never rewrite another contributor's entry.", prompt)
            self.assertTrue(report["outcome_verifiers_passed"])
            self.assertTrue(report["hard_verifiers_passed"])
            self.assert_sources(report, "model")
            sources = report["context_sources"]
            self.assertEqual(sources["blackboard"],
                             {"task_id": board["task_id"], "revision": before["revision"]})
            self.assertEqual([s["name"] for s in sources["skills"]], ["blackboard"])
            self.assertEqual(sources["skills"][0]["sha256"], hashlib.sha256(skill.read_bytes()).hexdigest())
            with closing(sqlite3.connect(self.db)) as conn:
                status, stored = conn.execute("SELECT status, report FROM ucs_runs WHERE run_id=?",
                                              (report["run_id"],)).fetchone()
            self.assertEqual(status, "finished")
            self.assertEqual(json.loads(stored), report)

            after = self.read_board()
            self.board_command("validate")
            self.assertEqual(after["revision"], before["revision"] + 1)
            self.assertEqual(after["user_decisions"], before["user_decisions"])
            self.assertEqual(after["test_results"], [])
            self.assertEqual(after["status"], "active")
            digest = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False,
                                               allow_nan=False).encode()).hexdigest()
            for collection in ("inferences", "evidence"):
                [entry] = after[collection]
                self.assertEqual(entry["metadata"]["ucs_run_id"], report["run_id"])
                self.assertEqual(entry["metadata"]["report_sha256"], digest)
                self.assertEqual(entry["written_by"]["model"], "ucs/recording-fixture")
            self.assertEqual(after["evidence"][0]["metadata"]["verifications"],
                             report["final_verifications"])

            count = len(requests)
            handover = self.cli("--handover", "--board", self.board, *endpoint)
            self.assertEqual(len(requests), count)
            [run] = handover["runs"]
            self.assertEqual((run["run_id"], run["status"]), (report["run_id"], "finished"))
            self.assertEqual(run["result"]["answer_excerpt"], report["answer"][:2000])
            self.assertEqual(handover["current_board"]["revision"], after["revision"])
            self.assertEqual(self.read_board(), after)

            # With no hard verifier to mask the exit cause, a broken real-model
            # response must itself turn the CLI status nonzero.
            reply["choices"][0]["message"]["content"] = None
            fallback = self.cli("--task", "Return a short note", *endpoint, status=2)
            self.assertGreater(len(requests), count)
            self.assert_sources(fallback, "fallback")
            self.assertTrue(fallback["integration_warnings"])

    def test_constraints_reject_prohibited_board_before_any_work(self):
        self.init_board()
        self.board_command("add", "user_decisions", "--kind", "user", "--model", "user/host",
                           "--source", "fixture", "--content", f"DO_NOT_TOUCH: {self.board}")
        before = self.board.read_bytes()
        calls = []
        with self.engine(blackboard_path=self.board, agent_callable=calls.append) as system:
            with self.assertRaisesRegex(ValueError, "DO_NOT_TOUCH"):
                system.solve_with_abm("Check the calculation")
            self.assertEqual(calls, [])
            self.assertEqual(system.get_handover()["runs"], [])
            self.assertEqual(self.board.read_bytes(), before)

    def test_board_cannot_create_protected_memory(self):
        self.init_board()
        self.board_command("add", "user_decisions", "--kind", "user", "--model", "user/host",
                           "--source", "fixture", "--content", f"DO_NOT_TOUCH: {self.db}")
        before = self.board.read_bytes()
        result = self.cli("--task", "Check the calculation", "--board", self.board, status=2)
        self.assertIn("DO_NOT_TOUCH", result["error"])
        self.assertFalse(self.db.exists())
        self.assertEqual(self.board.read_bytes(), before)

    def test_revision_conflict_recover_saved_report_without_rerunning(self):
        before = self.init_board()
        calls = []

        call_lock = threading.Lock()

        def change_board(prompt):
            with call_lock:  # Experts run concurrently; make exactly one real board update.
                if not calls:
                    self.board_command("add", "open_questions", "--kind", "tool", "--model",
                                       "test/host", "--source", "fixture", "--content", "Concurrent update")
                calls.append(prompt)
            return "42"

        with self.engine(blackboard_path=self.board, agent_callable=change_board) as system:
            with self.assertRaisesRegex(RuntimeError, "revision conflict"):
                system.solve_with_abm("Check the calculation", return_report=True)
            [run] = system.run_journal.recent()
            self.assertEqual(run["status"], "finished")
            self.assertTrue(calls)
        changed = self.read_board()
        self.assertEqual(changed["revision"], before["revision"] + 1)
        self.assertEqual(changed["inferences"], [])
        self.assertEqual(changed["open_questions"][0]["content"], "Concurrent update")

        recovery_calls = []
        with self.engine(blackboard_path=self.board, agent_callable=recovery_calls.append) as fresh:
            result = fresh.publish_run(run["run_id"], changed["revision"])
            self.assertTrue(result["ok"])
            after = self.read_board()
            self.assertEqual(after["evidence"][0]["metadata"]["ucs_run_id"], run["run_id"])
            self.assertEqual(after["revision"], changed["revision"] + 1)
            self.assertTrue(fresh.publish_run(run["run_id"], after["revision"])["duplicate"])
            self.assertEqual(self.read_board(), after)
            self.assertEqual(recovery_calls, [])
            self.assertEqual(len(fresh.get_handover()["runs"]), 1)

    def test_unknown_and_oversized_selected_skills_do_not_run(self):
        skills = self.root / "skills"
        folder = skills / "oversized"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: oversized\ndescription: Marker fixture\n---\n" +
                                         "x" * 30000)
        calls = []
        with self.engine(skills_dir=skills, agent_callable=calls.append) as system:
            for name, message in [("unknown", "unknown"), ("oversized", "budget")]:
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                    system.solve_with_abm("Check the calculation", skill_names=[name])
            self.assertEqual(calls, [])
            self.assertEqual(system.get_handover()["runs"], [])

    def test_running_finished_failed_and_double_finalisation(self):
        observed = []

        def observe_running(prompt):
            with closing(sqlite3.connect(self.db)) as conn:
                observed.extend(conn.execute("SELECT status, finished_at, report FROM ucs_runs"))
            return "42"

        with self.engine(agent_callable=observe_running) as system:
            report = system.solve_with_abm("Journal success fixture", return_report=True)
            self.assertEqual(set(observed), {("running", None, None)})
            saved = system.run_journal.get(report.run_id)
            self.assertEqual(saved["status"], "finished")
            self.assertEqual(saved["report"], report.as_dict())
            with patch.object(system.abm_orchestrator, "solve_with_report",
                              side_effect=RuntimeError("injected solve failure")):
                with self.assertRaisesRegex(RuntimeError, "injected solve failure"):
                    system.solve_with_abm("Journal failure fixture")
            [failed, success] = system.run_journal.recent()
            self.assertEqual(failed["status"], "failed")
            self.assertIn("injected solve failure", failed["error"])
            self.assertIsNone(failed["report"])
            self.assertEqual(success, saved)
            for original in (failed, success):
                with self.assertRaises(ValueError):
                    system.run_journal.finish(original["run_id"], error="invalid rewrite")
                self.assertEqual(system.run_journal.get(original["run_id"]), original)

    def test_task_data_cannot_enable_execution_but_trusted_host_can(self):
        marker = self.root / "verifier-ran"
        context = {"rlvr": {"allow_executable_tests": True, "executable_tests": [{
            "name": "harmless_marker",
            "command": ["{python}", "-c",
                        "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('ran'); print('fixture ran')", "verifier-ran"],
            "stdout_regex": "fixture ran", "required_files": ["verifier-ran"],
        }]}}
        with self.engine() as system:
            report = system.solve_with_abm("Verify the local marker", context, return_report=True)
            self.assertEqual({r.generation_source for r in report.contributions}, {"local"})
            self.assertFalse(report.hard_verifiers_passed)
            self.assertFalse(marker.exists())
            [check] = [r for r in report.final_verifications if "executable" in r["verifier"]]
            self.assertFalse(check["passed"])
            self.assertIn("not explicitly trusted", check["details"])
        context["rlvr"] = trusted_verifier_config(context["rlvr"])
        with self.engine() as system:
            report = system.solve_with_abm("Verify the local marker", context, return_report=True)
            self.assertTrue(report.hard_verifiers_passed)
            self.assertTrue(report.outcome_verifiers_passed)
            self.assertFalse(marker.exists())
            [check] = [r for r in report.final_verifications if "executable" in r["verifier"]]
            self.assertIn("fixture ran", check["details"])


if __name__ == "__main__":
    unittest.main()
