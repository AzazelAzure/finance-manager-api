"""
This module handles all user-related functionality for the finance manager application.

Attributes:
    user_update_spend_accounts: Updates the spend accounts for a user.
    user_get_spend_accounts: Retrieves the spend accounts for a user.
    user_update_base_currency: Updates the base currency for a user.
    user_get_base_currency: Retrieves the base currency for a user.
    user_get_totals: Retrieves the totals for a user.
    account_create: Creates a login account and records ToS acceptance.
    account_change_password: Sets a new password for a login account.
    account_delete: Deletes a login account.
"""
# TODO: Update logging


from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Sum
from loguru import logger
from rest_framework.exceptions import ValidationError

import finance.logic.validators as validator
from finance.api_tools.query_utils import apply_transaction_filters
from finance.api_tools.tos import record_tos_acceptance
from finance.logic.fincalc import Calculator
from finance.logic.source_linkage import (
    ids_to_names,
    load_source_maps,
    resolve_name_to_id,
    resolve_transactions_for_api,
)
from finance.logic.updaters import Updater
from finance.models import (
    AppProfile,
    FinancialSnapshot,
    PaymentSource,
    Transaction,
)

# Kwargs injected by decorators (not query filters)
_TOTALS_FILTER_IGNORE_KEYS = frozenset({"profile"})

@transaction.atomic
@validator.UserValidator
def user_update(uid: str, data: dict, *args, **kwargs):
    """
    Updates the spend accounts for a user.
    Raises a ValidationError if any of the sources do not exist.
    
    Merge rule for lists (e.g. `completed_tours`, `spend_accounts`):
    - Replaces the existing array with the provided array. Unioning must be handled by the client.
    
    :param uid: The user id.
    :type uid: str
    :param data: The data for the spend accounts.
    :type data: list
    :returns: {'spend_accounts': [list], 'message': "Spend accounts updated successfully"}
    :rtype: dict
    """
    logger.debug(f'Updating {uid}')
    profile = kwargs.get('profile')
    sources = kwargs.get('sources') or list(PaymentSource.objects.for_user(uid))
    if data.get('spend_accounts'):
        profile.spend_accounts = data['spend_accounts']
    if data.get('base_currency'):
        profile.base_currency = data['base_currency'].upper()
    if data.get("timezone") is not None:
        # IANA IDs are case-sensitive (e.g. Asia/Manila); never apply .upper() like currency codes.
        profile.timezone = str(data["timezone"]).strip()
    if data.get('start_week') is not None:
        profile.start_of_week = data['start_week']
    if data.get('completed_tours') is not None:
        if isinstance(data['completed_tours'], list):
            profile.completed_tours = data['completed_tours']
    if data.get("sts_window_mode") is not None:
        profile.sts_window_mode = data["sts_window_mode"]
    if "pay_cycle_frequency" in data:
        profile.pay_cycle_frequency = data.get("pay_cycle_frequency")
    if "pay_cycle_anchor_date" in data:
        profile.pay_cycle_anchor_date = data.get("pay_cycle_anchor_date")
    if profile.sts_window_mode == AppProfile.StsWindowMode.PAY_CYCLE:
        if not profile.pay_cycle_frequency or not profile.pay_cycle_anchor_date:
            raise ValidationError(
                "pay_cycle_frequency and pay_cycle_anchor_date are required when sts_window_mode is pay_cycle"
            )
    elif profile.sts_window_mode == AppProfile.StsWindowMode.CALENDAR_MONTH:
        profile.pay_cycle_frequency = None
        profile.pay_cycle_anchor_date = None
    profile.save()
    update = Updater(profile=profile, sources=sources)
    snapshot = update.user_handler()
    return {'message': "User updated successfully", 'snapshot': snapshot}

        
