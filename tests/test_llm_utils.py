"""Provider selection, retries and fallbacks of the LLM query client.

The LLM branch is the code default (QUERY_SOURCE=llm), and its whole job is
producing short strings to type into Bing. What matters here is that a
misconfigured or offline provider degrades to a usable query instead of
killing the search task: every network call is patched.

	python -m unittest discover -s tests
"""

import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import llm_utils

ENV_KEYS = (
	"LLM_PROVIDER", "LLM_REQUEST_TIMEOUT_SECONDS",
	"OPENROUTER_API_KEY", "OPENROUTER_BASE_URL", "OPENROUTER_MODEL",
	"OPENROUTER_HTTP_REFERER", "OPENROUTER_TITLE",
	"LOCAL_LLM_BASE_URL", "LOCAL_LLM_MODEL", "LOCAL_LLM_API_KEY",
	"OLLAMA_HOST",
)


@contextmanager
def llm_env(**values):
	"""Set exactly these LLM variables; everything else is absent."""
	with mock.patch.dict(os.environ, values):
		for key in ENV_KEYS:
			if key not in values:
				os.environ.pop(key, None)
		yield


class ProviderConfig(unittest.TestCase):
	def test_openrouter_defaults(self):
		with llm_env(LLM_PROVIDER="openrouter"):
			self.assertEqual(llm_utils._get_llm_base_url(), "https://openrouter.ai/api/v1")
			self.assertEqual(llm_utils._get_llm_model(), "openrouter/free")

	def test_openrouter_base_url_override_is_slash_trimmed(self):
		with llm_env(LLM_PROVIDER="openrouter", OPENROUTER_BASE_URL="https://proxy.example/v1/"):
			self.assertEqual(llm_utils._get_llm_base_url(), "https://proxy.example/v1")

	def test_local_prefers_the_explicit_base_url(self):
		with llm_env(LLM_PROVIDER="local", LOCAL_LLM_BASE_URL="http://gpu:11434/v1/", OLLAMA_HOST="ignored:1"):
			self.assertEqual(llm_utils._get_llm_base_url(), "http://gpu:11434/v1")

	def test_local_falls_back_to_ollama_host_with_a_scheme_added(self):
		with llm_env(LLM_PROVIDER="local", OLLAMA_HOST="localhost:11434"):
			self.assertEqual(llm_utils._get_llm_base_url(), "http://localhost:11434/v1")

	def test_local_ollama_host_already_has_a_scheme_and_is_trimmed(self):
		with llm_env(LLM_PROVIDER="local", OLLAMA_HOST="http://host.docker.internal:11434/"):
			self.assertEqual(llm_utils._get_llm_base_url(), "http://host.docker.internal:11434/v1")

	def test_local_model_defaults_and_override(self):
		with llm_env(LLM_PROVIDER="local"):
			self.assertEqual(llm_utils._get_llm_model(), "gemma4:cloud")
		with llm_env(LLM_PROVIDER="local", LOCAL_LLM_MODEL="llama3.2"):
			self.assertEqual(llm_utils._get_llm_model(), "llama3.2")

	def test_an_unsupported_provider_is_a_clear_error(self):
		for getter in (llm_utils._get_llm_base_url, llm_utils._get_llm_model):
			with self.subTest(getter=getter.__name__), llm_env(LLM_PROVIDER="banana"):
				self.assertRaises(ValueError, getter)


