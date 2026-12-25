
import unittest
from datetime import datetime, timezone, timedelta

from official_alerts import classify, official_link


class OfficialAlertTests(unittest.TestCase):

    def setUp(self):
        self.now = datetime(
            2026, 12, 25, 12,
            tzinfo=timezone.utc
        )

        self.record = {
            "sender": "test-authority",
            "identifier": "synthetic-test",
            "effective": (
                self.now - timedelta(hours=1)
            ).isoformat(),
            "expires": (
                self.now + timedelta(hours=1)
            ).isoformat()
        }

    def test_validity_period(self):
        self.assertEqual(
            classify(self.record, set(), False, self.now),
            "Within stated validity period"
        )

    def test_expired(self):
        self.record["effective"] = (
            self.now - timedelta(hours=3)
        ).isoformat()

        self.record["expires"] = (
            self.now - timedelta(hours=1)
        ).isoformat()

        self.assertEqual(
            classify(self.record, set(), False, self.now),
            "Expired"
        )

    def test_cancelled(self):
        self.assertEqual(
            classify(
                self.record,
                {("test-authority", "synthetic-test")},
                False,
                self.now
            ),
            "Superseded or cancelled"
        )

    def test_partial_feed(self):
        self.assertEqual(
            classify(self.record, set(), True, self.now),
            "Current status unconfirmed"
        )

    def test_missing_expiry(self):
        self.record["expires"] = None

        self.assertEqual(
            classify(self.record, set(), False, self.now),
            "Validity unknown"
        )

    def test_untrusted_link(self):
        self.assertIsNone(
            official_link(
                "https://example.com/FetchXMLFile?identifier=123456"
            )
        )


if __name__ == "__main__":
    unittest.main()
