import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
HOOK_PATH = ROOT / "integrations" / "claude-code" / "cohort_hook.py"
SPEC = importlib.util.spec_from_file_location("cohort_claude_hook", HOOK_PATH)
HOOK = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = HOOK
SPEC.loader.exec_module(HOOK)


class ClaudeCodeHookTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "COHORT_API_URL": "https://cohort.example",
            "COHORT_AGENT_TOKEN": "test-token",
            "COHORT_ORGANIZATION_ID": "workspace-123",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_post_tool_use_persists_allowlisted_metadata_only(self):
        client = Mock()
        event = {
            "hook_event_name": "PostToolUse",
            "session_id": "session-1",
            "tool_name": "Write",
            "duration_ms": 14,
            "tool_input": {"content": "TOP_SECRET"},
            "tool_response": {"content": "TOP_SECRET"},
            "transcript_path": "/private/transcript.jsonl",
            "cwd": "/private/project",
        }
        self.assertEqual(HOOK.handle_hook(event, client), "")
        args, kwargs = client.append_context.call_args
        serialized = str((args, kwargs))
        self.assertNotIn("TOP_SECRET", serialized)
        self.assertNotIn("transcript.jsonl", serialized)
        self.assertNotIn("/private/project", serialized)
        self.assertEqual(args[0], "claude_code_event")
        self.assertEqual(args[1]["metadata"]["tool_name"], "Write")
        self.assertEqual(kwargs["session_id"], "session-1")
        self.assertLessEqual(len(kwargs["context_id"]), 128)

    def test_session_start_loads_resume_bundle(self):
        client = Mock()
        client.resume_context.return_value = {"items": [{"summary": "continue tests"}]}
        output = HOOK.handle_hook({
            "hook_event_name": "SessionStart",
            "session_id": "session-2",
            "source": "resume",
        }, client)
        client.resume_context.assert_called_once_with(
            limit=12, task_id=None, session_id="session-2"
        )
        self.assertIn("continue tests", output)

    def test_last_assistant_message_is_opt_in(self):
        client = Mock()
        event = {
            "hook_event_name": "Stop",
            "session_id": "session-3",
            "last_assistant_message": "private response",
        }
        HOOK.handle_hook(event, client)
        self.assertNotIn(
            "last_assistant_message",
            client.append_context.call_args.args[1]["metadata"],
        )
        with patch.dict(os.environ, {"COHORT_CLAUDE_CAPTURE_LAST_MESSAGE": "true"}):
            HOOK.handle_hook(event, client)
        self.assertEqual(
            client.append_context.call_args.args[1]["metadata"]["last_assistant_message"],
            "private response",
        )

    def test_missing_session_id_is_rejected(self):
        with self.assertRaises(ValueError):
            HOOK.handle_hook({"hook_event_name": "Stop"}, Mock())


if __name__ == "__main__":
    unittest.main()
