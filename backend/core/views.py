from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from legal.catalog import AREAS, CASE_TYPES, case_types_for

PEOPLE_PROBLEMS = [
    ("search", "I don't know which lawyer to pick.", "We show verified specialists for your kind of case, city and language, and say why each one fits. *You choose.* Up to 6 at once."),
    ("compass", "I don't know what kind of case this is.", "Tell us what happened and upload the letter. We sort it into one of 66 case types and *you confirm*."),
    ("calendar-clock", "I might miss a *deadline*.", "Dates come from fixed legal rules, *not AI*, and the closest one is shown first."),
    ("file-stack", "My papers are all over the place.", "One encrypted vault. Every file is fingerprinted, so it can be *shown to be the original*."),
    ("coins", "I'm worried about the cost.", "It is *free for you*. Lawyers who work with state legal aid are marked."),
    ("languages", "My German isn't good enough.", "Use Fallbrücke in English or German and find lawyers who speak your language."),
]

FIRM_PROBLEMS = [
    ("clock", "First calls take unpaid hours.", "Each case arrives with facts, a timeline, deadlines and open questions."),
    ("file-search", "Clients' stories don't match their papers.", "Every key fact is cross-checked. Conflicts are *shown, never hidden*."),
    ("users", "We want the right clients.", "Matching uses your specialist titles, case types, languages and capacity. *No paid ranking.*"),
    ("gavel", "New mandates hide deadline risk.", "Your inbox is sorted by the *nearest deadline*."),
]

AREA_CARDS = [
    ("employment", "briefcase", "Available now"),
    ("tenancy", "house", "Available now"),
    ("family", "heart-handshake", "Available now"),
]

WORKFLOW = [
    ("you", "Tell us what happened", "Write it in your own words and upload the letter you received. Save at any time and come back later."),
    ("platform", "We read your documents", "A reader agent finds dates, sender and amounts in your letter, and keeps them only if the exact words are in it."),
    ("platform", "Your case is sorted", "Your story and documents are matched to one of 66 case types. If it is unclear, you are asked a short question."),
    ("you", "Answer a few questions", "Chat with the intake assistant in your own words, or use a short form. You confirm every answer before it is saved."),
    ("platform", "Facts are cross-checked", "Your answers, your documents and the legal rules are compared. Any conflict is shown to you to resolve."),
    ("platform", "Deadlines are set", "Legal deadlines are calculated with fixed rules, moved off weekends and holidays, and shown from day one."),
    ("you", "Confirm what we understood", "You check the summary and confirm it. Nothing goes to a lawyer before this."),
    ("you", "Choose a lawyer", "You see verified lawyers who fit your case, with the reason each is shown. You tick up to 6 and decide what they see. The first to accept gets your case."),
    ("lawyer", "The lawyer reviews and accepts", "The lawyer checks the file, confirms or corrects the case type and accepts or declines."),
    ("lawyer", "Work together", "Messages and documents stay in one place. The lawyer exports a case bundle with an integrity report."),
]

POLICY_BY_STAGE = [
    ("Signing up and describing your case", "Your answers and story are encrypted with a key unique to your case.",
     "GDPR Art. 6: used only to prepare your case. Sensitive details (pregnancy, disability) only with your explicit consent under Art. 9."),
    ("AI organising your case", "The AI runs on our own machine by default, so your text does not go to an AI company. If an EU cloud model is switched on, names, emails, phone numbers, IBANs and addresses are removed first. A reviewer agent checks every AI sentence.",
     "Legal Services Act (RDG): the AI organises facts and never gives legal advice. EU AI Act Art. 50: AI-generated content is labelled."),
    ("Storing evidence", "Files are checked, encrypted, fingerprinted (SHA-256) and chained in a ledger. Every access is logged.",
     "Integrity you can prove. Qualified time stamps under the EU eIDAS Regulation are planned."),
    ("Matching lawyers", "A fixed formula, published on the page, ranks lawyers. No AI picks them and no one pays for a better place.",
     "EU P2B Regulation Art. 5 (ranking transparency), §43b BRAO (factual profiles), §49b(3) BRAO (no referral fees)."),
    ("Sharing with a lawyer", "Only the lawyer you choose sees your file, only the parts you allow, and only after you consent. You can withdraw at any time.",
     "GDPR Art. 6, 7. Lawyers are bound by professional secrecy (§43a BRAO, §203 StGB), and so are we as their service provider (§43e BRAO)."),
    ("Deleting your case", "Deleting destroys the case key, so every copy becomes unreadable, including backups.",
     "GDPR storage limitation (Art. 5) and right to erasure (Art. 17)."),
    ("At any time", "Download a copy of your data, correct it, or ask us to delete your account. Replies within one month.",
     "GDPR Art. 12, 15–21."),
]

