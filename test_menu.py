"""Offline, interactive startup tests. No real API key, catalogue or external network."""
from contextlib import redirect_stdout
import io
import json
import os
import sys
import unittest
from unittest.mock import Mock, patch

import choix_modele
import lancer
import providers

GOOD = json.dumps({"reponse": "3 crédits", "sources": [1]})


def chat_answer(content=GOOD):
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


def response(data=None, status=200):
    return Mock(status=status, read=Mock(return_value=json.dumps(data).encode()))


class MenuTests(unittest.TestCase):
    def setUp(self):
        self.google = Mock(ANSWER="Return JSON")
        self.output = io.StringIO()
        self.network = Mock()
        self.key_prompt = Mock(return_value="test-dummy")
        managers = [
            patch.dict(os.environ, {}, clear=True),
            patch.dict(sys.modules, chat_gemini=self.google),
            patch("providers.load", return_value=providers.settings_for("gemini")),
            patch("providers.http.client.HTTPSConnection", self.network),
            patch("providers.prompt_key", self.key_prompt),
            redirect_stdout(self.output),
        ]
        for manager in managers:
            self.enterContext(manager)

    def start(self, *answers):
        with patch("builtins.input", side_effect=answers):
            result = lancer.configure_provider(menu=True)
        self.assertNotIn("test-dummy", self.output.getvalue())
        return result

    def test_bad_option_and_local_do_not_read_credentials(self):
        self.assertEqual(self.start("9", "0"), choix_modele.LOCAL)
        self.assertFalse(self.network.called or self.google.api_request.called or self.key_prompt.called)

    def test_gemini_pagination_pro_model_and_retry_without_new_key(self):
        def row(name):
            return dict(name="models/"+name, supportedGenerationMethods=["generateContent"])
        self.network.return_value.getresponse.side_effect = [
            response({"models":[row("gemini-image"), row("gemini-flash"), {"name":"models/bad"}],
                      "nextPageToken":"a/b"}),
            response({"models":[row("gemini-flash"), row("gemini-pro")]}),
            response(status=404),
            response({"candidates":[{"content":{"parts":[{"text":GOOD}]}}]}),
        ]
        api, key, model = self.start("1", "1", "2")
        self.assertEqual(api.provider,"gemini")
        self.assertEqual(model, "gemini-pro")
        calls = self.network.return_value.request.call_args_list
        self.assertEqual(len(calls), 4)
        self.assertIn("pageToken=a%2Fb", calls[1].args[1])
        self.assertIn("gemini-flash:generateContent", calls[2].args[1])
        self.assertIn("gemini-pro:generateContent", calls[3].args[1])
        self.key_prompt.assert_called_once()
        self.assertNotIn("gemini-image", self.output.getvalue())

    def test_auto_flash_uses_validated_models_only(self):
        names = ["gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite",
                 "gemini-3.5-flash-lite", "gemini-pro", "gemini-flash-latest"]
        self.network.return_value.getresponse.side_effect = [
            response({"models":[{"name":"models/"+name,"supportedGenerationMethods":["generateContent"]}
                                for name in names]}),
            response({"error":{"message":"model not found for generateContent"}}, 404),
            response({"candidates":[{"content":{"parts":[{"text":GOOD}]}}]}),
        ]
        api, _, model = self.start("1", "a")
        self.assertEqual(model, "gemini-3.1-flash-lite")
        self.assertEqual(api.automatic, ("gemini-3.1-flash-lite", "gemini-3.8-flash"))
        self.assertNotIn("gemini-2.5-flash",self.output.getvalue())
        calls = self.network.return_value.request.call_args_list
        self.assertEqual(len(calls),3)
        self.assertIn("gemini-3.5-flash-lite:generateContent",calls[1].args[1])

    def test_openai_key_isolation_and_filter(self):
        os.environ.update(GEMINI_API_KEY="google-only", ANTHROPIC_API_KEY="claude-only",
                          OPENAI_API_KEY="openai-only", UNIASSIST_CHAT_API_KEY="custom-only")
        self.network.return_value.getresponse.side_effect = [
            response({"data":[{"id":"gpt-image-1"}, {"id":"text-embedding-3-small"},
                              {"id":"gpt-realtime"}, {"id":"gpt-demo"}, {"id":"gpt-large"}]}),
            response(chat_answer()),
        ]
        api, key, model = self.start("2", "/large", "1")
        self.assertEqual((api.provider, key, model), ("openai", "openai-only", "gpt-large"))
        self.key_prompt.assert_not_called()
        self.assertNotIn("openai-only", self.output.getvalue())
        self.assertNotIn("gpt-image", self.output.getvalue())
        self.assertEqual([c.args[0] for c in self.network.call_args_list], ["api.openai.com"]*2)
        get, post = self.network.return_value.request.call_args_list
        self.assertEqual(get.args, ("GET", "/v1/models"))
        self.assertEqual(post.args, ("POST", "/v1/chat/completions"))
        for request in [get, post]:
            self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer openai-only")
        body = json.loads(post.kwargs["body"])
        self.assertFalse(body["store"])
        self.assertEqual(body["model"], model)
        self.assertEqual(body["response_format"]["type"], "json_object")

    def test_claude_protocol_and_pages(self):
        os.environ["OPENAI_API_KEY"] = "unused"
        self.network.return_value.getresponse.side_effect = [
            response({"data":[{"id":"claude-one"}], "last_id":"cursor/1", "has_more":True}),
            response({"data":[{"id":"claude-two"}]}),
            response({"content":[{"type":"thinking","thinking":"ignored"}, {"type":"text","text":GOOD}],
                      "stop_reason":"end_turn"}),
        ]
        api, key, model = self.start("3", "2")
        self.assertEqual((api.provider,key,model), ("anthropic","test-dummy","claude-two"))
        self.assertEqual([c.args[0] for c in self.network.call_args_list], ["api.anthropic.com"]*3)
        first, second, post = self.network.return_value.request.call_args_list
        self.assertIn("after_id=cursor%2F1", second.args[1])
        self.assertEqual(post.args, ("POST", "/v1/messages"))
        for request in [first, second, post]:
            headers = request.kwargs["headers"]
            self.assertEqual(headers["x-api-key"], "test-dummy")
            self.assertIn("anthropic-version", headers)
            self.assertNotIn("Authorization", headers)
        body=json.loads(post.kwargs["body"])
        self.assertIn("JSON",body["system"])
        self.assertEqual(body["messages"][0]["role"], "user")
        self.assertNotIn("response_format",body)
        self.assertGreater(body["max_tokens"], 0)

    def test_mistral_capabilities(self):
        self.network.return_value.getresponse.side_effect = [
            response({"data":[{"id":"auxiliary","capabilities":{"completion_chat":False}},
                              {"id":"mistral-demo","capabilities":{"completion_chat":True}}]}),
            response(chat_answer()),
        ]
        api, _, model = self.start("4", "1")
        self.assertEqual((api.provider,model),("mistral","mistral-demo"))
        self.assertEqual(self.network.call_args.args[0],"api.mistral.ai")
        self.assertNotIn("auxiliary",self.output.getvalue())
        self.assertNotIn("store",json.loads(self.network.return_value.request.call_args.kwargs["body"]))

    def test_custom_destinations_never_receive_an_environment_key(self):
        os.environ["UNIASSIST_CHAT_API_KEY"]="unrelated"
        self.network.return_value.getresponse.side_effect = [response(status=403),response(chat_answer())]
        api, key, model = self.start("5","http://example.org/chat","5","https://example.org/v1/chat/completions","org/demo")
        self.assertEqual((api.provider,key,model), ("chat-completions","test-dummy","org/demo"))
        self.assertEqual(self.network.call_count, 2)
        for c in self.network.return_value.request.call_args_list:
            self.assertNotIn("unrelated", str(c))
        self.key_prompt.assert_called_once()

    def test_change_key_after_401_and_cancel(self):
        os.environ["OPENAI_API_KEY"] = "bad-test"
        self.network.return_value.getresponse.side_effect = [
            response(status=401),response({"data":[{"id":"gpt-demo"}]})]
        self.assertEqual(self.start("2","r","0"),choix_modele.LOCAL)
        requests = self.network.return_value.request.call_args_list
        self.assertEqual(requests[0].kwargs["headers"]["Authorization"],"Bearer bad-test")
        self.assertEqual(requests[1].kwargs["headers"]["Authorization"],"Bearer test-dummy")
        self.assertNotIn("bad-test",self.output.getvalue())

    def test_bad_or_truncated_answer_never_validates(self):
        self.network.return_value.getresponse.side_effect = [
            response({"data":[{"id":"claude-demo"}]}),
            response({"content":[{"type":"text","text":GOOD}],"stop_reason":"max_tokens"}),
            response({"content":[{"type":"text","text":'{"reponse":"33","sources":[true]}'}],
                      "stop_reason":"end_turn"}),
        ]
        self.assertEqual(self.start("3","1","1","0"),choix_modele.LOCAL)
        self.assertEqual(self.output.getvalue().count("Échec du test"),2)

    def test_config_pinned_model_never_lists(self):
        for provider in ("anthropic","openai","mistral"):
            with self.subTest(provider=provider):
                self.network.reset_mock()
                self.network.return_value.getresponse.return_value = response(
                    {"content":[{"type":"text","text":GOOD}],"stop_reason":"end_turn"}
                    if provider=="anthropic" else chat_answer())
                with patch("providers.load", return_value=providers.settings_for(provider,"preset")):
                    api, _, name = lancer.configure_provider()
                self.assertEqual((api.provider,name),(provider,"preset"))
                self.network.return_value.request.assert_called_once()
                self.assertEqual(self.network.return_value.request.call_args.args[0],"POST")

    def test_filter_pages_and_malformed_remote_ids(self):
        self.network.return_value.getresponse.side_effect = [
            response({"data":[{"id":n} for n in [None,"gpt-\x1b[2J","gpt-test-dummy"]+
                              ["gpt-demo-"+str(i) for i in range(12)]]}),
            response(chat_answer())]
        _,_,model=self.start("2","99","+","11")
        self.assertNotIn("\x1b",self.output.getvalue())
        self.assertEqual(model,"gpt-demo-10")


if __name__ == "__main__":
    unittest.main()
