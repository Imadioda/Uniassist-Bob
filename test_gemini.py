"""Offline Gemini transport, failure handling and privacy tests."""
import json
import unittest
from unittest.mock import Mock, call, patch

import fournisseur
import privacy
import providers
from gemini_api import FLASH, Gemini, GoogleError


def response(status=200, payload=None, retry=None):
    if payload is None:
        payload = {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}
    return Mock(status=status, read=Mock(return_value=json.dumps(payload).encode()),
                getheader=Mock(return_value=retry))


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.api = Gemini(providers.settings_for("gemini"), "JSON")
        self.conn = self.enterContext(patch("providers.http.client.HTTPSConnection")).return_value
        self.sleep = self.enterContext(patch("gemini_api.time.sleep"))
        self.enterContext(patch("gemini_api.random.uniform", return_value=0))

    def generate(self):
        return self.api.generate("key", FLASH[0], "JSON", {"question": "test"}, structured=True)

    def paths(self):
        return [c.args[1] for c in self.conn.request.call_args_list]

    def test_pinned_503_retries_without_switching(self):
        self.conn.getresponse.side_effect = [response(503), response(503), response()]
        self.assertEqual(self.generate(), "OK")
        self.assertEqual(self.paths(), [f"/v1beta/models/{FLASH[0]}:generateContent"] * 3)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])
        request = self.conn.request.call_args.kwargs
        self.assertEqual(request["headers"]["x-goog-api-key"], "key")
        config = json.loads(request["body"])["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")

    def test_pinned_404_stops(self):
        self.conn.getresponse.return_value = response(404, {"error": {"message": "Model missing"}})
        with self.assertRaisesRegex(GoogleError, "404.*generateContent"):
            self.generate()
        self.assertEqual(self.conn.request.call_count, 1)
        self.sleep.assert_not_called()

    def test_auto_promotes_successful_candidate(self):
        self.api.automatic = FLASH
        self.conn.getresponse.side_effect = [response(503), response(503), response(), response()]
        self.assertEqual(self.generate(), "OK")
        self.assertEqual([a["http"] for a in self.api.trace.attempts], [503, 503, 200])
        self.assertEqual(self.generate(), "OK")
        self.assertEqual(self.paths(), [f"/v1beta/models/{m}:generateContent"
                                       for m in (FLASH[0], FLASH[0], FLASH[1], FLASH[1])])

    def test_auto_404_skips_immediately(self):
        self.api.automatic = FLASH
        self.conn.getresponse.side_effect = [response(404), response()]
        self.assertEqual(self.generate(), "OK")
        self.assertEqual(self.api.automatic[0], FLASH[1])
        self.sleep.assert_not_called()

    def test_auto_limits_retries(self):
        self.api.automatic = FLASH
        self.conn.getresponse.return_value = response(503)
        with self.assertRaisesRegex(GoogleError, "503"):
            self.generate()
        self.assertEqual(self.conn.request.call_count, 3)

    def test_quota_auth_and_long_retry_do_not_switch(self):
        self.api.automatic = FLASH
        for status in (400, 401, 403, 429, 503):
            with self.subTest(status=status):
                self.conn.reset_mock()
                self.conn.getresponse.return_value = response(status, retry="60" if status == 503 else None)
                with self.assertRaisesRegex(GoogleError, str(status)):
                    self.generate()
                self.assertEqual(self.conn.request.call_count, 1)
                self.sleep.assert_not_called()

    def test_catalogue_retries_and_filters(self):
        row = {"name": "models/" + FLASH[1], "supportedGenerationMethods": ["generateContent"]}
        self.conn.getresponse.side_effect = [
            response(503, retry="3"),
            response(payload={"models": [row, {"name": "models/other"}], "nextPageToken": "a+b"}),
            response(payload={"models": [row]})]
        self.assertEqual(self.api.models("key"), [FLASH[1]])
        self.sleep.assert_called_once_with(3)
        self.assertIn("pageToken=a%2Bb", self.paths()[-1])

    def test_report_never_echoes_credentials(self):
        key = "AQ." + "x" * 40
        self.assertTrue(privacy.sensitive(key))
        with self.assertRaises(ValueError):
            providers.model_id("gemini", key)
        self.conn.getresponse.return_value = response(403, {"error": {"message": "leaked key " + key}})
        report = {}
        with self.assertRaises(RuntimeError) as error:
            fournisseur.select(self.api, key, report, listed=FLASH)
        self.assertNotIn(key, repr(report) + str(error.exception))
        self.assertIn("divulguée", str(report))
        self.assertEqual(self.conn.request.call_count, 1)

    def test_ignore_thoughts_and_incomplete_answers(self):
        part = {"content": {"parts": [{"text": "thought", "thought": True}, {"text": "answer"}]}}
        self.assertEqual(self.api._text({"candidates": [part]}), "answer")
        with self.assertRaises(RuntimeError):
            self.api._text({"candidates": [dict(part, finishReason="MAX_TOKENS")]})


if __name__ == "__main__":
    unittest.main()
