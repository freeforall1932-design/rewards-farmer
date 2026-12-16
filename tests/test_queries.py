"""Which query backend runs, and what happens when it comes back empty.

queries.py is the switch between the LLM and trends backends, including the
fallbacks that keep a run alive when neither is usable. Every network call
is patched at the query_sources / llm_utils boundary.

	python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import llm_utils
import queries
import query_sources


class SelectedSource(unittest.TestCase):
	def test_unset_is_the_llm_default(self):
		# patch.dict snapshots os.environ, so the pop is undone on exit.
		with mock.patch.dict("os.environ") as env:
			env.pop(queries.ENV_VAR, None)
			self.assertEqual(queries.selected_source(), queries.LLM)

	def test_case_and_whitespace_are_normalised(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "  TRENDS "}):
			self.assertEqual(queries.selected_source(), queries.TRENDS)

	def test_an_unknown_value_falls_back_to_the_default(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "banana"}):
			self.assertEqual(queries.selected_source(), queries.LLM)


class SearchQueryForTask(unittest.TestCase):
	def test_trends_backend_result_is_returned_as_is(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "trends"}), \
				mock.patch.object(query_sources, "query_from_task_description", return_value="coffee prices") as backend:
			self.assertEqual(queries.search_query_for_task("Search on Bing for coffee prices"), "coffee prices")
			backend.assert_called_once()

	def test_trends_backend_with_nothing_useful_falls_back_to_the_description(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "trends"}), \
				mock.patch.object(query_sources, "query_from_task_description", return_value=None):
			self.assertEqual(
				queries.search_query_for_task("SEARCH ON BING FOR MORE"),
				"search on bing for more",
			)

	def test_llm_backend_is_used_when_selected(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "llm"}), \
				mock.patch.object(llm_utils, "get_search_query_from_task_description", return_value="llm query") as backend:
			self.assertEqual(queries.search_query_for_task("anything"), "llm query")
			backend.assert_called_once_with("anything")


class RelatedQueries(unittest.TestCase):
	def test_trends_backend_result_is_returned(self):
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "trends"}), \
				mock.patch.object(query_sources, "related_queries", return_value=["a query", "b query"]) as backend:
			self.assertEqual(list(queries.related_queries(2)), ["a query", "b query"])
			backend.assert_called_once_with(2)

	def test_trends_backend_empty_falls_back_to_the_wordlist(self):
		# The documented contract: every feed unreachable still searches
		# rather than failing the run.
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "trends"}), \
				mock.patch.object(query_sources, "related_queries", return_value=[]), \
				mock.patch.object(query_sources, "wordlist_queries", return_value=["fallback noun"]) as wordlist:
			self.assertEqual(list(queries.related_queries(3)), ["fallback noun"])
			wordlist.assert_called_once_with(3)

	def test_llm_backend_is_handed_a_seed_word_and_the_count(self):
		generated = iter(["llm one", "llm two"])
		with mock.patch.dict("os.environ", {queries.ENV_VAR: "llm"}), \
				mock.patch.object(llm_utils, "get_random_noun", return_value="whale") as noun, \
				mock.patch.object(llm_utils, "get_related_search_queries", return_value=generated) as related:
			self.assertEqual(list(queries.related_queries(2)), ["llm one", "llm two"])
			noun.assert_called_once_with()
			related.assert_called_once_with("whale", num_queries=2)


if __name__ == "__main__":
	unittest.main()
