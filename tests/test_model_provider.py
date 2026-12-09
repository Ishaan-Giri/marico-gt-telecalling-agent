"""Which hosted model reads turns, and what request it gets. No network: the request is captured."""
import json
import os
import unittest
from unittest import mock

from tradecall import model

CLEAR = {'SARVAM_API_KEY': '', 'GEMINI_API_KEY': '', 'TRADECALL_LLM': '', 'TRADECALL_MODEL': '',
         'GEMINI_MODEL': '', 'GEMINI_REASONING': ''}


def env(**values):
    return mock.patch.dict(os.environ, {**CLEAR, **values})


class Provider(unittest.TestCase):
    def test_no_key_means_no_model(self):
        with env():
            self.assertFalse(model.available())

    def test_sarvam_key_alone_picks_sarvam(self):
        with env(SARVAM_API_KEY='s'):
            self.assertEqual(model.provider(), 'sarvam')
            self.assertEqual(model.name(), 'sarvam-105b')
            self.assertTrue(model.available())

    def test_gemini_key_alone_picks_gemini(self):
        with env(GEMINI_API_KEY='g'):
            self.assertEqual(model.provider(), 'gemini')
            self.assertEqual(model.name(), 'gemini-2.5-flash')
            self.assertTrue(model.available())

    def test_both_keys_keep_sarvam_unless_gemini_is_chosen(self):
        with env(SARVAM_API_KEY='s', GEMINI_API_KEY='g'):
            self.assertEqual(model.provider(), 'sarvam')
        with env(SARVAM_API_KEY='s', GEMINI_API_KEY='g', TRADECALL_LLM='gemini'):
            self.assertEqual(model.provider(), 'gemini')

    def test_choosing_gemini_without_its_key_means_no_model(self):
        with env(SARVAM_API_KEY='s', TRADECALL_LLM='gemini'):
            self.assertFalse(model.available())

    def test_off_switch_wins(self):
        with env(GEMINI_API_KEY='g', TRADECALL_MODEL='off'):
            self.assertFalse(model.available())

    def test_gemini_request_uses_bearer_auth_and_thinking_off(self):
        sent = {}

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return json.dumps({'choices': [{'message': {'content': '{"action": "yes"}'}}]}).encode()

        def fake(request, timeout):
            sent['url'], sent['headers'], sent['body'] = request.full_url, dict(request.header_items()), json.loads(request.data)
            return Reply()

        with env(GEMINI_API_KEY='g'), mock.patch('urllib.request.urlopen', fake):
            self.assertEqual(model._ask(model.body('hi', 300), 3), '{"action": "yes"}')
        self.assertEqual(sent['url'], model.GEMINI_URL)
        self.assertEqual(sent['headers'].get('Authorization'), 'Bearer g')
        self.assertNotIn('Api-subscription-key', sent['headers'])
        self.assertEqual((sent['body']['reasoning_effort'], sent['body']['max_tokens']), ('none', 300))

    def test_gemini_thinking_models_get_room_for_thinking_tokens(self):
        with env(GEMINI_API_KEY='g', GEMINI_REASONING='low', GEMINI_MODEL='some-thinking-model'):
            request = model.body('hi', 300)
        self.assertEqual((request['model'], request['reasoning_effort']), ('some-thinking-model', 'low'))
        self.assertGreater(request['max_tokens'], 300)


if __name__ == '__main__':
    unittest.main()
