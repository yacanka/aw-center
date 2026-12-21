from datetime import datetime, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from integrations.jira.client import ISO_time_to_string, JiraConnector


class JiraDisplayDateTests(SimpleTestCase):
    @patch('django.utils.timezone.now', return_value=datetime(2026, 12, 31, 21, tzinfo=timezone.utc))
    def test_relative_due_date_uses_istanbul_day_and_iso_dates_are_unchanged(self, _now):
        self.assertEqual(JiraConnector.format_due_date(0), '2027-01-01')
        self.assertEqual(JiraConnector.format_due_date(2), '2027-01-03')
        self.assertEqual(JiraConnector.format_due_date('2026-12-31'), '2026-12-31')

    def test_source_updated_date_uses_istanbul_day(self):
        self.assertEqual(ISO_time_to_string('2026-10-13T22:05:06+00:00'), '14.10.2026')

    def test_naive_legacy_timestamp_keeps_its_calendar_date(self):
        self.assertEqual(ISO_time_to_string('2026-10-13 22:05:06.000'), '13.10.2026')