FAQ = [
    ("Is Fallbrücke a law firm? Does it give legal advice?", "No. Fallbrücke prepares and organises your case and connects you with a lawyer. Only your lawyer gives legal advice about your situation."),
    ("Which problems can I bring?", "Employment, tenancy and family matters are fully supported with guided questions and deadlines. Other areas (66 case types in total) can be sorted and passed to a suitable lawyer with a basic intake."),
    ("How is my lawyer chosen?", "You choose, up to 6 at once. We show verified lawyers who handle your type of case, speak your language and have time, ranked by a published formula. Lawyers cannot pay for a better place."),
    ("Who can see my information?", "Only you, until you choose a lawyer and agree to share. Platform staff see technical data and the audit log, not your case content."),
    ("What does it cost?", "Using Fallbrücke is free for the public. Your lawyer's fees are agreed between you and your lawyer. Legal expenses insurance or state legal aid (Beratungshilfe, Prozesskostenhilfe) may cover them."),
    ("Does my story go to an AI company?", "Not by default. The AI assistants run locally on the platform's own machine. A cloud model is used only if switched on, only from an EU provider, and only after names and contact details are removed."),
    ("What if a deadline is very close?", "Urgent deadlines are shown prominently, and only lawyers who reply within 24 hours are shown. Your lawyer confirms every deadline."),
]


def landing(request):
    areas = [(AREAS[code], icon_name, status, case_types_for(code)) for code, icon_name, status in AREA_CARDS]
    routed = [a for a in AREAS.values() if not a.supported and a.phase < 9]
    return render(request, "core/landing.html", {
        "people_problems": PEOPLE_PROBLEMS, "firm_problems": FIRM_PROBLEMS, "areas": areas, "routed_areas": routed,
        "workflow": WORKFLOW, "policies": POLICY_BY_STAGE, "faq": FAQ,
        "count_areas": len(AREAS), "count_case_types": len(CASE_TYPES),
    })


def home(request):
    if request.user.is_authenticated:
        return redirect(request.user.home_url)
    return redirect("core:landing")


def privacy_notice(request):
    return render(request, "core/privacy_notice.html", {"policies": POLICY_BY_STAGE})


def not_found(request, exception=None):
    return render(request, "core/404.html", status=404)


# ---------- Help bot (approved answers only, no legal advice; see core/helpbot.py) ----------

HELP_PER_10_MIN = 30


def _help_over_limit(request) -> bool:
    from django.core.cache import cache

    if not request.session.session_key:
        request.session.save()
    key = f"helpbot:{request.session.session_key}"
    count = cache.get(key, 0)
    if count >= HELP_PER_10_MIN:
        return True
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 600)
    return False


def _help_audience(request) -> str:
    return "lawyers" if request.user.is_authenticated and request.user.is_lawyer else "people"


@require_POST
def help_ask(request):
    from . import helpbot

    question = " ".join(request.POST.get("q", "").split())[:300]
    if _help_over_limit(request):
        reply = helpbot.Reply("unsure", "You have asked a lot of questions in a short time. Please try again in a few minutes.")
    else:
        reply = helpbot.ask(question, _help_audience(request))
    ctx = {"question": question, "reply": reply}
    if request.headers.get("HX-Request"):
        return render(request, "core/helpbot_reply.html", ctx)
    return render(request, "core/help.html", {**ctx, "answers": helpbot.ANSWERS})


def help_page(request):
    from . import helpbot

    return render(request, "core/help.html", {"answers": helpbot.ANSWERS})