@validator.UserValidator
def user_get_info(uid: str, *args, **kwargs):
    """
    Retrieves the spend accounts and base currency for a user.
    
    :param uid: The user id.
    :type uid: str
    :returns: {'spend_accounts': list, 'base_currency': str}
    :rtype: dict
    """
    logger.debug(f"Getting spend accounts and base currency for {uid}")
    profile = kwargs.get('profile')
    spend_accounts = profile.spend_accounts or []
    maps = load_source_maps(uid)
    spend_display = ids_to_names(spend_accounts, maps) if spend_accounts else []
    return {
        'spend_accounts': spend_display,
        'base_currency': profile.base_currency,
        'timezone': profile.timezone,
        'start_of_week': profile.start_of_week,
        'completed_tours': profile.completed_tours,
        'sts_window_mode': profile.sts_window_mode,
        'pay_cycle_frequency': profile.pay_cycle_frequency,
        'pay_cycle_anchor_date': profile.pay_cycle_anchor_date,
        'feature_requests_enabled': getattr(settings, "BETA_FEATURE_REQUESTS_ENABLED", False),
        }


# Data Getterss
@validator.UserValidator
def user_get_totals(uid, *args, **kwargs):
    """
    Retrieves the totals for a user.  Acts as a basic dashboard retrieval for relevant data.
    
    :param uid: The user id.
    :type uid: str
    :returns: {'Snapshot': queryset, 'transactions for month': queryset, 'total expenses for month': decimal, 'total income for month': decimal, 'total transfer out for month': decimal, 'total transfer in for month': decimal}
    :rtype: dict
    """
    logger.debug(f"Getting all totals for {uid}")
    
    # Apply standard transaction filters to support dynamic dashboard charts
    queryset = Transaction.objects.for_user(uid)
    filter_kwargs = {k: v for k, v in kwargs.items() if k not in _TOTALS_FILTER_IGNORE_KEYS}
    if filter_kwargs.get("source"):
        maps = load_source_maps(uid)
        source_id = resolve_name_to_id(str(filter_kwargs["source"]).lower(), maps)
        if source_id:
            filter_kwargs["source"] = source_id
    queryset = apply_transaction_filters(queryset, **filter_kwargs)
    queryset = queryset.order_by('-date', '-tx_id')
    fc = Calculator(profile=kwargs.get('profile'))
    transfer_out_month = fc.calc_queryset(queryset.get_by_tx_type('XFER_OUT'))
    transfer_in_month = fc.calc_queryset(queryset.get_by_tx_type('XFER_IN'))
    leaks_for_month = abs(Decimal(transfer_out_month) + Decimal(transfer_in_month)).quantize(Decimal("0.01"))
    snapshot = FinancialSnapshot.objects.for_user(uid).first()
    if snapshot is not None:
        # Keep snapshot payload aligned with dashboard month rollups.
        snapshot.total_leaks = leaks_for_month
    flow_rows = (
        queryset.values("date", "tx_type", "currency")
        .annotate(total=Sum("amount"))
        .order_by("date")
    )
    by_day: dict[str, dict[str, Decimal]] = {}
    for row in flow_rows:
        day_key = str(row["date"])
        bucket = by_day.setdefault(
            day_key,
            {"incoming": Decimal("0.00"), "outgoing": Decimal("0.00"), "leaks": Decimal("0.00")},
        )
        amount = Decimal(fc._calc_totals(row["currency"], fc.base_currency, row["total"]))
        tx_type = row["tx_type"]
        if tx_type == "INCOME":
            bucket["incoming"] += abs(amount)
        elif tx_type == "EXPENSE":
            bucket["outgoing"] += abs(amount)
        elif tx_type in ("XFER_OUT", "XFER_IN"):
            bucket["leaks"] += amount
    flow_series = [
        {
            "label": day,
            "incoming": values["incoming"].quantize(Decimal("0.01")),
            "outgoing": values["outgoing"].quantize(Decimal("0.01")),
            "leaks": abs(values["leaks"]).quantize(Decimal("0.01")),
        }
        for day, values in sorted(by_day.items())
    ]
    
    # Category Breakdown
    category_rows = (
        queryset.filter(tx_type='EXPENSE')
        .values("category", "currency")
        .annotate(total=Sum("amount"))
    )
    cat_totals: dict[str, Decimal] = {}
    for row in category_rows:
        cat_name = str(row["category"] or "Uncategorized").strip()
        if not cat_name:
            cat_name = "Uncategorized"
        amount = Decimal(fc._calc_totals(row["currency"], fc.base_currency, row["total"]))
        
        if cat_name in cat_totals:
            cat_totals[cat_name] += abs(amount)
        else:
            cat_totals[cat_name] = abs(amount)
            
    # Format for Recharts: list of {"name": "Category", "value": 100.00}
    expense_by_category = [
        {"name": k, "value": float(v.quantize(Decimal("0.01")))} 
        for k, v in sorted(cat_totals.items(), key=lambda item: item[1], reverse=True)
    ]

    daily_spend = [{"date": p["label"], "amount": p["outgoing"]} for p in flow_series if p["outgoing"] > 0]
    daily_income = [{"date": p["label"], "amount": p["incoming"]} for p in flow_series if p["incoming"] > 0]

    # Source Balances (Live account status)
    sources = PaymentSource.objects.for_user(uid)
    source_balances = [
        {
            "source": s.source,
            "acc_type": s.acc_type,
            "amount": str(s.amount.quantize(Decimal("0.01"))),
            "currency": s.currency
        }
        for s in sources
    ]

    # Queryset-dependent totals must run before hydrate (aggregations use stored source_id).
    total_expenses_for_month = fc.calc_queryset(queryset.get_by_tx_type('EXPENSE'))
    total_income_for_month = fc.calc_queryset(queryset.get_by_tx_type('INCOME'))

    # API boundary: expose payment-source display names (parity with get_transactions).
    tx_list = list(queryset)
    maps = load_source_maps(uid)
    resolve_transactions_for_api(tx_list, maps)

    return {
        'snapshot': snapshot,
        'transactions_for_month': tx_list,
        'flow_series': flow_series,
        'expense_by_category': expense_by_category,
        'source_balances': source_balances,
        'daily_spend': daily_spend,
        'daily_income': daily_income,
        'total_expenses_for_month': total_expenses_for_month,
        'total_income_for_month': total_income_for_month,
        'total_transfer_out_for_month': transfer_out_month,
        'total_transfer_in_for_month': transfer_in_month,
        'total_leaks_for_month': leaks_for_month,
    }


