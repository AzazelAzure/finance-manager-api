from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from finance.management.commands.create_ux_testuser import _month_starts
from finance.models import BalanceSnapshot, PaymentSource, Transaction


class MonthStartsTests(TestCase):
    def test_walks_calendar_months_without_skips_or_repeats(self):
        starts = _month_starts(date(2026, 12, 31), 36)
        self.assertEqual(len(starts), 36)
        self.assertEqual(starts[0], date(2024, 1, 1))
        self.assertEqual(starts[-1], date(2026, 12, 1))
        self.assertEqual(len(set(starts)), 36)

    def test_crosses_year_boundary_and_short_months(self):
        self.assertEqual(
            _month_starts(date(2026, 3, 30), 4),
            [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)],
        )


class CreateUxTestuserTests(TestCase):
    def _run(self, *args):
        out = StringIO()
        call_command("create_ux_testuser", "--confirm-not-prod", *args, stdout=out)
        return out.getvalue()

    def test_default_seeds_three_years(self):
        self._run()
        dates = list(Transaction.objects.values_list("date", flat=True))
        span_months = (max(dates).year - min(dates).year) * 12 + max(dates).month - min(dates).month
        self.assertGreaterEqual(span_months, 34)

    def test_months_option_limits_history(self):
        self._run("--months", "6")
        dates = list(Transaction.objects.values_list("date", flat=True))
        span_months = (max(dates).year - min(dates).year) * 12 + max(dates).month - min(dates).month
        self.assertLessEqual(span_months, 5)

    def test_rejects_non_positive_months(self):
        with self.assertRaises(CommandError):
            self._run("--months", "0")

    def test_transactions_and_spend_accounts_link_by_source_id(self):
        self._run("--months", "3")
        source_ids = set(PaymentSource.objects.exclude(source_id="").values_list("source_id", flat=True))
        self.assertTrue(source_ids)
        self.assertFalse(PaymentSource.objects.filter(source_id="").exclude(source="unknown").exists())
        self.assertTrue(set(Transaction.objects.values_list("source", flat=True)) <= source_ids)
        profile = User.objects.get(username="ux_demo").appprofile
        self.assertTrue(profile.spend_accounts)
        self.assertTrue(set(profile.spend_accounts) <= source_ids)

    def test_final_balances_match_intended_amounts_not_history_sum(self):
        self._run()
        balances = dict(PaymentSource.objects.exclude(source="unknown").values_list("source", "amount"))
        self.assertEqual(balances["Cash"], Decimal("5000.00"))
        self.assertEqual(balances["BDO Checking"], Decimal("45000.00"))
        self.assertTrue(all(amount >= 0 for amount in balances.values()))

    def test_seeds_balance_history_ending_at_current_balances(self):
        self._run("--months", "6")
        cash = PaymentSource.objects.get(source="Cash")
        last = BalanceSnapshot.objects.filter(source=cash.source_id).order_by("-snapshot_date").first()
        self.assertEqual(last.snapshot_date, date.today())
        self.assertEqual(last.closing_balance, cash.amount)
        first_tx = Transaction.objects.order_by("date").first().date
        self.assertTrue(BalanceSnapshot.objects.filter(source=cash.source_id, snapshot_date=first_tx).exists())

    def test_reset_replaces_balance_history(self):
        self._run("--months", "2")
        self._run("--months", "2", "--reset")
        live_ids = set(PaymentSource.objects.values_list("source_id", flat=True))
        self.assertTrue(BalanceSnapshot.objects.exists())
        self.assertTrue(set(BalanceSnapshot.objects.values_list("source", flat=True)) <= live_ids)
