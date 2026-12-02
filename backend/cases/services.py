"""
All writes to cases go through here. Every function checks nothing about permissions itself:
views call access.* first. Every write records an audit event.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.models import record
from intelligence.extract import extract_facts, extract_text, validate_upload
from legal.deadlines import next_legal_deadline

from .models import Analysis, Case, Consent, DataRequest, Evidence, Mandate, Message

GENESIS = "0" * 64


# ---------- Cases ----------

def refresh_deadline(case: Case) -> None:
    nxt = next_legal_deadline(case.deadlines())
    case.next_deadline = nxt.date if nxt else None


def create_case(owner, title: str, story: str, language: str, city: str) -> Case:
    with transaction.atomic():
        case = Case(owner=owner, title=title.strip()[:120] or "My case", language=language, city=city.strip()[:80] or "Berlin")
        case.save()  # creates the case key
        case.story = story
        case.facts = {}
        case.save()
        Consent.objects.create(user=owner, case=case, kind=Consent.Kind.AI_PROCESSING,
                               details={"text": "AI organises my facts; it does not give legal advice. Names are removed before AI processing."})
        record("case.created", owner, case, case)
    return case


def update_story_and_type(case: Case, actor, story: str, case_type: str | None, title: str | None = None) -> None:
    changed_type = case_type is not None and case_type != case.case_type
    case.story = story
    if title:
        case.title = title.strip()[:120]
    if case_type is not None:
        case.case_type = case_type
        case.case_type_confirmed = bool(case_type)
    _back_to_draft(case)
    refresh_deadline(case)
    case.save()
    record("case.story_updated", actor, case, case, case_type_changed=changed_type)


def save_answers(case: Case, actor, answers: dict) -> None:
    facts = case.facts
    for key, value in answers.items():
        if value in (None, ""):
            facts.pop(key, None)
        else:
            facts[key] = value.isoformat() if isinstance(value, date) else value
    case.facts = facts
    _back_to_draft(case)
    refresh_deadline(case)
    case.save()
    record("case.answers_saved", actor, case, case, fields=sorted(answers))


def _back_to_draft(case: Case) -> None:
    """Changing facts after confirmation needs a new confirmation (only before a lawyer is involved)."""
    if case.status == Case.Status.CONFIRMED:
        case.status = Case.Status.DRAFT
        case.confirmed_at = None


def give_sensitive_consent(case: Case, actor) -> None:
    case.sensitive_consent_at = timezone.now()
    case.save(update_fields=["sensitive_consent_at", "updated_at"])
    Consent.objects.create(user=actor, case=case, kind=Consent.Kind.SPECIAL_CATEGORY,
                           details={"text": "I agree that sensitive details I give (e.g. pregnancy, disability) are used to prepare my case."})
    record("consent.special_category_given", actor, case, case)


def confirm_analysis(case: Case, actor, analysis: Analysis, case_type: str) -> None:
    with transaction.atomic():
        analysis.status = Analysis.Status.CONFIRMED
        analysis.save(update_fields=["status"])
        case.case_type = case_type
        case.case_type_confirmed = True
        if case.status == Case.Status.DRAFT:
            case.status = Case.Status.CONFIRMED
        case.confirmed_at = timezone.now()
        refresh_deadline(case)
        case.save()
        record("analysis.confirmed", actor, analysis, case, case_type=case_type)


def apply_document_fact(case: Case, actor, key: str, value: str) -> None:
    facts = case.facts
    facts[key] = value
    case.facts = facts
    _back_to_draft(case)
    refresh_deadline(case)
    case.save()
    record("case.document_fact_applied", actor, case, case, field=key)


def delete_case(case: Case, actor) -> None:
    """Crypto-shred: remove files, destroy the case key, then delete the rows."""
    case_id = str(case.pk)
    with transaction.atomic():
        for ev in case.evidence.all():
            path = settings.EVIDENCE_ROOT / ev.stored_name
            if path.exists():
                path.unlink()
        Case.objects.filter(pk=case.pk).update(wrapped_key=b"", story_enc="", facts_enc="")
        record("case.deleted", actor, None, None, case_id=case_id)
        case.delete()


# ---------- Evidence ----------

def upload_evidence(case: Case, actor, uploaded_file, doc_type: str, client_sha256: str = "") -> Evidence:
    data = uploaded_file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    checked = validate_upload(uploaded_file.name, data, settings.MAX_UPLOAD_MB)
    digest = hashlib.sha256(checked.data).hexdigest()
    client_sha256 = (client_sha256 or "").lower()
    if client_sha256 and (len(client_sha256) != 64 or client_sha256 != digest):
        raise ValueError("The file changed during upload (fingerprints do not match). Please try again.")
    text, note = extract_text(checked)
    facts = extract_facts(text)
    stored_name = secrets.token_hex(20) + ".bin"
    with transaction.atomic():
        last = case.evidence.order_by("-uploaded_at").first()
        prev = last.ledger_hash if last else GENESIS
        now = timezone.now()
        ledger_hash = hashlib.sha256(f"{prev}|{digest}|{now.isoformat()}|{checked.safe_name}".encode()).hexdigest()
        (settings.EVIDENCE_ROOT / stored_name).write_bytes(case.cipher.encrypt_bytes(checked.data))
        ev = Evidence.objects.create(
            case=case, uploaded_by=actor, doc_type=doc_type, original_name=checked.safe_name, stored_name=stored_name,
            content_type=checked.content_type, size=len(checked.data), sha256=digest, client_sha256=client_sha256,
            text_enc=case.cipher.encrypt_text(text), extracted_enc=case.cipher.encrypt_json(facts),
            extraction_note=note[:200], uploaded_at=now, ledger_prev=prev, ledger_hash=ledger_hash,
        )
        _back_to_draft(case)
        case.save()
        record("evidence.uploaded", actor, ev, case, sha256=digest, size=ev.size, type=doc_type)
    return ev


def read_evidence_file(ev: Evidence) -> bytes:
    data = ev.case.cipher.decrypt_bytes((settings.EVIDENCE_ROOT / ev.stored_name).read_bytes())
    if hashlib.sha256(data).hexdigest() != ev.sha256:
        raise ValueError("Integrity check failed: the stored file does not match its fingerprint.")
    return data


def verify_ledger(case: Case) -> dict:
    prev = GENESIS
    items = []
    ok = True
    for ev in case.evidence.order_by("uploaded_at"):
        expected = hashlib.sha256(f"{prev}|{ev.sha256}|{ev.uploaded_at.isoformat()}|{ev.original_name}".encode()).hexdigest()
        file_ok = True
        try:
            read_evidence_file(ev)
        except Exception:  # noqa: BLE001
            file_ok = False
        good = ev.ledger_prev == prev and ev.ledger_hash == expected and file_ok
        ok = ok and good
        items.append({"id": str(ev.pk), "name": ev.original_name, "ok": good, "file_ok": file_ok})
        prev = ev.ledger_hash
    return {"ok": ok, "items": items}


# ---------- Lawyers ----------

def request_lawyer(case: Case, actor, lawyer, scope: list[str], score: int, reasons: list[str]) -> Mandate:
    """Send the case to one more lawyer. Up to MAX_PARALLEL_REQUESTS can be open at once; the first to accept gets it."""
    from django.conf import settings

    from . import followups

    with transaction.atomic():
        case = Case.objects.select_for_update().get(pk=case.pk)
        if case.mandates.filter(status=Mandate.Status.ACCEPTED).exists():
            raise ValueError("A lawyer has already accepted this case.")
        open_requests = case.mandates.filter(status=Mandate.Status.REQUESTED)
        if open_requests.filter(lawyer=lawyer).exists():
            raise ValueError("You already sent your case to this lawyer.")
        if open_requests.count() >= settings.MAX_PARALLEL_REQUESTS:
            raise ValueError(f"You can ask up to {settings.MAX_PARALLEL_REQUESTS} lawyers at the same time. Wait for an answer or withdraw a request.")
        now = timezone.now()
        mandate = Mandate.objects.create(case=case, lawyer=lawyer, scope=scope, consent_at=now,
                                         match_score=score, match_reasons=reasons, expires_at=followups.answer_by(now, case))
        Consent.objects.create(user=actor, case=case, kind=Consent.Kind.SHARE_WITH_LAWYER,
                               details={"lawyer": lawyer.user.full_name, "firm": lawyer.firm_name, "scope": scope, "mandate": mandate.pk})
        case.status = Case.Status.SHARED
        case.save()
        record("mandate.requested", actor, mandate, case, lawyer=lawyer.user.email, scope=scope)
        followups.on_requested(mandate)
    return mandate


def _reopen_if_nothing_open(case: Case) -> None:
    if not case.mandates.filter(status__in=[Mandate.Status.REQUESTED, Mandate.Status.ACCEPTED]).exists():
        case.status = Case.Status.CONFIRMED
        case.save()


def withdraw_mandate(mandate: Mandate, actor) -> None:
    from . import followups

    with transaction.atomic():
        mandate.status = Mandate.Status.WITHDRAWN
        mandate.decided_at = timezone.now()
        mandate.save()
        consents = Consent.objects.filter(case=mandate.case, kind=Consent.Kind.SHARE_WITH_LAWYER, withdrawn_at__isnull=True)
        mine = [c.pk for c in consents if (c.details or {}).get("mandate") == mandate.pk
                or ((c.details or {}).get("mandate") is None and (c.details or {}).get("lawyer") == mandate.lawyer.user.full_name)]
        Consent.objects.filter(pk__in=mine).update(withdrawn_at=timezone.now())
        _reopen_if_nothing_open(mandate.case)
        record("mandate.withdrawn", actor, mandate, mandate.case)
        followups.on_withdrawn(mandate)


def decide_mandate(mandate: Mandate, actor, accept: bool, case_type: str = "", reason: str = "", reason_code: str = "") -> None:
    """Accept (first lawyer wins; the other open requests become "taken") or decline with a reason."""
    from . import followups

    with transaction.atomic():
        case = Case.objects.select_for_update().get(pk=mandate.case_id)
        mandate = Mandate.objects.select_for_update().get(pk=mandate.pk)
        if mandate.status != Mandate.Status.REQUESTED:
            raise ValueError("This request is no longer open.")
        now = timezone.now()
        mandate.decided_at = now
        if accept:
            if case.mandates.filter(status=Mandate.Status.ACCEPTED).exists():
                raise ValueError("Another lawyer accepted this case a moment before you.")
            mandate.status = Mandate.Status.ACCEPTED
            mandate.lawyer_case_type = case_type or case.case_type
            case.status = Case.Status.ACTIVE
            if case_type and case_type != case.case_type:
                record("case.type_corrected_by_lawyer", actor, case, case, old=case.case_type, new=case_type)
                case.case_type = case_type
                refresh_deadline(case)
            mandate.save()
            case.save()
            others = list(case.mandates.filter(status=Mandate.Status.REQUESTED).exclude(pk=mandate.pk).select_related("lawyer__user"))
            Mandate.objects.filter(pk__in=[o.pk for o in others]).update(status=Mandate.Status.TAKEN, decided_at=now)
            for o in others:
                o.status = Mandate.Status.TAKEN
                record("mandate.taken", None, o, case, by=mandate.lawyer.user.email)
            record("mandate.accepted", actor, mandate, case)
            mandate.case = case
            followups.on_accepted(mandate, others)
        else:
            code = reason_code if reason_code in followups.DECLINE_LABELS else ("other" if reason else "")
            note = " ".join((reason or "").split())
            if not code:
                raise ValueError("Please choose a reason. The person will see it.")
            if code == "other" and len(note) < followups.MIN_OTHER_REASON:
                raise ValueError(f"Please explain the reason in at least {followups.MIN_OTHER_REASON} characters.")
            label = followups.DECLINE_LABELS[code].replace(" (please explain)", "")
            mandate.status = Mandate.Status.DECLINED
            mandate.decline_code = code
            mandate.decline_reason = (note if code == "other" else (f"{label}: {note}" if note else label))[:200]
            mandate.save()
            _reopen_if_nothing_open(case)
            record("mandate.declined", actor, mandate, case, reason=code)
            mandate.case = case
            followups.on_declined(mandate)


def clear_conflict(mandate: Mandate, actor) -> None:
    mandate.conflict_checked_at = timezone.now()
    mandate.save(update_fields=["conflict_checked_at"])
    record("mandate.conflict_check_passed", actor, mandate, mandate.case)


def close_mandate(mandate: Mandate, actor) -> None:
    with transaction.atomic():
        mandate.status = Mandate.Status.CLOSED
        mandate.closed_at = timezone.now()
        mandate.save()
        case = mandate.case
        case.status = Case.Status.CLOSED
        case.save()
        record("mandate.closed", actor, mandate, case)


# ---------- Messages ----------

def send_message(case: Case, actor, body: str) -> Message:
    body = body.strip()[:4000]
    if not body:
        raise ValueError("The message is empty.")
    msg = Message.objects.create(case=case, sender=actor, body_enc=case.cipher.encrypt_text(body))
    record("message.sent", actor, msg, case)
    return msg


# ---------- Data subject rights ----------

def export_user_data(user) -> dict:
    cases = []
    for case in user.cases.all():
        cases.append({
            "id": str(case.pk), "title": case.title, "case_type": case.case_type, "status": case.status,
            "story": case.story, "answers": case.facts, "created_at": case.created_at.isoformat(),
            "documents": [{"name": e.original_name, "type": e.doc_type, "sha256": e.sha256, "uploaded_at": e.uploaded_at.isoformat()} for e in case.evidence.all()],
            "messages": [{"from": str(m.sender) if m.sender else "deleted user", "at": m.created_at.isoformat(), "text": m.body} for m in case.messages.all()],
            "lawyer_requests": [{"lawyer": m.lawyer.user.full_name, "status": m.status, "scope": m.scope, "at": m.created_at.isoformat()} for m in case.mandates.select_related("lawyer__user")],
        })
    record("data.exported", user, user)
    return {
        "exported_at": timezone.now().isoformat(),
        "account": {"name": user.full_name, "email": user.email, "role": user.role, "joined": user.date_joined.isoformat()},
        "consents": [{"kind": c.kind, "version": c.version, "given_at": c.given_at.isoformat(), "withdrawn_at": c.withdrawn_at.isoformat() if c.withdrawn_at else None, "details": c.details} for c in user.consents.all()],
        "cases": cases,
        "data_requests": [{"kind": r.kind, "status": r.status, "at": r.created_at.isoformat()} for r in user.data_requests.all()],
    }


def create_data_request(user, kind: str, note: str) -> DataRequest:
    req = DataRequest.objects.create(user=user, user_email=user.email, kind=kind, note=note[:500])
    record("data_request.created", user, req, kind=kind)
    return req


def case_bundle(case: Case, actor) -> dict:
    """Export for the lawyer's practice software. Content only within the consented scope."""
    mandate = case.mandates.filter(lawyer__user=actor).exclude(status__in=["withdrawn", "declined"]).first()
    analysis = case.analyses.filter(status=Analysis.Status.CONFIRMED).first() or case.latest_analysis()
    from intelligence.analyse import fact_lines

    bundle = {
        "format": "ai-advocate-case-bundle@1",
        "generated_at": timezone.now().isoformat(),
        "case": {"id": str(case.pk), "title": case.title, "case_type": case.case_type, "case_type_label": case.case_type_label,
                 "area": case.area_name, "client": case.owner.full_name, "language": case.language},
        "answers": [{"question": q, "answer": a} for q, a in fact_lines(case.case_type, case.facts)],
        "story": case.story,
        "deadlines": [d.as_dict() for d in case.deadlines()],
        "summary": (analysis.result if analysis else {}),
        "note": "Prepared by the client with Fallbrücke. AI-generated parts are labelled and are not legal advice. Deadlines must be verified.",
    }
    bundle["summary"].pop("blocked", None)
    if mandate and mandate.allows("documents"):
        bundle["documents"] = [{"name": e.original_name, "type": e.doc_type, "sha256": e.sha256, "uploaded_at": e.uploaded_at.isoformat(),
                                "ledger_hash": e.ledger_hash} for e in case.evidence.all()]
        bundle["integrity"] = verify_ledger(case)
    record("case.exported", actor, case, case)
    return json.loads(json.dumps(bundle, default=str))
