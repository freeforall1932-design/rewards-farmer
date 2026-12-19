"""The rewards-app User-Agent derives from the driver's real version (C7r).

The UA used to hardcode Chrome/Edg 151, which ages into a fingerprint
mismatch the moment Edge updates past it. Now the version comes from
``capabilities["browserVersion"]``, with the old constant as the fallback
for drivers that do not report one.

	python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rewards_tasks import FALLBACK_UA_VERSION, rewards_user_agent

# The exact string the hardcoded UA used to carry. Pinned so the fallback
# cannot drift: anything that used to match this UA still does.
LEGACY_UA = (
	"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
	"(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 "
	"Edg/151.0.0.0 MSRewards/Desktop/1.1.0"
)


class RewardsUserAgent(unittest.TestCase):
	def test_the_version_comes_from_the_drivers_own_report(self):
		ua = rewards_user_agent({"browserVersion": "152.0.1345.22"})

		# The Edg half carries the full version; the Chrome half only ever
		# claimed the major, as the hardcoded string did.
		self.assertIn("Edg/152.0.1345.22", ua)
		self.assertIn("Chrome/152.0.0.0", ua)
		self.assertIn("MSRewards/Desktop/1.1.0", ua)

	def test_the_fallback_is_the_legacy_string_exactly(self):
		self.assertEqual(rewards_user_agent({}), LEGACY_UA)
		self.assertEqual(rewards_user_agent(None), LEGACY_UA)
		self.assertEqual(rewards_user_agent({"browserVersion": ""}), LEGACY_UA)

	def test_a_version_that_is_not_a_version_falls_back(self):
		# The test fake reports "synthetic"; a UA claiming Chrome/synthetic
		# would be worse than claiming the old constant.
		self.assertEqual(rewards_user_agent({"browserVersion": "synthetic"}), LEGACY_UA)
		self.assertEqual(rewards_user_agent({"browserVersion": "edge beta"}), LEGACY_UA)

	def test_the_fallback_constant_is_the_version_the_string_claims(self):
		self.assertIn(f"Chrome/{FALLBACK_UA_VERSION}", LEGACY_UA)
		self.assertIn(f"Edg/{FALLBACK_UA_VERSION}", LEGACY_UA)


if __name__ == "__main__":
	unittest.main()
