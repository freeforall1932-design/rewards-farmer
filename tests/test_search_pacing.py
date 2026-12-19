"""Search pacing defaults and the unusual-activity stop (C3).

The pacing replaced a fixed 5.5-7.5s gap with a jittered 20-40s default,
and a challenge page now stops the search task with its own [STOP] outcome
instead of pushing through it. Everything here is hermetic: no network, no
browser, sleeps patched where they would slow the suite.

	python -m unittest discover -s tests
"""

import logging
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fakes import FakeDriver, FakeElement
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from test_task_outcomes import make_tasks

import element_selectors
import rewards_tasks
import run_record

PACING_KEYS = ("SEARCH_INTERVAL_MIN", "SEARCH_INTERVAL_MAX", "SEARCH_ROUND_COOLDOWN_SECONDS")


class SearchInterval(unittest.TestCase):
	def env(self, **values):
		"""Set exactly these pacing variables; the rest are absent."""
		patcher = mock.patch.dict(os.environ, values)
		patcher.start()
		self.addCleanup(patcher.stop)
		for key in PACING_KEYS:
			if key not in values:
				os.environ.pop(key, None)

	def capture(self, **values):
		self.env(**values)
		with mock.patch.object(rewards_tasks.random, "uniform", side_effect=lambda low, high: (low, high)) as uniform:
			interval = rewards_tasks.search_interval()
		uniform.assert_called_once()
		return interval

	def test_recommended_defaults_are_20_to_40_seconds(self):
		self.assertEqual(self.capture(), (20.0, 40.0))

	def test_env_overrides_the_bounds(self):
		self.assertEqual(
			self.capture(SEARCH_INTERVAL_MIN="45", SEARCH_INTERVAL_MAX="60"),
			(45.0, 60.0),
		)

	def test_a_max_below_the_min_is_swapped_not_rejected(self):
		self.assertEqual(
			self.capture(SEARCH_INTERVAL_MIN="40", SEARCH_INTERVAL_MAX="10"),
			(10.0, 40.0),
		)

	def test_sub_second_values_are_raised_to_one_second(self):
		self.assertEqual(
			self.capture(SEARCH_INTERVAL_MIN="0", SEARCH_INTERVAL_MAX="0.5"),
			(1.0, 1.0),
		)

	def test_unusable_values_warn_and_fall_back(self):
		for bad in ("soon", "-5", "inf", "nan"):
			with self.subTest(value=bad), \
					self.assertLogs(rewards_tasks.logger, level=logging.WARNING) as captured:
				interval = self.capture(SEARCH_INTERVAL_MIN=bad)

			self.assertEqual(interval, (20.0, 40.0))
			self.assertIn("SEARCH_INTERVAL_MIN", captured.output[0])

	def test_the_default_range_is_actually_used(self):
		self.env()
		with mock.patch.object(rewards_tasks.random, "uniform", wraps=rewards_tasks.random.uniform) as uniform:
			interval = rewards_tasks.search_interval()

		low, high = uniform.call_args.args
		self.assertEqual((low, high), (20.0, 40.0))
		self.assertTrue(low <= interval <= high)


class RiskIndicator(unittest.TestCase):
	IFRAME_SELECTOR = 'iframe[src*="captcha"], iframe[src*="recaptcha"], iframe[src*="challenge"]'

	def elements(self, driver):
		return element_selectors.ElementSelectionUtils(driver)

	def driver_with(self, *, body=None, iframe=False, url="https://www.bing.com/search?q=coffee"):
		children = {}
		if body is not None:
			children[(By.TAG_NAME, "body")] = [FakeElement(text=body)]
		if iframe:
			children[(By.CSS_SELECTOR, self.IFRAME_SELECTOR)] = [
				FakeElement(attributes={"src": "https://www.google.com/recaptcha/x"})
			]
		driver = FakeDriver(children=children)
		driver.current_url = url
		return driver

	def test_a_distinctive_phrase_in_the_page_is_an_indicator(self):
		elements = self.elements(self.driver_with(body="We've detected unusual activity on this account"))
		self.assertEqual(elements.unusual_activity_warning(), "unusual activity")

	def test_a_clean_page_is_not_an_indicator(self):
		elements = self.elements(self.driver_with(body="Coffee prices - search results"))
		self.assertIsNone(elements.unusual_activity_warning())

	def test_a_missing_body_is_not_an_indicator(self):
		# Every lookup failure has to read as "no indicator": an exception
		# here would be reported as a search failure.
		elements = self.elements(FakeDriver())
		self.assertIsNone(elements.unusual_activity_warning())

	def test_a_captcha_iframe_is_an_indicator(self):
		elements = self.elements(self.driver_with(body="", iframe=True))
		self.assertEqual(elements.unusual_activity_warning(), "captcha iframe")

	def test_a_challenge_path_is_an_indicator_but_the_query_string_is_not(self):
		bot = self.elements(self.driver_with(url="https://www.bing.com/challenge?x=1"))
		self.assertIn("challenge", bot.unusual_activity_warning())

		# Searching for the word must not read as hitting it.
		searching = self.elements(self.driver_with(url="https://www.bing.com/search?q=captcha+challenge"))
		self.assertIsNone(searching.unusual_activity_warning())


class Input(FakeElement):
	def __init__(self):
		super().__init__()
		self.selected = False

	def send_keys(self, *keys):
		self.selected = keys == (Keys.CONTROL, "a", Keys.NULL)


