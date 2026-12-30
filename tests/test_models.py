"""Which models the app offers: the ones the program of the provider lists, otherwise those from its manual. No program is started here."""
import contextlib
import http.client
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import ai  # noqa: E402
import ai_accounts  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402

CLAUDE = [{"value": "default", "resolvedModel": "claude-opus-5-6", "displayName": "Default (recommended)"},
          {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus 5.6"},
          {"value": "opus[1m]", "resolvedModel": "claude-opus-5-6[1m]", "displayName": "Opus"},
          {"value": "haiku", "resolvedModel": "claude-haiku-4-5-20251001", "displayName": "Haiku 4.5"},
          {"value": "claude-opus-5-5", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5", "overflow": True},
          {"value": "sonnet", "displayName": "a version that does not say what is behind the short name"}]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (mock.patch.object(ai, "KEY_FILE", Path(folder.name) / "keys.json"), mock.patch.object(ai, "settings_file", lambda: Path(folder.name) / "armory-settings.json"), mock.patch.dict(ai._SIGNING_IN, clear=True)):
            p.start()
            self.addCleanup(p.stop)


class Models(Case):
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

    def test_the_last_list_is_kept_for_a_day(self):
        """Every page that loaded asked the provider for its models. The program of a subscription takes seconds for it."""
        self.assertEqual(ai.known_models("claude"), ([], True))
        self.ask("claude", self.claude(CLAUDE))
        with mock.patch.object(ai_accounts, "listed", mock.Mock(side_effect=AssertionError("asked"))):
            found, renew = ai.known_models("claude")
        self.assertEqual((found[0], renew), ({"id": "claude-opus-5-6", "name": "Opus 5.6 (thorough)", "image": True, "info": "", "older": False, "tested": True}, False))
        self.assertNotIn("example.com", ai.KEY_FILE.with_name("ai-models.json").read_text(encoding="utf-8"))
        now = ai.time.time()
        for later, renew in ((23 * 3600, False), (25 * 3600, True), (-3600, True)):
            with mock.patch.object(ai.time, "time", lambda t=later: now + t):
                self.assertEqual((len(ai.known_models("claude")[0]), ai.known_models("claude")[1]), (3, renew), later)
        with mock.patch.object(ai.time, "time", lambda: now + 25 * 3600):  # the program does not answer: the last list stays, and it is not asked with the next page again
            self.assertEqual(len(self.ask("claude", "error")), 3)
            self.assertFalse(ai.known_models("claude")[1])
        self.assertEqual([m["id"] for m in self.ask("gemini", "error")], ai_accounts.MODELS["gemini"])
        self.assertEqual(ai.known_models("gemini"), ([], True), "the models from the manual are no answer")

    def test_the_list_belongs_to_an_account(self):
        for provider, forget in (("claude", lambda: server.ai_action({"action": "subscription_sign_in", "provider": "claude"})), ("own", lambda: ai.set_address("http://127.0.0.1:1")),
                                 ("openrouter", lambda: ai.set_api_key("openrouter", ""))):
            ai.keep_models(provider, [{"id": "a", "name": "A"}])
            self.assertEqual(len(ai.known_models(provider)[0]), 1)
            with mock.patch.object(ai_accounts, "sign_in"), mock.patch.object(ai, "overview", dict), mock.patch.object(ai, "ollama_status", dict):
                forget()
            self.assertEqual(ai.known_models(provider), ([], True), provider)
        ai.keep_models("claude", [{"id": "a", "name": "A"}])
        self.assertTrue(ai.known_models("claude")[1], "the window to sign in can still be open, so this may be the list of the account from before")
        ai.keep_models("ollama", [{"id": "a", "name": "A"}])
        self.assertTrue(ai.known_models("ollama")[1], "the player can change them without the app")
        for broken in ("", "[]", '{"own": 1}', '{"own": {"time": "x", "models": [{}]}}', '{"own": {"time": 1, "models": [{"name": 2}]}}'):
            ai.KEY_FILE.with_name("ai-models.json").write_text(broken, encoding="utf-8")
            self.assertEqual(ai.known_models("own"), ([], True), broken)

    def test_the_name_of_a_local_model_stays_during_its_download(self):
        lines = [json.dumps(x).encode() for x in ({"digest": "a", "total": 6_600_000_000, "completed": 1_200_000_000}, {"status": "success"})]
        answer, seen = mock.MagicMock(), []
        answer.__enter__.return_value = lines
        with mock.patch.object(ai, "PROGRESS", mock.MagicMock(update=lambda **k: seen.append(k.get("text")), get=lambda *a: None)), \
                mock.patch.object(ai, "ollama_status", lambda: {"running": True}), mock.patch.object(ai, "set_model", mock.Mock()), \
                mock.patch.object(ai._OPENER, "open", mock.Mock(return_value=answer)), mock.patch.object(ai.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
            ai.pull_ollama("qwen3.5:9b")
        self.assertEqual(seen, ["qwen3.5:9b is being prepared", "qwen3.5:9b: 1.2 of 6.6 GB", "qwen3.5:9b is ready."])

    def test_a_download_that_breaks_off(self):
        """It was “ready” with 1.2 of 6.6 GB, and the app chose the model"""
        part, done = (json.dumps(x).encode() + b"\n" for x in ({"digest": "a", "total": 6_600_000_000, "completed": 1_200_000_000}, {"status": "success"}))

        def lines(*those):
            for z in those:
                if isinstance(z, Exception):
                    raise z
                yield z
        broke_off, refused = "Download failed: Ollama: the connection broke off", urllib.error.URLError(ConnectionRefusedError())
        for case, message in (((part, done), None), ((part,), broke_off), ((part, b'{"digest": "a", "to'), broke_off), ((part, http.client.IncompleteRead(b"")), broke_off),
                              ((part, ConnectionResetError(104, "Connection reset by peer")), broke_off), ((), broke_off), ((b"[]\n",), broke_off),
                              ((part, TimeoutError("timed out")), "Download failed: Ollama (local) did not answer in time."),
                              ((refused,), "Download failed: Ollama is not running. Click “Start Ollama” in the AI settings."),
                              ((part, b'{"error": "no space left on device"}\n'), "Download failed: no space left on device"),
                              ((part, b'{"total": "6.6 GB"}\n'), "Download failed: Ollama (local) did not send a valid answer.")):
            answer, chosen, progress = mock.MagicMock(), mock.Mock(), {}
            answer.__enter__.return_value = lines(*case)
            with mock.patch.object(ai, "PROGRESS", progress), mock.patch.object(ai, "ollama_status", lambda: {"running": True}), mock.patch.object(ai, "set_model", chosen), \
                    mock.patch.object(ai._OPENER, "open", mock.Mock(return_value=answer)), mock.patch.object(ai.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
                ai.pull_ollama("qwen3.5:9b")
            self.assertEqual((progress["running"], progress.get("error"), chosen.called), (False, message, message is None), case)

    def test_sizes_with_the_decimal_sign_of_the_language(self):
        """“4,3B” and “6,6 GB” were written with a comma in every language, also in English."""
        tags = {"models": [{"name": "qwen", "size": 3.3e9, "details": {"parameter_size": "4.3B"}}]}
        info = {"details": {"parameter_size": "4.3B"}, "capabilities": ["completion"]}
        self.addCleanup(translation.activate, translation.code())
        for code, sign in (("en", "."), ("de", ","), ("ru", ","), ("ko", ".")):
            translation.activate(code)
            with mock.patch.object(ai, "_json", lambda url, *a, **k: info if url.endswith("/show") else tags if url.endswith("/tags") else {"version": "1"}), \
                    mock.patch.object(ai, "_OLLAMA_INFO", {}), mock.patch.object(ai, "model", lambda *a: "qwen"):
                self.assertEqual(ai.models("ollama")[0]["info"], f"4{sign}3B · 3{sign}3 GB", code)
                self.assertEqual(ai.local_note("ollama")["reasons"][0], f"qwen is too small at 4{sign}3B.", code)
                self.assertEqual([x["size"] for x in ai.ollama_status()["recommended"]], [f"6{sign}6 GB", f"3{sign}3 GB"], code)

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


class Room(Case):
    """How long a question can be. Only the length chosen in the settings counted, so a model with less refused every question."""
    LM = {"/api/v0/models": {"data": [{"id": "other", "max_context_length": 1}, {"id": "small", "state": "loaded", "max_context_length": 32768, "loaded_context_length": 8192}]}}

    def know(self, provider, pages, chosen=16384):
        """(tokens, characters of a question, tokens of an answer) for a server with these pages."""
        self.asked = []

        def page(url, data=None, key="", timeout=30):
            self.asked.append(url.split("/", 3)[3])
            if (path := "/" + self.asked[-1]) not in pages:
                raise urllib.error.HTTPError(url, 404, "Not found", {}, io.BytesIO(b""))
            return pages[path]
        for patch in (mock.patch.object(ai, "_json", page), mock.patch.object(ai, "provider", lambda: provider), mock.patch.object(ai, "model", lambda *a: "small"), mock.patch.object(ai, "api_key", lambda a: ""),
                      mock.patch.object(ai, "address", lambda a: "http://127.0.0.1:1234/v1"), mock.patch.object(ai, "context_length", lambda: chosen), mock.patch.dict(ai._OLLAMA_INFO, clear=True), mock.patch.dict(ai._OWN_CONTEXT, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        ai.know_context()
        return ai.room(), ai.limit_chars(), ai.answer_tokens()

    def test_the_smaller_one_counts(self):
        ollama = lambda n: {"/api/show": {"capabilities": [], "model_info": {"llama.context_length": n}}}  # noqa: E731
        small, usual = (8192, 14747, 2730), (16384, 36136, 3000)
        for provider, pages, found in (("ollama", ollama(8192), small), ("ollama", ollama(131072), usual), ("ollama", ollama("?"), usual), ("ollama", {}, usual), ("own", self.LM, small), ("own", {}, usual),
                                       ("own", {"/v1/models": {"data": [{"id": "small", "max_model_len": 8192}]}}, small), ("own", {"/v1/models": {"data": "x"}}, usual),
                                       ("own", {"/v1/models": {"data": [{"id": "small"}]}, "/props": {"default_generation_settings": {"n_ctx": 8192}}}, small), ("claude", {}, (16384, None, 3000))):
            with self.subTest(provider=provider, pages=pages):
                self.assertEqual(self.know(provider, pages), found)
        self.assertEqual(self.asked, [], "a service on the internet is not asked")

    def test_a_question_that_cannot_be_short_enough(self):
        self.know("own", self.LM)
        with mock.patch.object(ai, "_openai", mock.Mock(return_value={"answer": "x"})) as sent, mock.patch.object(ai, "words_of_game", lambda s, p: s), mock.patch.object(translation, "for_answer", lambda p, s: (p, s)):
            ai.ask("a" * 14000, "", Path())
            with self.assertRaisesRegex(ai.AiError, "“small” only takes 8192 tokens at once, and even the shortened question needs more"):
                ai.ask("a" * 20000, "", Path())
        self.assertEqual(sent.call_count, 1, "nothing is sent")

    def test_every_question_asks_once(self):
        """A server can load the model again with another length."""
        with mock.patch.dict(server.STATUS, ai_active=0), mock.patch.object(ai, "know_context") as asked:
            with server.ai_at_work(), server.ai_at_work():
                self.assertEqual(asked.call_count, 1)
            with server.ai_at_work():
                self.assertEqual(asked.call_count, 2)


class WithoutAnAnswer(Case):
    """The player reads why there is no answer, and not a line of Python"""

    def setUp(self):
        super().setUp()
        body = self.body = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                text, missing, code = (b'{"capabilities": ["completion"]}', 0, 200) if self.path == "/api/show" else (body["text"], body["missing"], body["code"])
                self.send_response(code)
                if code == 200:
                    self.send_header("Content-Length", str(len(text) + missing))
                else:  # in pieces, and the last one does not come
                    self.send_header("Transfer-Encoding", "chunked")
                    text = b"%x\r\n" % (len(text) + 50) + text
                self.end_headers()
                self.wfile.write(text)
                self.close_connection = True
            do_GET = do_POST

            def log_message(self, *a):
                pass

        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        host = f"127.0.0.1:{web.server_port}"
        for patch in (mock.patch.dict(os.environ, {"OLLAMA_HOST": host}), mock.patch.object(ai, "model", lambda a: "small"), mock.patch.object(ai, "address", lambda a: f"http://{host}/v1"),
                      mock.patch.object(ai, "api_key", lambda a: ""), mock.patch.dict(ai._OLLAMA_INFO, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def message(self, ask, text, missing=0, code=200):
        self.body.update(text=text, missing=missing, code=code)
        with self.assertRaises(ai.AiError) as e:
            ask()
        return str(e.exception)

    def test_an_answer_that_breaks_off(self):
        own, ollama = (lambda: ai._openai("own", "Question", "Rules", None, 10, False)), (lambda: ai._ollama("Question", "Rules", None, 10, False))
        for case in ((b'{"choices": [{"message": {"content": "Eq', 40), (b"", 0), (b"\xff\xfe\x80{}", 0), (b"<html>Sign in to the Wi-Fi</html>", 0), (b"[]", 0), (b"null", 0)):
            self.assertEqual(self.message(own, *case), "Own server (e.g. LM Studio) did not send a valid answer.", case)
            self.assertEqual(self.message(ollama, *case), "Ollama did not send a valid answer.", case)
        for ask in (own, ollama, lambda: ai.models("own"), lambda: ai.models("ollama")):
            self.assertRegex(self.message(ask, b'{"error": "x', code=400), r"^(Own server|Ollama) \(.*\) does not understand the request and gives no reason. \(400\)$")

    def test_an_error_without_a_reason(self):
        """It said “… reports error 400: ” with nothing behind it."""
        for code, words in ((400, "does not understand the request and gives no reason. (400)"), (401, "rejects the API key or it has no permission. (401)"), (403, "rejects the API key or it has no permission. (403)"),
                            (404, "does not know this model"), (408, "did not answer in time."), (413, "The request is too long for this model. (413)"), (429, "is throttling (too many requests)"),
                            (500, "is having an outage right now. (500)"), (503, "is having an outage right now. (503)"), (418, "reports error 418 and gives no reason.")):
            for body in (b"", b"{}", b" \n", b'{"error": {"message": ""}}', b'{"error": null}', b"<html></html>"):
                e = urllib.error.HTTPError("x", code, "Oops", {}, io.BytesIO(body))
                said = ai._explain("own", code, ai._error_text(e))
                self.assertIn(words, said, (code, body))
                self.assertNotRegex(said, r":\s*$|\(\)")
        self.assertEqual(ai._explain("own", 400, "bad tool"), "Own server (e.g. LM Studio) reports error 400: bad tool")

    def test_an_answer_of_another_service(self):
        """It is JSON, but has another shape"""
        own, ollama = (lambda: ai._openai("own", "Question", "Rules", None, 10, False)), (lambda: ai._ollama("Question", "Rules", None, 10, False))
        for text in (b'{"message": "hello"}', b'{"message": ["hello"]}', b'{"message": {"content": {"a": 1}}}', b'{"choices": [null]}', b'{"choices": {"a": 1}}',
                     b'{"choices": [{"message": "hello"}]}', b'{"choices": [{"message": {"content": [{"type": "text", "text": 5}, "x"]}}], "usage": [1]}', b'{"ok": true}'):
            self.assertEqual(self.message(own, text), "Own server (e.g. LM Studio) sent an empty answer.", text)
            self.assertEqual(self.message(ollama, text), "small sent an empty answer.", text)
        for provider, texts in (("own", (b'{"data": "x"}', b'{"data": {"a": 1}}', b'{"data": ["x", null]}')), ("ollama", (b'{"models": null}', b'{"models": {"a": 1}}', b'{"models": ["x", {}]}'))):
            for text in texts:
                self.body.update(text=text, missing=0, code=200)
                self.assertEqual(ai.models(provider), [], text)

    def test_a_part_of_an_answer_with_another_type(self):
        """With a number as a text the player read “unsupported operand type(s) for /: 'str' and 'int'”. That line is only in the log now."""
        ask = lambda: ai.ask("Question", "Rules", Path("."))  # noqa: E731
        with mock.patch.object(ai, "provider", lambda: "ollama"), mock.patch.object(ai, "limit_chars", lambda: 0), mock.patch.object(translation, "RECENT", []) as log, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.message(ask, b'{"message": {"content": "Fine"}, "prompt_eval_count": "10"}'), "Ollama (local) did not send a valid answer.")
            self.assertEqual(self.message(lambda: ai.models("own"), b'{"data": [{"id": "a", "context_length": "32768"}]}'), "Own server (e.g. LM Studio) did not send a valid answer.")
        self.assertRegex("\n".join(log), r"^\S+ \S+  Answer of ollama: TypeError: .* in ai\.py:\d+ \(_ollama\)\n\S+ \S+  Answer of own: TypeError: .* in ai\.py:\d+ \(_models\)$")
        for body, text in ((b'{"error": {"message": ["too long"]}}', '["too long"]'), (b'{"error": {"message": {"detail": "too long"}}}', '{"detail": "too long"}'), (b'{"detail": 7}', "7"), (b'{"error": {"code": 7}}', '{"code": 7}')):
            self.assertEqual(ai._error_text(urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(body))), text)

    def test_claude(self):
        def ask(output, errors=""):
            with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output, errors)):
                return ai._claude("Question", "Rules", None, 10, Path("."), False)["answer"]
        result = {"type": "result", "is_error": False, "result": "**Keep**"}
        self.assertEqual(ask(json.dumps(result)), "**Keep**")
        self.assertEqual(ask(json.dumps([{"type": "system"}, {"type": "assistant", "message": {}}, result])), "**Keep**")  # every step, as with “verbose”
        for output in (json.dumps({**result, "result": ""}), json.dumps({**result, "result": None}), "{}", "[]", "null"):
            self.assertRaisesRegex(ai.AiError, "^Claude sent an empty answer.$", ask, output)
        self.assertRaisesRegex(ai.AiError, "^no output$", ask, "\n", " \n")
        self.assertRaisesRegex(ai.AiError, "^out of memory$", ask, "out of memory\n", " \n")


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


class Quitting(unittest.TestCase):
    def test_ollama_ends_with_the_app(self):
        """“Quit Armory” ended the app at once, without what is registered for the end: Ollama went on running although only the app had started it."""
        gone, ollama = [], mock.Mock(poll=lambda: None)
        with mock.patch.object(ai, "_OLLAMA_PROCESS", ollama), mock.patch.object(server.os, "_exit", gone.append), mock.patch.object(server.time, "sleep"), \
                mock.patch.object(server.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
            server.quit_soon()
        ollama.terminate.assert_called_once_with()
        self.assertEqual(gone, [0])

    def test_it_ends_in_any_case(self):
        """Windows can refuse to end another program. The app must not go on running because of that."""
        gone, ollama = [], mock.Mock(poll=lambda: None, terminate=mock.Mock(side_effect=PermissionError(13, "Access is denied")))
        with mock.patch.object(ai, "_OLLAMA_PROCESS", ollama), mock.patch.object(server.os, "_exit", gone.append), mock.patch.object(server.time, "sleep"), \
                mock.patch.object(server.threading, "Thread", lambda target, daemon: mock.Mock(start=target)), contextlib.suppress(PermissionError):
            server.quit_soon()
        self.assertEqual(gone, [0])


if __name__ == "__main__":
    unittest.main()
