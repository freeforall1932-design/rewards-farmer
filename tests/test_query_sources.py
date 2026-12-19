"""Hermetic tests for the trends query backends (no network).

QUERY_SOURCE=trends is the Docker default, and every feed in
query_sources.py promises to degrade to the next source instead of raising.
These drive that contract with canned bodies: the parsing, the fallback
order, and the malformed-response paths that would otherwise only show up
as junk searches in a container.

	python -m unittest discover -s tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import query_sources

TRENDS_FEED = """<?xml version="1.0"?>
<rss><channel>
<title>Daily Search Trends</title>
<item><title><![CDATA[Coffee Prices]]></title></item>
<item><title>Taylor Swift</title></item>
</channel></rss>
"""


def wikipedia_body(titles):
	return json.dumps({"mostread": {"articles": [
		{"titles": {"normalized": title}} for title in titles
	]}})


class Fetch(unittest.TestCase):
	def test_network_failure_returns_none_rather_than_raising(self):
		with mock.patch("urllib.request.urlopen", side_effect=URLError("down")):
			self.assertIsNone(query_sources._fetch("https://example.invalid"))

	def test_a_non_200_response_returns_none(self):
		import urllib.error
		response = urllib.error.HTTPError("https://x", 503, "busy", {}, None)
		with mock.patch("urllib.request.urlopen", side_effect=response):
			self.assertIsNone(query_sources._fetch("https://example.invalid"))


class TrendingQueries(unittest.TestCase):
	def test_channel_title_is_skipped_and_items_are_cleaned(self):
		with mock.patch.object(query_sources, "_fetch", return_value=TRENDS_FEED):
			self.assertEqual(
				query_sources.trending_queries(),
				["coffee prices", "taylor swift"],
			)

	def test_empty_body_is_no_queries(self):
		with mock.patch.object(query_sources, "_fetch", return_value=None):
			self.assertEqual(query_sources.trending_queries(), [])

	def test_non_xml_body_is_no_queries(self):
		with mock.patch.object(query_sources, "_fetch", return_value="<html>rate limited</html>"):
			self.assertEqual(query_sources.trending_queries(), [])


class WikipediaTopics(unittest.TestCase):
	def test_most_read_articles_come_back_cleaned_without_wikipedia_chrome(self):
		body = wikipedia_body([
			"Main Page", "Coffee", "Special:Search",
			"Wikipedia:About", "Portal:Current events", "  Spaced Topic  ",
		])
		with mock.patch.object(query_sources, "_fetch", return_value=body):
			self.assertEqual(query_sources.wikipedia_topics(), ["coffee", "spaced topic"])

	def test_a_json_array_body_degrades_instead_of_raising(self):
		# payload.get on a list raised AttributeError, which reached the
		# search task as a hard failure instead of an empty source.
		for body in ("[]", '"just a string"', "42"):
			with self.subTest(body=body), mock.patch.object(query_sources, "_fetch", return_value=body):
				self.assertEqual(query_sources.wikipedia_topics(), [])

	def test_nested_non_objects_degrade_instead_of_raising(self):
		bodies = (
			json.dumps({"mostread": "nope"}),
			json.dumps({"mostread": {"articles": "nope"}}),
			json.dumps({"mostread": {"articles": [1, None, {"titles": "nope"}]}}),
			json.dumps({"mostread": {"articles": [{"titles": {"normalized": 7}}]}}),
		)
		for body in bodies:
			with self.subTest(body=body), mock.patch.object(query_sources, "_fetch", return_value=body):
				self.assertEqual(query_sources.wikipedia_topics(), [])

	def test_invalid_json_and_empty_body_are_no_queries(self):
		for body in ("{not json", None):
			with self.subTest(body=body), mock.patch.object(query_sources, "_fetch", return_value=body):
				self.assertEqual(query_sources.wikipedia_topics(), [])


class Suggestions(unittest.TestCase):
	def test_opensearch_shape_is_cleaned(self):
		body = json.dumps(["seed", ["Coffee <b>prices</b>", "  ", ""]])
		with mock.patch.object(query_sources, "_fetch", return_value=body):
			self.assertEqual(query_sources.suggestions("seed"), ["coffee prices"])

	def test_non_string_entries_are_dropped_not_raised_on(self):
		body = json.dumps(["seed", [1, None, "kept"]])
		with mock.patch.object(query_sources, "_fetch", return_value=body):
			self.assertEqual(query_sources.suggestions("seed"), ["kept"])

	def test_wrong_shapes_and_bad_json_are_empty(self):
		for body in ("[]", '"str"', json.dumps({"seed": []}), json.dumps(["seed", "not a list"]), "{bad"):
			with self.subTest(body=body), mock.patch.object(query_sources, "_fetch", return_value=body):
				self.assertEqual(query_sources.suggestions("seed"), [])

	def test_blank_seed_never_fetches(self):
		with mock.patch.object(query_sources, "_fetch") as fetch:
			self.assertEqual(query_sources.suggestions("   "), [])
			fetch.assert_not_called()


class WordlistQueries(unittest.TestCase):
	def test_short_lines_are_filtered_and_lowercase(self):
		with tempfile.TemporaryDirectory() as folder:
			(Path(folder) / "nouns.txt").write_text("Cat\nab\nElephant\n  Dog  \n", encoding="utf-8")
			with mock.patch.object(query_sources, "REPO_ROOT", folder):
				# random.sample picks a random order; compare as a set.
				self.assertEqual(set(query_sources.wordlist_queries(10)), {"cat", "elephant", "dog"})

	def test_count_is_capped_at_the_wordlist_size(self):
		with tempfile.TemporaryDirectory() as folder:
			(Path(folder) / "nouns.txt").write_text("alpha\nbeta\n", encoding="utf-8")
			with mock.patch.object(query_sources, "REPO_ROOT", folder):
				self.assertEqual(sorted(query_sources.wordlist_queries(5)), ["alpha", "beta"])

	def test_missing_wordlist_is_empty_not_an_error(self):
		with tempfile.TemporaryDirectory() as folder, mock.patch.object(query_sources, "REPO_ROOT", folder):
			self.assertEqual(query_sources.wordlist_queries(3), [])


class Clean(unittest.TestCase):
	def test_markup_punctuation_and_case_are_stripped(self):
		self.assertEqual(query_sources._clean("<b>Coffee</b>, prices!"), "coffee prices")

	def test_whitespace_collapse(self):
		self.assertEqual(query_sources._clean("  too\t much \n space  "), "too much space")


class QueryFromTaskDescription(unittest.TestCase):
	def test_instruction_words_are_trimmed_and_a_suggestion_is_preferred(self):
		with mock.patch.object(query_sources, "suggestions", return_value=["compare checking accounts rates"]):
			self.assertEqual(
				query_sources.query_from_task_description("Search on Bing to compare checking accounts"),
				"compare checking accounts rates",
			)

	def test_the_trimmed_seed_is_used_when_no_suggestion_arrives(self):
		with mock.patch.object(query_sources, "suggestions", return_value=[]):
			self.assertEqual(
				query_sources.query_from_task_description("Search on Bing to compare checking accounts"),
				"compare checking accounts",
			)

	def test_an_all_instruction_description_is_none(self):
		# Every word of this description is in INSTRUCTION_WORDS, so there is
		# no seed worth expanding and suggestions must not be consulted.
		with mock.patch.object(query_sources, "suggestions") as suggestions:
			self.assertIsNone(query_sources.query_from_task_description("Search on Bing for more"))
			suggestions.assert_not_called()


class RelatedQueries(unittest.TestCase):
	def test_reaching_the_count_stops_before_the_later_sources(self):
		# Candidates of 2 characters or fewer are dropped (len > 2), which is
		# why the trending entries here are words rather than "t1".
		with mock.patch.object(query_sources, "suggestions", return_value=["seed query"]), \
				mock.patch.object(query_sources, "trending_queries", return_value=["trend one", "trend two"]), \
				mock.patch.object(query_sources, "wikipedia_topics") as wiki:
			self.assertEqual(
				query_sources.related_queries(2, seed="seed"),
				["seed query", "trend one"],
			)
			wiki.assert_not_called()

	def test_trends_and_wikipedia_then_expansion_fill_the_count(self):
		with mock.patch.object(query_sources, "trending_queries", return_value=[]), \
				mock.patch.object(query_sources, "wikipedia_topics", return_value=["topic one"]), \
				mock.patch.object(query_sources, "suggestions", return_value=["sub a", "sub b"]):
			self.assertEqual(
				query_sources.related_queries(2),
				["topic one", "sub a"],
			)

	def test_duplicates_and_tiny_candidates_are_dropped(self):
		with mock.patch.object(query_sources, "trending_queries", return_value=["same", "ab", "same", "other"]), \
				mock.patch.object(query_sources, "wikipedia_topics", return_value=["other", "long enough"]), \
				mock.patch.object(query_sources, "suggestions") as suggestions:
			self.assertEqual(
				query_sources.related_queries(3),
				["same", "other", "long enough"],
			)
			suggestions.assert_not_called()

	def test_every_source_unreachable_returns_empty_rather_than_junk(self):
		with mock.patch.object(query_sources, "suggestions", return_value=[]), \
				mock.patch.object(query_sources, "trending_queries", return_value=[]), \
				mock.patch.object(query_sources, "wikipedia_topics", return_value=[]):
			self.assertEqual(query_sources.related_queries(5), [])


if __name__ == "__main__":
	unittest.main()
