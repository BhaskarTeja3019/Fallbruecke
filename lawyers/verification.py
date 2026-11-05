"""Checking that a lawyer is real: directory check + contact check (+ optional documents).

The federal lawyer directory (Bundesweites Amtliches Anwaltsverzeichnis, §31 BRAO) is public and free.
It lists admission date, chamber, specialist titles, bans or revocations, firm contacts and the beA mailbox.
There is no API for platforms, so an admin checks it by hand; this module records what was checked.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.models import record
from intelligence.extract import UploadRejected, validate_upload

from .models import LawyerProfile, Verification, VerificationDocument

VALID_DAYS = 365
CODE_DAYS = 21          # a letter by post can take a while
CODE_ATTEMPTS = 5
KEEP_DOCUMENTS_DAYS = 30
MAX_DOCUMENTS = 6
DOC_MAX_MB = 5
DOC_TYPES = {"application/pdf", "image/png", "image/jpeg"}
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I


class VerificationError(ValueError):
    pass


def _fernet() -> MultiFernet:
    return MultiFernet([Fernet(k.encode()) for k in settings.FIELD_ENCRYPTION_KEYS])


def _hash(code: str) -> str:
    norm = code.replace(" ", "").replace("-", "").upper()
    return hmac.new(settings.SECRET_KEY.encode(), b"lawyer-code:" + norm.encode(), hashlib.sha256).hexdigest()


def for_profile(lp: LawyerProfile) -> Verification:
    return lp.verification_check or Verification.objects.create(profile=lp)


def save_claim(lp: LawyerProfile, actor, chamber: str, admitted_on, name: str, address: str) -> Verification:
    v = for_profile(lp)
    v.claimed_chamber, v.claimed_admitted_on, v.claimed_name, v.claimed_address = chamber, admitted_on, name, address
    v.claimed_at = timezone.now()
    v.save()
    record("lawyer.verification_details_sent", actor, lp)
    return v


def add_document(lp: LawyerProfile, actor, kind: str, upload) -> VerificationDocument:
    v = for_profile(lp)
    if kind not in VerificationDocument.Kind.values:
        raise VerificationError("Choose what kind of document this is.")
    if v.documents.count() >= MAX_DOCUMENTS:
        raise VerificationError(f"Up to {MAX_DOCUMENTS} documents. Remove one first.")
    data = upload.read(DOC_MAX_MB * 1024 * 1024 + 1)
    try:
        checked = validate_upload(upload.name, data, DOC_MAX_MB)
    except UploadRejected as exc:
        raise VerificationError(str(exc)) from exc
    if checked.content_type not in DOC_TYPES:
        raise VerificationError("Upload a PDF, PNG or JPG scan or photo.")
    doc = VerificationDocument.objects.create(
        verification=v, kind=kind, filename=checked.safe_name, content_type=checked.content_type,
        data_enc=_fernet().encrypt(checked.data), sha256=hashlib.sha256(checked.data).hexdigest(), size=len(checked.data),
    )
    record("lawyer.verification_document_added", actor, lp, kind=kind, sha256=doc.sha256)
    from . import doccheck

    doccheck.start(doc)  # the document check agent reads it in the background
    return doc


def document_bytes(doc: VerificationDocument) -> bytes:
    return _fernet().decrypt(bytes(doc.data_enc))


def remove_document(doc: VerificationDocument, actor):
    lp = doc.verification.profile
    record("lawyer.verification_document_removed", actor, lp, kind=doc.kind, sha256=doc.sha256)
    doc.delete()


def record_directory(lp: LawyerProfile, actor, admitted_on, chamber: str, titles: list[str], no_restrictions: bool, note: str) -> Verification:
    v = for_profile(lp)
    if admitted_on and admitted_on > timezone.localdate():
        raise VerificationError("The admission date cannot be in the future.")
    v.admitted_on, v.chamber, v.confirmed_titles = admitted_on, chamber, sorted(set(titles))
    v.no_restrictions, v.directory_note = no_restrictions, note
    v.directory_checked_at, v.directory_checked_by = timezone.now(), actor
    v.save()
    record("lawyer.directory_checked", actor, lp, admitted_on=str(admitted_on), chamber=chamber, titles=v.confirmed_titles,
           no_restrictions=no_restrictions)
    return v


def issue_code(lp: LawyerProfile, actor, channel: str) -> str:
    """Create a one-time code. It is returned once to show the admin and only its hash is stored."""
    if channel not in Verification.Channel.values:
        raise VerificationError("Choose how the code is sent.")
    v = for_profile(lp)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    v.contact_channel, v.code_hash, v.code_sent_at, v.code_attempts, v.contact_confirmed_at = channel, _hash(code), timezone.now(), 0, None
    v.save()
    record("lawyer.contact_code_issued", actor, lp, channel=channel)
    return f"{code[:4]}-{code[4:]}"


def confirm_code(lp: LawyerProfile, actor, code: str) -> str | None:
    """Return None on success, or a message saying why not."""
    v = lp.verification_check
    if not v or not v.code_pending:
        return "There is no code waiting for you yet."
    if v.code_sent_at < timezone.now() - timedelta(days=CODE_DAYS):
        return "This code has expired. Ask the AI Advocate team for a new one."
    if v.code_attempts >= CODE_ATTEMPTS:
        return "Too many wrong tries. Ask the AI Advocate team for a new code."
    if not hmac.compare_digest(v.code_hash, _hash(code or "")):
        v.code_attempts += 1
        v.save(update_fields=["code_attempts"])
        record("lawyer.contact_code_failed", actor, lp, attempts=v.code_attempts)
        return f"That code is not right. {CODE_ATTEMPTS - v.code_attempts} tries left."
    v.contact_confirmed_at, v.code_hash = timezone.now(), ""
    v.save(update_fields=["contact_confirmed_at", "code_hash"])
    record("lawyer.contact_confirmed", actor, lp, channel=v.contact_channel)
    return None


@transaction.atomic
def decide(lp: LawyerProfile, actor, decision: str, note: str = "") -> None:
    v = for_profile(lp)
    if decision == "verify":
        if not v.ready:
            raise VerificationError("Both checks are needed first: the directory check and the contact code.")
        lp.verification, lp.verified_at = LawyerProfile.Verification.VERIFIED, timezone.now()
        v.valid_until = timezone.localdate() + timedelta(days=VALID_DAYS)
        # The admission date is the reliable experience figure.
        lp.years_experience = lp.years_admitted or lp.years_experience
    elif decision == "reject":
        lp.verification, lp.verified_at, v.valid_until = LawyerProfile.Verification.REJECTED, None, None
    else:
        raise VerificationError("Unknown decision.")
    v.decision_note = note[:240]
    v.save()
    lp.save()
    v.documents.update(delete_after=timezone.localdate() + timedelta(days=KEEP_DOCUMENTS_DAYS))
    record(f"lawyer.{decision}", actor, lp, note=v.decision_note, valid_until=str(v.valid_until or ""))


def start_recheck(lp: LawyerProfile, actor) -> None:
    """The yearly re-check: the directory is checked again; contact stays confirmed."""
    v = for_profile(lp)
    v.directory_checked_at = None
    v.save(update_fields=["directory_checked_at"])
    record("lawyer.recheck_started", actor, lp)


def purge_documents() -> int:
    old = VerificationDocument.objects.filter(delete_after__lt=timezone.localdate())
    n = old.count()
    if n:
        old.delete()
        record("lawyer.verification_documents_purged", None, None, count=n)
    return n