# --- Login account operations (django.contrib.auth User) ---

class AccountConflictError(Exception):
    """Raised when a new account's username or email is already in use."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


_EMAIL_TAKEN = "This email is already registered. Sign in instead."


def account_create(username: str, email: str, password: str, tos_version):
    """Create a login account and record its ToS acceptance atomically.

    ``username`` and ``email`` are normalized here (stripped; email lowercased).
    Raises ``AccountConflictError`` when either is already in use.
    """
    User = get_user_model()
    username = username.strip()
    email = email.strip().lower()
    if User.objects.filter(username__iexact=username).exists():
        raise AccountConflictError("username", "This username is already taken.")
    if User.objects.filter(email__iexact=email).exists():
        raise AccountConflictError("user_email", _EMAIL_TAKEN)
    try:
        with transaction.atomic():
            user = User.objects.create_user(username=username, email=email, password=password)
            record_tos_acceptance(user.appprofile, tos_version)
    except IntegrityError as exc:
        raise AccountConflictError("user_email", _EMAIL_TAKEN) from exc
    return user


def account_change_password(user, new_password: str) -> None:
    """Set and save a new password for ``user``."""
    user.set_password(new_password)
    user.save()


def account_delete(user) -> None:
    """Permanently delete ``user`` and everything that cascades from it."""
    user.delete()