class Headers(unittest.TestCase):
	def test_openrouter_requires_a_key(self):
		with llm_env(LLM_PROVIDER="openrouter"):
			self.assertRaises(RuntimeError, llm_utils._get_llm_headers)

	def test_openrouter_sends_the_key_and_optional_attribution(self):
		with llm_env(
			LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-test",
			OPENROUTER_HTTP_REFERER="https://example.com", OPENROUTER_TITLE="rewards-farmer",
		):
			headers = llm_utils._get_llm_headers()
		self.assertEqual(headers["Authorization"], "Bearer sk-test")
		self.assertEqual(headers["HTTP-Referer"], "https://example.com")
		self.assertEqual(headers["X-Title"], "rewards-farmer")

	def test_openrouter_omits_blank_attribution(self):
		with llm_env(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-test", OPENROUTER_HTTP_REFERER=""):
			self.assertNotIn("HTTP-Referer", llm_utils._get_llm_headers())
			self.assertNotIn("X-Title", llm_utils._get_llm_headers())

	def test_local_sends_authority_only_when_a_key_is_configured(self):
		with llm_env(LLM_PROVIDER="local"):
			self.assertNotIn("Authorization", llm_utils._get_llm_headers())
		with llm_env(LLM_PROVIDER="local", LOCAL_LLM_API_KEY="secret"):
			self.assertEqual(llm_utils._get_llm_headers()["Authorization"], "Bearer secret")


class Response(unittest.TestCase):
	def test_post_is_openai_compatible_and_reads_the_choice(self):
		response = mock.Mock()
		response.json.return_value = {"choices": [{"message": {"content": "coffee prices"}}]}
		with llm_env(LLM_PROVIDER="local"), mock.patch.object(llm_utils.requests, "post", return_value=response) as post:
			self.assertEqual(llm_utils.get_llm_response([{"role": "user", "content": "x"}]), "coffee prices")
		url = post.call_args.args[0]
		self.assertEqual(url, "http://localhost:11434/v1/chat/completions")
		self.assertEqual(post.call_args.kwargs["timeout"], 60.0)

	def test_a_non_string_choice_is_an_error_not_a_crash_later(self):
		response = mock.Mock()
		response.json.return_value = {"choices": [{"message": {"content": 42}}]}
		with llm_env(LLM_PROVIDER="local"), mock.patch.object(llm_utils.requests, "post", return_value=response):
			self.assertRaises(RuntimeError, llm_utils.get_llm_response, [])

	def test_http_errors_propagate_to_the_fallback_callers(self):
		import requests
		response = mock.Mock()
		response.raise_for_status.side_effect = requests.HTTPError("503")
		with llm_env(LLM_PROVIDER="local"), mock.patch.object(llm_utils.requests, "post", return_value=response):
			self.assertRaises(requests.HTTPError, llm_utils.get_llm_response, [])


class EmptyRetries(unittest.TestCase):
	def test_blank_answers_are_retried_until_one_arrives(self):
		with mock.patch.object(llm_utils, "get_llm_response", side_effect=["", "   ", "ok"]) as get:
			self.assertEqual(llm_utils.get_nonempty_llm_response([]), "ok")
			self.assertEqual(get.call_count, 3)

	def test_persistent_blanks_raise_after_the_bounded_retry_count(self):
		with mock.patch.object(llm_utils, "get_llm_response", return_value="") as get:
			self.assertRaises(RuntimeError, llm_utils.get_nonempty_llm_response, [])
			self.assertEqual(get.call_count, llm_utils.MAX_EMPTY_RETRIES)


class TaskDescription(unittest.TestCase):
	def test_the_documented_lyrics_compat_shortcut_never_calls_the_model(self):
		with mock.patch.object(llm_utils, "get_nonempty_llm_response") as get:
			self.assertEqual(
				llm_utils.get_search_query_from_task_description("Find the lyrics of your favorite song"),
				"sweet caroline lyrics",
			)
			get.assert_not_called()

	def test_a_model_answer_is_lowercased(self):
		with mock.patch.object(llm_utils, "get_nonempty_llm_response", return_value="Vacation Flights"):
			self.assertEqual(
				llm_utils.get_search_query_from_task_description("Search for vacation flights"),
				"vacation flights",
			)

	def test_an_offline_model_falls_back_to_content_words(self):
		with mock.patch.object(llm_utils, "get_nonempty_llm_response", side_effect=RuntimeError("down")):
			self.assertEqual(
				llm_utils.get_search_query_from_task_description("Search on Bing for vacation flights"),
				"vacation flights",
			)

	def test_an_offline_model_with_no_content_words_falls_back_to_the_wordlist(self):
		with mock.patch.object(llm_utils, "get_nonempty_llm_response", side_effect=RuntimeError("down")), \
				mock.patch.object(llm_utils, "get_random_noun", return_value="whale"):
			self.assertEqual(llm_utils.get_search_query_from_task_description("go"), "whale search")


class RelatedSearchQueries(unittest.TestCase):
	def test_the_conversation_grows_between_queries_until_the_model_drops_out(self):
		seen_lengths = []

		def answer(messages):
			seen_lengths.append(len(messages))
			if len(seen_lengths) == 1:
				return "first query"
			if len(seen_lengths) == 2:
				return "second query"
			raise RuntimeError("model went away")

		with mock.patch.object(llm_utils, "get_nonempty_llm_response", side_effect=answer), \
				mock.patch.object(llm_utils, "get_random_noun", side_effect=["n1", "n2"]):
			queries = list(llm_utils.get_related_search_queries("seed", num_queries=3))

		self.assertEqual(queries, ["first query", "second query", "seed n1 n2"])
		# system+user, then +assistant+continuation, then +assistant+continuation.
		self.assertEqual(seen_lengths, [2, 4, 6])

	def test_a_model_that_never_works_yields_wordlist_pairs_for_every_query(self):
		with mock.patch.object(llm_utils, "get_nonempty_llm_response", side_effect=RuntimeError("down")), \
				mock.patch.object(llm_utils, "get_random_noun", side_effect=["n1", "n2", "n3", "n4"]):
			queries = list(llm_utils.get_related_search_queries("seed", num_queries=2))

		self.assertEqual(queries, ["seed n1 n2", "seed n3 n4"])


class RandomNoun(unittest.TestCase):
	def test_the_wordlist_is_loaded_and_usable(self):
		self.assertTrue(llm_utils.NOUNS)
		self.assertIn(llm_utils.get_random_noun(), llm_utils.NOUNS)


if __name__ == "__main__":
	unittest.main()
