"""
Who may see what. Checked on every request (deny by default).

- A person sees only their own cases.
- A lawyer sees a case only while they hold a request or mandate for it, and only the parts the
  person consented to (summary / documents / messages). Closed mandates stay readable for the
  lawyer's records (professional retention duties).
- Platform admins see metadata and the audit log, never case content.
"""
from django.http import Http404

from audit.models import record

from .models import Case, Mandate


def client_case(user, case_id) -> Case:
    try:
        case = Case.objects.select_related("owner").get(pk=case_id)
    except (Case.DoesNotExist, ValueError, Exception):
        raise Http404 from None
    if not user.is_client or case.owner_id != user.pk:
        raise Http404  # do not reveal that the case exists
    return case


def lawyer_case(user, case_id, log_view: bool = True) -> tuple[Case, Mandate]:
    if not user.is_lawyer or not hasattr(user, "lawyer"):
        raise Http404
    mandate = (
        Mandate.objects.select_related("case__owner", "lawyer__user")
        .filter(case_id=case_id, lawyer=user.lawyer)
        .filter(status__in=[Mandate.Status.REQUESTED, Mandate.Status.ACCEPTED, Mandate.Status.CLOSED])
        .order_by("-created_at")
        .first()
    )
    if not mandate:
        raise Http404
    if log_view:
        record("case.preview_viewed" if mandate.in_preview else "case.viewed", user, mandate.case, mandate.case)
    return mandate.case, mandate


def lawyer_scope(mandate: Mandate, scope: str) -> bool:
    if mandate.in_preview:
        return False
    if mandate.status == Mandate.Status.CLOSED:
        return scope in (mandate.scope or [])
    return mandate.allows(scope)
