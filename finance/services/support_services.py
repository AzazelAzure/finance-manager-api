"""Support ticket service functions used by the support API view.

Database writes for ``SupportTicket`` live here; the view keeps request
validation and the Celery notification dispatch.
"""

from finance.models import SupportTicket
from finance.services.support_incident import dump_bug_incident


def ticket_create(uid: str, validated_data: dict) -> SupportTicket:
    """Create a ticket for ``uid`` from serializer-validated data."""
    return SupportTicket.objects.create(uid=uid, **validated_data)


def ticket_attach_bug_incident(ticket: SupportTicket, user_id: str) -> str | None:
    """Dump the user's incident logs and store the resulting key on ``ticket``."""
    ticket.diagnostic_log_key = dump_bug_incident(ticket, user_id)
    ticket.save(update_fields=["diagnostic_log_key"])
    return ticket.diagnostic_log_key


def ticket_mark_emailed(ticket: SupportTicket) -> None:
    """Record that the operator notification for ``ticket`` was queued."""
    ticket.emailed = True
    ticket.save(update_fields=["emailed"])
