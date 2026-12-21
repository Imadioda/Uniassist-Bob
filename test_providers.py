"""Offline checks for provider configuration. No runtime, real key or network required."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import lancer
import providers


class ProviderTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config.toml"

    def config(self, text):
        self.path.write_text(text)
        return providers.load(self.path)

    def test_defaults_template_and_override(self):
        template = providers.load(Path(__file__).with_name("config.example.toml"))
        self.assertEqual(template, providers.load(self.path))
        self.assertEqual(template.provider, "gemini")
        self.assertEqual(template.model, "")
        self.assertEqual(self.config('model = "models/test-flash"').model, "test-flash")
        os.environ["GEMINI_MODEL"] = "override"
        self.assertEqual(providers.load(self.path).model, "override")

    def test_rejects_unsafe_or_incomplete_settings(self):
        base = 'provider="chat-completions"\nmodel="demo"\n'
        invalid = ['api_key="test"', 'provider="other"', 'model=1', 'model="bad model"',
                   'endpoint="https://example.org"', base, 'provider="chat-completions"']
        invalid += [base + 'endpoint="'+url+'"' for url in (
            "http://example.org/chat", "https://user:pass@example.org/chat",
            "https://example.org/chat?key=example", "https://example.org/chat#key",
            "https://example.org:invalid/chat", "https://example.org/",
            "https://api.example.org/v1/chat/completions")]
        invalid.append('model="sk-' + "x"*30 + '"')
        for text in invalid:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.config(text)

    def test_separate_keys_and_empty_prompt(self):
        os.environ["GEMINI_API_KEY"] = "only-for-gemini"
        os.environ["GEMINI_MODEL"] = "only-for-gemini"
        self.assertEqual(providers.read_key(providers.load(self.path)), "only-for-gemini")
        config = self.config('provider="chat-completions"\nmodel="demo"\nendpoint="https://example.org/chat"')
        self.assertEqual(config.model, "demo")
        for entry in ("", "\n"):
            with patch("sys.stdin", io.StringIO(entry)), redirect_stdout(io.StringIO()):
                self.assertEqual(providers.read_key(config), "")
        os.environ["UNIASSIST_CHAT_API_KEY"] = "only-for-chat"
        self.assertEqual(providers.read_key(config), "only-for-chat")

    def test_visible_paste_cleanup(self):
        config = providers.load(self.path)
        for pasted in ("   Demo-_A.2==   \n", "\ufeff\u200b \tDemo-_A.2==\xa0\u2060\n",
                       "\x1b[200~  Demo-_A.2== \x1b[201~\n"):
            out = io.StringIO()
            with patch("sys.stdin", io.StringIO(pasted)), redirect_stdout(out):
                self.assertEqual(providers.read_key(config), "Demo-_A.2==")
            self.assertIn("saisie visible", out.getvalue())
            self.assertNotIn("Demo-_A", out.getvalue())  # No logging or reprinting.
        os.environ["GEMINI_API_KEY"] = " \ufefftest-token\u200b "
        self.assertEqual(providers.read_key(config), "test-token")

    def test_internal_space_reprompt(self):
        out = io.StringIO()
        with patch("sys.stdin", io.StringIO("invalid internal space\n  test-token\n")), redirect_stdout(out):
            self.assertEqual(providers.read_key(providers.load(self.path)), "test-token")
        self.assertIn("espace interne", out.getvalue())
        self.assertNotIn("invalid internal", out.getvalue())

    @patch("providers.http.client.HTTPSConnection")
    def test_startup_contract_and_redaction(self, connection):
        config = self.config('provider="chat-completions"\nmodel="model/a"\nendpoint="https://example.org:8443/v1/chat/completions"')
        os.environ["UNIASSIST_CHAT_API_KEY"] = "only-for-chat"
        os.environ["GEMINI_API_KEY"] = "only-for-gemini"
        gemini = Mock(ANSWER="Return JSON")
        response = connection.return_value.getresponse.return_value
        response.status = 200
        answer = json.dumps({"reponse": "3 crédits", "sources": [1]})
        response.read.return_value = json.dumps({"choices": [
            {"message": {"content": answer}, "finish_reason": "stop"}]}).encode()
        out = io.StringIO()
        with patch.dict(sys.modules, chat_gemini=gemini), patch("providers.load", return_value=config), redirect_stdout(out):
            api, key, model = lancer.configure_provider()
            self.assertIsInstance(api, providers.ChatCompletions)
            self.assertEqual((key, model), ("only-for-chat", "model/a"))
            gemini.generate.assert_not_called()
            gemini.api_request.assert_not_called()
            connection.assert_called_once_with("example.org", 8443, timeout=30)
            request = connection.return_value.request.call_args
            self.assertEqual(request.args, ("POST", "/v1/chat/completions"))
            self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer only-for-chat")
            body = json.loads(request.kwargs["body"])
            self.assertEqual(body["model"], "model/a")
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertNotIn("only-for-", str(body))
            for status, raw in [(302, b""), (401, b"only-for-chat"), (200, b"{}"), (200, b"invalid")]:
                response.status, response.read.return_value = status, raw
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(lancer.configure_provider(), (None,"",""))
            self.assertEqual(connection.return_value.close.call_count, 5)
        self.assertNotIn("only-for-", out.getvalue())

    @patch("providers.http.client.HTTPSConnection")
    def test_pinned_gemini_does_not_list_or_switch_models(self, conn):
        config = self.config('model="my-model"')
        os.environ["GEMINI_API_KEY"] = "dummy"
        gemini = Mock(ANSWER="Return JSON")
        response = conn.return_value.getresponse.return_value
        response.status = 200
        part = {"text":json.dumps({"reponse":"3 crédits", "sources":[1]})}
        response.read.return_value = json.dumps({"candidates":[{"content":{"parts":[part]}}]}).encode()
        with patch.dict(sys.modules, chat_gemini=gemini), patch("providers.load", return_value=config), redirect_stdout(io.StringIO()):
            api, key, model = lancer.configure_provider()
        self.assertEqual((api.provider, key, model), ("gemini", "dummy", "my-model"))
        self.assertFalse(api.automatic)
        conn.return_value.request.assert_called_once()
        request = conn.return_value.request.call_args
        self.assertEqual(request.args, ("POST","/v1beta/models/my-model:generateContent"))
        self.assertEqual(request.kwargs["headers"]["x-goog-api-key"], "dummy")
        self.assertEqual(json.loads(request.kwargs["body"])["generationConfig"]["responseMimeType"],"application/json")


if __name__ == "__main__":
    unittest.main()
