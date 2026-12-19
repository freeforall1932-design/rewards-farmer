"""Signed-out profiles stop immediately, with their own exit code (C4).

A signed-out profile used to warn once and then fail every task in turn,
which a scheduler read as a broken run rather than as needing a login.
Now it stops before any task runs (and again before each task, in case the
session dies mid-run), reports [STOP] instead of [FAIL], and gives the run
exit code 4 with a `signed_out` result when nothing ran.

	python -m unittest discover -s tests
"""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_multi_account import RunLoopTestCase, accounts_for
from test_task_outcomes import make_tasks

import main
import rewards_tasks
import run_record


class SignOutLocation(unittest.TestCase):
	def test_sign_in_hosts_and_paths_are_recognised(self):
		self.assertEqual(
			rewards_tasks.signed_out_location("https://login.live.com/login?ru=x"),
			"login.live.com",
		)
		self.assertEqual(
			rewards_tasks.signed_out_location("https://account.microsoft.com/"),
			"account.microsoft.com",
		)
		self.assertEqual(
			rewards_tasks.signed_out_location("https://www.bing.com/en-US/signup"),
			"signup",
		)

	def test_a_search_for_the_word_signup_is_not_a_sign_in_wall(self):
		# The check stands before every task; a false positive would stop
		# a healthy run, so the query string must not count.
		self.assertIsNone(
			rewards_tasks.signed_out_location("https://www.bing.com/search?q=signup")
		)
		self.assertIsNone(
			rewards_tasks.signed_out_location("https://www.rewards.bing.com/?a=login.live.com")
		)

	def test_clean_empty_and_broken_urls_read_as_signed_in(self):
		self.assertIsNone(rewards_tasks.signed_out_location("https://www.rewards.bing.com/"))
		self.assertIsNone(rewards_tasks.signed_out_location(""))
		# urlsplit raises on some malformed URLs; that must not become a stop.
		self.assertIsNone(rewards_tasks.signed_out_location("https://[::1"))


class VerifySignedInState(unittest.TestCase):
	def utils(self, driver):
		tasks = rewards_tasks.RewardsTaskUtils.__new__(rewards_tasks.RewardsTaskUtils)
		tasks.driver = driver
		return tasks

	def test_a_login_url_stops_the_account_with_the_fix_in_the_message(self):
		tasks = self.utils(types.SimpleNamespace(current_url="https://login.live.com/login"))
		with mock.patch.object(rewards_tasks.time, "sleep"):
			with self.assertRaises(rewards_tasks.SignedOutError) as caught:
				tasks.verify_signed_in_state()

		self.assertIn("login.live.com", str(caught.exception))
		self.assertIn("sign in once", str(caught.exception))

	def test_a_signed_in_profile_passes(self):
		tasks = self.utils(types.SimpleNamespace(current_url="https://www.rewards.bing.com/"))
		with mock.patch.object(rewards_tasks.time, "sleep"):
			self.assertIsNone(tasks.verify_signed_in_state())

	def test_a_driver_that_cannot_answer_is_not_treated_as_signed_out(self):
		class Broken:
			@property
			def current_url(self):
				raise RuntimeError("browser gone")

		tasks = self.utils(Broken())
		with mock.patch.object(rewards_tasks.time, "sleep"):
			self.assertIsNone(tasks.verify_signed_in_state())


class AccountStop(unittest.TestCase):
	def test_the_guard_stops_before_the_first_task_runs(self):
		tasks = make_tasks()
		tasks.driver = types.SimpleNamespace(
			current_window_handle="main",
			current_url="https://login.live.com/",
		)
		calls = []
		for _, _, method in rewards_tasks.TASKS:
			setattr(tasks, method, lambda name=method: calls.append(name))

		with self.assertRaises(rewards_tasks.SignedOutError):
			tasks.complete_all_tasks()

		# Nothing ran: the stop is account-level, not a failed first task.
		self.assertEqual(calls, [])

	def test_a_task_that_raises_it_is_not_folded_into_the_task_report(self):
		tasks = make_tasks()

		def boom():
			raise rewards_tasks.SignedOutError("signed out mid-task")

		tasks.complete_bing_daily_set = boom
		calls = []
		for _, _, method in rewards_tasks.TASKS:
			if method != "complete_bing_daily_set":
				setattr(tasks, method, lambda name=method: calls.append(name))

		# Propagating at all proves the per-task handler did not swallow it
		# into a [FAIL]; stopping the loop proves nothing ran afterwards.
		with self.assertRaises(rewards_tasks.SignedOutError):
			tasks.complete_all_tasks()
		self.assertEqual(calls, [])

	def test_a_driver_without_a_url_reads_as_still_signed_in(self):
		# Fakes and dead browsers answer nowhere else about the session;
		# their own failures are reported separately.
		tasks = make_tasks()
		tasks.driver = types.SimpleNamespace(current_window_handle="main")
		self.assertIsNone(tasks._raise_if_signed_out())


class RunRecordCounting(unittest.TestCase):
	def test_a_signed_out_account_is_counted_separately_from_errors(self):
		with tempfile.TemporaryDirectory() as folder:
			recorder = run_record.open_run("test", [], {}, directory=folder)
			try:
				recorder.emit("account_end", account="a", started=False, ran_tasks=False,
					error_code="signed_out", detail="sign in once", duration_ms=1)
				recorder.emit("account_end", account="b", started=True, ran_tasks=True,
					error_code=None, detail=None, duration_ms=1)

				self.assertEqual(recorder.stats["signed_out"], 1)
				self.assertEqual(recorder.stats["account_error"], 0)
			finally:
				run_record.close_run("ok", 0)


class SignedOutExitCode(RunLoopTestCase):
	"""main() is shipped; only run_account is replaced, so the exit-code
	mapping and the run result are what is measured."""

	def _record(self, behaviour):
		real = main.run_account
		self.addCleanup(setattr, main, "run_account", real)

		def run_account(account):
			behaviour(account.name)
			return True

		main.run_account = run_account

	def run_end(self):
		runs = Path(self.temp.name) / "runs"
		files = sorted(runs.glob("*.jsonl"))
		self.assertEqual(len(files), 1)
		events = [json.loads(line) for line in files[0].read_text().splitlines()]
		return next(event for event in events if event["type"] == "run_end")

	def test_only_signed_out_accounts_exit_four(self):
		accounts_for("personal,spare")

		def signed_out(name):
			raise rewards_tasks.SignedOutError(f"{name} needs a sign-in")

		self._record(signed_out)

		self.assertEqual(main.main(), 4)
		self.assertEqual(self.run_end()["result"], "signed_out")

	def test_one_signed_out_among_running_accounts_is_partial_not_fatal(self):
		accounts_for("personal,spare")

		def signed_out_if_personal(name):
			if name == "personal":
				raise rewards_tasks.SignedOutError("personal needs a sign-in")

		self._record(signed_out_if_personal)

		self.assertEqual(main.main(), 0)
		self.assertEqual(self.run_end()["result"], "partial")


if __name__ == "__main__":
	unittest.main()
