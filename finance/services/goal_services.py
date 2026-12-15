"""Savings goal service functions used by API views.

All reads and writes of ``SavingsGoal`` rows go through this module so the
views only handle HTTP concerns. Parsing errors are raised as ``ValueError``
with a client-facing message; views translate them to 400 responses.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from finance.logic.source_linkage import load_source_maps, resolve_name_to_id
from finance.models import SavingsGoal

GOAL_UPDATABLE_FIELDS = frozenset({"name", "target_amount", "target_date", "current_amount", "source"})


def _parse_decimal(value, field_name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"{field_name} must be a valid decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be a finite number")
    if parsed < 0:
        raise ValueError(f"{field_name} must not be negative")
    return parsed


def _parse_name(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("name must be a non-empty string")
    return value.strip()


def _parse_date(value, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a valid ISO date") from exc


def _resolve_source_id(profile, source_name):
    if source_name is None:
        return None
    uid = str(profile.user_id)
    maps = load_source_maps(uid)
    source_id = resolve_name_to_id(str(source_name).lower(), maps)
    if not source_id:
        raise ValueError("source not found for this user")
    return source_id


def goal_list(profile):
    """Return all savings goals owned by ``profile``."""
    return SavingsGoal.objects.filter(uid=profile)


def goal_get(profile, pk: int):
    """Return the goal ``pk`` owned by ``profile``, or ``None``."""
    try:
        return SavingsGoal.objects.get(pk=pk, uid=profile)
    except SavingsGoal.DoesNotExist:
        return None


def goal_create(profile, data) -> SavingsGoal:
    """Parse ``data`` and create a goal. Raises ``ValueError`` on bad input."""
    name = _parse_name(data["name"])
    target_amount = _parse_decimal(data["target_amount"], "target_amount")
    target_date = _parse_date(data["target_date"], "target_date")
    current_amount = _parse_decimal(data.get("current_amount", "0"), "current_amount")
    source = _resolve_source_id(profile, data.get("source")) if "source" in data else None

    currency = data.get("currency") or profile.base_currency
    return SavingsGoal.objects.create(
        uid=profile,
        name=name,
        target_amount=target_amount,
        currency=currency,
        target_date=target_date,
        current_amount=current_amount,
        source=source,
    )


def goal_update(goal, profile, data) -> SavingsGoal:
    """Apply the updatable fields in ``data`` to ``goal`` and save it.

    Every field is parsed before anything is assigned, so a bad value leaves
    the goal untouched. Raises ``ValueError`` on bad input.
    """
    changes = {}
    if "name" in data:
        changes["name"] = _parse_name(data["name"])
    if "target_amount" in data:
        changes["target_amount"] = _parse_decimal(data["target_amount"], "target_amount")
    if "target_date" in data:
        changes["target_date"] = _parse_date(data["target_date"], "target_date")
    if "current_amount" in data:
        changes["current_amount"] = _parse_decimal(data["current_amount"], "current_amount")
    if "source" in data:
        changes["source"] = _resolve_source_id(profile, data["source"])

    for field, value in changes.items():
        setattr(goal, field, value)
    goal.save()
    return goal


def goal_delete(goal) -> None:
    """Delete ``goal``."""
    goal.delete()
