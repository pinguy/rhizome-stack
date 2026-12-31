"""Offline integration checks using trusted fixtures and temporary state."""

import contextlib
import copy
import io
import os
from pathlib import Path
import tempfile
import unittest

from UnifiedCognitionSystem import (
    ABM_Orchestrator,
    AgentResponse,
    Blackboard,
    EnhancedMemorySystem,
    LiveRealityChecker,
    OP_MAP,
    PauseLangBridge,
    PauseLangBridgeConfig,
    TortureTests,
    UnifiedCognitionSystem,
    VerifiableRewardEngine,
    trusted_verifier_config,
)


class UCSIntegrationTests(unittest.TestCase):
    def test_model_callback_and_persisted_synthesis(self):
        prompts = []

        def fixture(prompt):
            prompts.append(prompt)
            return "42"

        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "memory.db")
            ucs = UnifiedCognitionSystem(
                memory_db_path=database, pdf_dir=directory,
                agent_callable=fixture, random_seed=7,
            )
            problem = "What is six times seven?"
            try:
                report = ucs.solve_with_abm(
                    problem, context={"rlvr": {"expected_numeric": 42}},
                    return_report=True,
                )
                self.assertEqual(report.answer, "42")
                self.assertTrue(report.hard_verifiers_passed)
                self.assertTrue(report.outcome_verifiers_passed)
                self.assertGreater(report.outcome_verifiers_run, 0)
                self.assertLessEqual(report.rounds, ucs.abm_orchestrator.max_rounds)
                self.assertEqual(len(prompts), 2 * report.rounds)
                self.assertEqual(report.expert_calls, len(prompts))
                self.assertTrue(all(problem in prompt for prompt in prompts))
            finally:
                ucs.shutdown()

            reopened = EnhancedMemorySystem(database)
            try:
                row = reopened.conn.execute(
                    "SELECT content FROM memories WHERE topic = ?", (problem,)
                ).fetchone()
                self.assertEqual(row, ("42",))
            finally:
                reopened.conn.close()

    def test_no_adapter_does_not_claim_live_evidence(self):
        result = LiveRealityChecker().check_fact("fixture topic")
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["source"])

    def test_content_constraints_do_not_claim_outcome_evidence(self):
        response = AgentResponse("fixture", "test", "Acceptance tests and rollback")
        VerifiableRewardEngine().evaluate(response, "fixture", {
            "rlvr": {"required_substrings": ["Acceptance tests", "rollback"]},
        })
        self.assertTrue(response.constraint_verifiers_passed)
        self.assertEqual(response.outcome_verifiers_run, 0)
        self.assertFalse(response.outcome_verifiers_passed)
        self.assertIsNone(response.outcome_reward)

    def test_executable_verifier_accepts_correct_and_rejects_wrong_code(self):
        config = {"rlvr": trusted_verifier_config({"executable_tests": [{
            "name": "addition", "answer_file": "solution.py",
            "files": {"check.py": (
                "from solution import add\n"
                "assert add(20, 22) == 42\n"
                "assert add(-3, 2) == -1\n"
                "print('PASS')\n"
            )},
            "command": ["{python}", "check.py"],
            "stdout_regex": "PASS", "timeout": 5, "hard": True,
        }]})}
        for operator, expected in (("+", True), ("-", False)):
            with self.subTest(operator=operator):
                response = AgentResponse(
                    "fixture", "test", f"def add(a, b):\n    return a {operator} b\n",
                )
                _, hard_ok, results = VerifiableRewardEngine().evaluate(
                    response, "Implement addition", config,
                )
                self.assertEqual(hard_ok, expected)
                self.assertEqual(response.outcome_verifiers_passed, expected)
                outcome = next(r for r in results if r.verifier == "outcome.executable.addition")
                self.assertEqual(outcome.passed, expected)
                self.assertIn("returncode", outcome.details)

    def test_executable_verifier_requires_trust_and_isolates_host(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "must-not-be-created"
            outside = Path(directory) / "outside.txt"
            outside.write_text("private host canary", encoding="utf-8")
            command = [
                "{python}", "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('bad')",
            ]
            response = AgentResponse("fixture", "test", "pass")
            _, hard_ok, results = VerifiableRewardEngine().evaluate(
                response,
                "untrusted command",
                {"rlvr": {"executable_tests": [{"name": "blocked", "command": command}]}},
            )
            self.assertFalse(hard_ok)
            self.assertFalse(marker.exists())
            self.assertIn("not explicitly trusted", results[-1].details)

            os.environ["UCS_HOST_SECRET_CANARY"] = "must-not-leak"
            try:
                isolated = trusted_verifier_config({"executable_tests": [{
                    "name": "isolation",
                    "files": {"check.py": (
                        "import os, pathlib, socket\n"
                        "assert 'UCS_HOST_SECRET_CANARY' not in os.environ\n"
                        f"assert not pathlib.Path({str(outside)!r}).exists()\n"
                        "sock = socket.socket()\n"
                        "assert sock.connect_ex(('1.1.1.1', 80)) != 0\n"
                        "print('PASS')\n"
                    )},
                    "command": ["{python}", "check.py"],
                    "stdout_regex": "PASS",
                    "hard": True,
                }]})
                response = AgentResponse("fixture", "test", "pass")
                _, hard_ok, results = VerifiableRewardEngine().evaluate(
                    response, "sandbox canary", {"rlvr": isolated},
                )
                self.assertTrue(hard_ok, results[-1].details)
                self.assertIn("bubblewrap", results[-1].details)
            finally:
                os.environ.pop("UCS_HOST_SECRET_CANARY", None)

    def test_numeric_verifier_rejects_numbers_hidden_in_prose(self):
        engine = VerifiableRewardEngine()
        response = AgentResponse(
            "fixture", "test", "The answer is 41; the requested target was 42."
        )
        engine.evaluate(response, "Return 42", {"rlvr": {"expected_numeric": 42}})
        self.assertFalse(response.hard_verifiers_passed)
        self.assertFalse(response.outcome_verifiers_passed)
        for answer in ("42", '{"answer": 42}'):
            response = AgentResponse("fixture", "test", answer)
            engine.evaluate(response, "Return 42", {"rlvr": {"expected_numeric": 42}})
            self.assertTrue(response.outcome_verifiers_passed)

    def test_executable_solution_is_preserved_and_adaptive_routing_saves_calls(self):
        calls = []
        source = "def add(a, b):\n    return a + b"

        def fixture(prompt):
            calls.append(prompt)
            return source

        orchestrator = ABM_Orchestrator(model_callable=fixture, max_rounds=1)
        config = trusted_verifier_config({"executable_tests": [{
            "name": "addition",
            "answer_file": "solution.py",
            "files": {"check.py": "from solution import add\nassert add(20, 22) == 42\n"},
            "command": ["{python}", "check.py"],
            "hard": True,
        }]})
        report = orchestrator.solve_with_report(
            "Implement add", {"rlvr": config}
        )
        self.assertEqual(report.answer, source)
        self.assertTrue(report.outcome_verifiers_passed)
        self.assertEqual(report.expert_calls, 2)
        self.assertEqual(report.expert_escalations, 0)
        self.assertEqual(len(calls), 2)

    def test_multiframe_unicode_round_trip_out_of_order(self):
        board = Blackboard()
        bridge = PauseLangBridge(PauseLangBridgeConfig(jitter_seconds=0), board)
        message = "Memory receipt: café — verified. " * 30
        packets = bridge.compile_proposal(OP_MAP["MEMORY"], 7, message, 90, 4)
        self.assertGreater(len(packets), 1)
        received = []
        for packet in reversed(packets):
            proposal = bridge.receive_packet(packet)
            if proposal is not None:
                received.append(proposal)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].message, message)
        self.assertEqual(received[0].agent_id, 7)
        self.assertEqual(board.get_latest_proposal(), received[0])
        self.assertIsNone(bridge.last_error)

    def test_corrupt_frame_is_rejected_without_posting(self):
        board = Blackboard()
        bridge = PauseLangBridge(PauseLangBridgeConfig(jitter_seconds=0), board)
        packet = copy.deepcopy(bridge.compile_proposal(
            OP_MAP["LOGIC"], 1, "trusted fixture", 90, 4,
        )[0])
        # Two SYNC instructions precede CONST/STORE pairs for the header/payload.
        # Alter the first payload byte, leaving the original CRC intact.
        packet.data_stream[2 + 2 * bridge.HEADER_SLOTS] ^= 1
        self.assertIsNone(bridge.receive_packet(packet))
        self.assertIsNone(board.get_latest_proposal())
        self.assertIn("checksum mismatch", bridge.last_error)

    def test_embedded_pauselang_suite(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            passed, failed = TortureTests.run_all()
        self.assertGreater(passed, 0, output.getvalue())
        self.assertEqual(failed, 0, output.getvalue())


if __name__ == "__main__":
    unittest.main()
