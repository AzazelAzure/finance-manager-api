from datetime import date
from decimal import ROUND_UP, Decimal

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.logic.source_linkage import load_source_maps, resolve_id_to_name
from finance.services import goal_services

CYCLES_PER_YEAR = {
    "weekly": 52,
    "biweekly": 26,
    "semimonthly": 24,
    "monthly": 12,
}


def compute_per_cycle_required(goal, profile) -> Decimal:
    remaining = max(goal.target_amount - goal.current_amount, Decimal("0"))
    if remaining == 0:
        return Decimal("0")
    today = date.today()
    days_remaining = (goal.target_date - today).days
    if days_remaining <= 0:
        return remaining
    freq = profile.pay_cycle_frequency or "monthly"
    days_per_cycle = round(365 / CYCLES_PER_YEAR.get(freq, 12))
    periods = max(days_remaining // days_per_cycle, 1)
    # Round up so a positive remaining never reports 0.00 per cycle (under-saving guidance).
    return (remaining / periods).quantize(Decimal("0.01"), rounding=ROUND_UP)


def _goal_payload(goal, profile) -> dict:
    maps = load_source_maps(str(profile.user_id))
    source_name = resolve_id_to_name(goal.source, maps) if goal.source else None
    return {
        "id": goal.id,
        "name": goal.name,
        "target_amount": str(goal.target_amount),
        "current_amount": str(goal.current_amount),
        "currency": goal.currency,
        "target_date": goal.target_date.isoformat(),
        "source": source_name,
        "per_cycle_required": str(compute_per_cycle_required(goal, profile)),
    }


class SavingsGoalListCreateView(APIView):
    def get(self, request):
        profile = request.user.appprofile
        goals = goal_services.goal_list(profile)
        return Response(
            [_goal_payload(goal, profile) for goal in goals],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        profile = request.user.appprofile
        data = request.data
        missing = [field for field in ("name", "target_amount", "target_date") if field not in data]
        if missing:
            return Response(
                {"detail": f"Missing required field(s): {', '.join(missing)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            goal = goal_services.goal_create(profile, data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_goal_payload(goal, profile), status=status.HTTP_201_CREATED)


class SavingsGoalDetailView(APIView):
    def get(self, request, pk: int):
        profile = request.user.appprofile
        goal = goal_services.goal_get(profile, pk)
        if goal is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(_goal_payload(goal, profile), status=status.HTTP_200_OK)

    def patch(self, request, pk: int):
        profile = request.user.appprofile
        goal = goal_services.goal_get(profile, pk)
        if goal is None:
            return Response(status=status.HTTP_404_NOT_FOUND)

        data = request.data
        if not any(field in data for field in goal_services.GOAL_UPDATABLE_FIELDS):
            return Response(
                {"detail": "No updatable fields provided"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            goal = goal_services.goal_update(goal, profile, data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(_goal_payload(goal, profile), status=status.HTTP_200_OK)

    def delete(self, request, pk: int):
        profile = request.user.appprofile
        goal = goal_services.goal_get(profile, pk)
        if goal is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        goal_services.goal_delete(goal)
        return Response(status=status.HTTP_204_NO_CONTENT)
