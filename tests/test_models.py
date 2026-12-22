"""Which models the app offers: the ones the program of the provider lists, otherwise those from its manual. No program is started here."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import ai  # noqa: E402
import ai_accounts  # noqa: E402
import server  # noqa: E402

CLAUDE = [{"value": "default", "resolvedModel": "claude-opus-5-6", "displayName": "Default (recommended)"},
          {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus 5.6"},
          {"value": "opus[1m]", "resolvedModel": "claude-opus-5-6[1m]", "displayName": "Opus"},
          {"value": "haiku", "resolvedModel": "claude-haiku-4-5-20251001", "displayName": "Haiku 4.5"},
          {"value": "claude-opus-5-5", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5", "overflow": True},
          {"value": "sonnet", "displayName": "a version that does not say what is behind the short name"}]


class Models(unittest.TestCase):
    def ask(self, provider, output="", error=None):
        """The list for this provider, if its program prints this. Also keeps the call in self.call."""
        run = mock.Mock(side_effect=error, return_value=subprocess.CompletedProcess([], 0, output, ""))
        with mock.patch.object(ai_accounts, "_start", lambda a: [a]), mock.patch.object(subprocess, "run", run):
            found = ai.models(provider)
        self.call = run.call_args
        return found

    def claude(self, models):
        return "\n".join(json.dumps(x) for x in (
            {"type": "system", "subtype": "init"},
            {"type": "control_response", "response": {"subtype": "success", "response": {"models": models, "account": {"email": "player@example.com"}}}}))

    def test_claude_lists_every_model_once_with_its_full_name(self):
        found = self.ask("claude", self.claude(CLAUDE))
        self.assertEqual([(m["id"], m["name"], m["older"], m["tested"]) for m in found], [
            ("claude-opus-5-6", "Opus 5.6 (thorough)", False, True),
            ("claude-haiku-4-5-20251001", "Haiku 4.5 (fastest)", False, False),
            ("claude-opus-5-5", "Opus 5.5", True, True)])
        self.assertNotIn("example.com", json.dumps(found))

    def test_asking_claude_is_no_request_to_the_ai(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "secret"}):
            self.ask("claude", self.claude(CLAUDE))
        sent = [json.loads(x) for x in self.call.kwargs["input"].splitlines()]
        self.assertEqual([x["type"] for x in sent], ["control_request"])  # a question would be “user”
        self.assertNotIn("ANTHROPIC_API_KEY", self.call.kwargs["env"])

    def test_without_an_answer_there_are_the_models_from_the_manual(self):
        for provider in ("claude", "openai", "gemini"):
            for case in ({"output": "error: unknown option"}, {"output": '{"type": "control_response", "response": {}}'}, {"error": FileNotFoundError()},
                         {"error": subprocess.TimeoutExpired("x", 45)}):
                self.assertEqual([m["id"] for m in self.ask(provider, **case)], ai_accounts.MODELS[provider], (provider, case))

    def test_codex_and_antigravity(self):
        codex = {"models": [{"slug": "b", "priority": 2, "visibility": "list"}, {"slug": "hidden", "priority": 0, "visibility": "hide"},
                            {"slug": "a", "display_name": "A", "priority": 1, "visibility": "list", "input_modalities": ["text", "image"]}]}
        self.assertEqual([(m["id"], m["name"], m["image"]) for m in self.ask("openai", json.dumps(codex))], [("a", "A", True), ("b", "b", None)])
        listed = "Available models:\n* gemini-4-neon-xhigh (default)\n  gemini-pro-orchestrator\n  claude-sonnet-5-5-thinking\n  gpt-oss-120b-medium\n"
        self.assertEqual([m["id"] for m in self.ask("gemini", listed)], ["gemini-4-neon-xhigh", "claude-sonnet-5-5-thinking", "gpt-oss-120b-medium"])

    def test_vibe_keeps_its_list_in_a_file(self):
        def model(i, **more):
            return {"id": i, "label": i.upper(), "capabilities": {"function_calling": True, "vision": i == "large"}, **more}
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"VIBE_HOME": home}):
            self.assertEqual([m["id"] for m in ai.models("mistral")], ai_accounts.MODELS["mistral"])  # never started
            (Path(home) / "model_catalog_cache.json").write_text(json.dumps({
                "old account": {"stored_at_timestamp": 1, "payload": {"models": [model("gone")]}},
                "account": {"stored_at_timestamp": 2, "payload": {"models": [
                    model("large"), model("small", provider="mistral"), model("other", provider="somebody"), model("locked", requires={"plan": "pro"}),
                    {"id": "speech", "label": "Speech", "capabilities": {}}]}}}), encoding="utf-8")
            self.assertEqual([(m["id"], m["name"], m["image"]) for m in ai.models("mistral")], [("large", "LARGE", True), ("small", "SMALL", False)])

    def test_the_name_of_a_local_model_stays_during_its_download(self):
        lines = [json.dumps({"digest": "a", "total": 6_600_000_000, "completed": 1_200_000_000}).encode()]
        answer, seen = mock.MagicMock(), []
        answer.__enter__.return_value = lines
        with mock.patch.object(ai, "PROGRESS", mock.MagicMock(update=lambda **k: seen.append(k.get("text")), get=lambda *a: None)), \
                mock.patch.object(ai, "ollama_status", lambda: {"running": True}), mock.patch.object(ai, "set_model", mock.Mock()), \
                mock.patch.object(ai._OPENER, "open", mock.Mock(return_value=answer)), mock.patch.object(ai.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
            ai.pull_ollama("qwen3.5:9b")
        self.assertEqual(seen, ["qwen3.5:9b is being prepared", "qwen3.5:9b: 1,2 of 6,6 GB", "qwen3.5:9b is ready."])

    def test_the_choice_stays(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ai, "settings_file", lambda: Path(folder) / "settings.json"):
            self.assertEqual(ai.model("claude"), ai.CLAUDE_DEFAULT)
            ai.set_model("claude", "claude-opus-9-1")  # newer than the app
            self.assertEqual((ai.model("claude"), ai.display_name("claude")), ("claude-opus-9-1", "Opus 9.1"))
            for wrong in ("opus", "", "claude-opus --help;"):
                self.assertRaises(ai.AiError, ai.set_model, "claude", wrong)
            ai.save_settings(models={"claude": "opus"})  # from an old version
            self.assertEqual(ai.model("claude"), ai.CLAUDE_DEFAULT)

    def test_names(self):
        for i, name in (("claude-opus-5-6", "Opus 5.6"), ("claude-fable-5", "Fable 5"), ("claude-sonnet-4-20250514", "Sonnet 4"),
                        ("us.anthropic.claude-haiku-4-5-20251001-v1:0", "Haiku 4.5"), ("claude-next", "claude-next")):
            self.assertEqual(ai_accounts.claude_name(i), name)


class DamagedAnswers(unittest.TestCase):
    def test_json_that_cannot_be_read(self):
        """Small models write a comma too many or add a second object. The player has to read what is missing, not where the comma is."""
        actions = {"The AI did not deliver a checklist.": server.ai_endgame, "The AI did not deliver a search string.": lambda: server.ai_search("rings"),
                   "The AI did not deliver any values: ": lambda: server.ai_screenshot({}), "The AI did not deliver anything: ": lambda: server.read_guide_gear(3, {}),
                   "The AI did not deliver a build summary. ": lambda: server.setup_build("The guide of a build. " * 20, "", "")}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(server, "C", server.Paths(Path(folder))), mock.patch.object(server, "context", lambda *a, **k: ""), \
                mock.patch.object(server, "state", dict), mock.patch.object(server, "endgame_checks", list), mock.patch.object(server, "language_of_game", lambda: "en"), \
                mock.patch.object(server, "take_picture", lambda picture, target: ""), mock.patch.object(ai, "settings_file", lambda: Path(folder) / "settings.json"):
            for answer in ('{"points": [{"text": "a"},], "string": "x"}', 'Here: {"points": []} and {"string": "x"}', "Sorry, no."):
                with mock.patch.object(server, "ask_ai", lambda *a, **k: {"answer": answer}):
                    for message, action in actions.items():
                        with self.assertRaises(RuntimeError, msg=(message, answer)) as e:
                            action()
                        self.assertTrue(str(e.exception).startswith(message), str(e.exception))
        self.assertEqual(server.json_of('```json\n{"points": [{"text": "a"}]}\n```'), {"points": [{"text": "a"}]})


if __name__ == "__main__":
    unittest.main()