def search_tasks(body=None):
	"""A RewardsTaskUtils wired for run_search_batch against a fake page."""
	field = Input()
	body = body if body is not None else FakeElement(text="clean results")
	driver = FakeDriver(children={
		(By.ID, "sb_form_q"): [field],
		(By.TAG_NAME, "textarea"): [field],
		(By.TAG_NAME, "body"): [body],
	})
	driver.visited = []
	driver.get = driver.visited.append
	tasks = rewards_tasks.RewardsTaskUtils.__new__(rewards_tasks.RewardsTaskUtils)
	tasks.driver, tasks.elements = driver, element_selectors.ElementSelectionUtils(driver)
	tasks.tab_utils = types.SimpleNamespace(ensure_focus=lambda: None)
	tasks.keyboard = types.SimpleNamespace(send_keys=lambda value: None)
	tasks.dismiss_cookie_consent = lambda: None
	tasks.progress = None
	tasks.wait_for_element = lambda getter, timeout=10: getter()
	return tasks, body


class BatchStopsOnIndicator(unittest.TestCase):
	def run_batch(self, tasks):
		with mock.patch.object(rewards_tasks.queries, "related_queries", return_value=iter(["weather", "mountains"])), \
				mock.patch.object(rewards_tasks.time, "sleep", return_value=None):
			return tasks.run_search_batch(2)

	def test_a_banner_already_on_the_page_stops_before_the_first_search(self):
		tasks, _ = search_tasks(FakeElement(text="unusual activity detected"))
		with self.assertRaises(rewards_tasks.UnusualActivityDetected) as caught:
			self.run_batch(tasks)
		self.assertIn("unusual activity", str(caught.exception))

	def test_a_banner_appearing_mid_batch_stops_after_the_search_that_hit_it(self):
		tasks, body = search_tasks()
		original = tasks.keyboard.send_keys

		def type_and_trigger(value):
			original(value)
			body.text = "are you a robot? solve this puzzle"

		tasks.keyboard.send_keys = type_and_trigger

		with self.assertRaises(rewards_tasks.UnusualActivityDetected) as caught:
			self.run_batch(tasks)

		self.assertIn("are you a robot", str(caught.exception))

	def test_a_clean_batch_runs_untouched(self):
		tasks, _ = search_tasks()
		self.assertEqual(self.run_batch(tasks), 2)

	def test_a_clean_batch_sleeps_only_between_searches(self):
		# The pacing delay spaces queries apart; the last search has
		# nothing after it, so each round used to pay one extra 20-40 s
		# wait before the trip home. The risk check still runs after
		# every search, the last one included.
		tasks, _ = search_tasks()
		with mock.patch.object(rewards_tasks.queries, "related_queries", return_value=iter(["first", "second", "third"])), \
				mock.patch.object(rewards_tasks.time, "sleep") as sleep, \
				mock.patch.object(tasks, "_raise_if_risk_indicator", wraps=tasks._raise_if_risk_indicator) as risk:
			sent = tasks.run_search_batch(3)

		self.assertEqual(sent, 3)
		# Three searches: two gaps between them, none after the last.
		self.assertEqual(sleep.call_count, 2)
		# Landing check plus one per search.
		self.assertEqual(risk.call_count, 4)


class StopOutcome(unittest.TestCase):
	def test_the_stop_is_reported_as_stop_not_fail_and_later_tasks_run(self):
		tasks = make_tasks()
		completed = []

		def ok(name):
			def step():
				completed.append(name)
			return step

		for _, _, method in rewards_tasks.TASKS:
			setattr(tasks, method, ok(method))

		def risk():
			tasks.progress = "sent 3 searches"
			raise rewards_tasks.UnusualActivityDetected("unusual activity")

		tasks.complete_required_searches = risk

		with self.assertLogs(rewards_tasks.logger, level=logging.INFO) as captured:
			tasks.complete_all_tasks()

		output = "\n".join(captured.output)
		self.assertIn(
			"[STOP] Required searches: sent 3 searches; unusual-activity indicator "
			"(unusual activity); stopped early to protect the account",
			output,
		)
		self.assertNotIn("[FAIL] Required searches", output)
		# The stop must not end the run: the tasks after it still report OK.
		self.assertIn("claim_bonus_points", completed)
		self.assertIn("[OK] Bonus points", output)


class RunRecordCounting(unittest.TestCase):
	def test_a_risk_stop_is_counted_separately_from_task_failures(self):
		with tempfile.TemporaryDirectory() as folder:
			recorder = run_record.open_run("test", [], {}, directory=folder)
			try:
				recorder.emit("task_end", task="searches", name="Required searches",
					outcome="risk_stop", detail="unusual activity", progress=None, duration_ms=1)
				recorder.emit("task_end", task="quests", name="Quests",
					outcome="fail", detail="boom", progress=None, duration_ms=1)

				self.assertEqual(recorder.stats["risk_stop"], 1)
				self.assertEqual(recorder.stats["task_fail"], 1)
			finally:
				run_record.close_run("ok", 0)


class RoundCooldown(unittest.TestCase):
	def test_a_second_round_waits_for_the_cooldown_but_the_last_does_not(self):
		tasks = make_tasks()
		points = iter([(0, 30), (10, 30), (30, 30)])

		tasks.read_search_points = lambda: next(points)
		tasks.run_search_batch = lambda count, already_sent=0: count

		sleeps = []
		with mock.patch.object(rewards_tasks.time, "sleep", side_effect=sleeps.append), \
				mock.patch.object(rewards_tasks, "_env_seconds", side_effect=lambda name, default: 7.0):
			tasks.complete_required_searches(max_rounds=3)

		# One cooldown between the two rounds that ran; none after the last.
		self.assertEqual(sleeps, [7.0])


if __name__ == "__main__":
	unittest.main()
