"""
Help bot: answers questions about how Fallbrücke works, from a fixed list of approved answers.

- No language model and no free text generation: every reply is one of the answers below, written and
  reviewed by a person. So it works on the smallest server and cannot invent anything.
- It never answers legal questions about a person's own situation (Legal Services Act / RDG). Those get
  a fixed reply that points to a lawyer, and danger gets the emergency numbers.
- Questions are not stored. Matching is a transparent keyword score, the same for every question.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from intelligence.guardrails import is_advice


@dataclass(frozen=True)
class Answer:
    key: str
    question: str
    text: str
    words: tuple[str, ...]
    link: tuple[str, str] | None = None  # (label, url name)
    audience: str = "all"  # all | people | lawyers
    follow_up: tuple[str, ...] = field(default_factory=tuple)


ANSWERS: list[Answer] = [
    Answer("what", "What is Fallbrücke?",
           "Fallbrücke helps you prepare a legal case. You describe what happened and upload the letter you received. "
           "We organise the facts, calculate the deadlines from legal rules and show you verified lawyers who fit your case.",
           ("what", "fallbrucke", "platform", "about", "work", "works", "how", "service", "idea", "explain"),
           ("Start your case", "accounts:register"), follow_up=("cost", "advice", "lawyers")),
    Answer("advice", "Do you give legal advice?",
           "No. Fallbrücke is not a law firm. It organises your case and connects you with a lawyer. "
           "Only your lawyer gives legal advice about your situation.",
           ("advice", "legal", "law", "firm", "lawyer", "rechtsberatung", "beratung", "anwaltskanzlei", "kanzlei"),
           follow_up=("lawyers", "cost")),
    Answer("cost", "What does it cost?",
           "Using Fallbrücke is free for you. Your lawyer's fees are agreed between you and your lawyer. "
           "For consumers, a first consultation costs at most 190 euros plus VAT (§ 34 RVG). Legal expenses insurance "
           "or state legal aid (Beratungshilfe, Prozesskostenhilfe) may cover the costs.",
           ("cost", "costs", "price", "pay", "free", "fee", "fees", "money", "expensive", "kosten", "kostet", "preis",
            "gratis", "kostenlos", "insurance", "aid", "beratungshilfe", "prozesskostenhilfe"),
           audience="people", follow_up=("legal-aid", "lawyers")),
    Answer("legal-aid", "Which lawyers work with state legal aid?",
           "Lawyers who work with state legal aid (Beratungshilfe or Prozesskostenhilfe) are marked on their card "
           "with \"Works with state legal aid\". Your local court (Amtsgericht) decides whether you get it.",
           ("aid", "legal", "state", "beratungshilfe", "prozesskostenhilfe", "afford", "income", "poor", "help"),
           audience="people", follow_up=("cost", "lawyers")),
    Answer("problems", "Which problems can I bring?",
           "Employment, tenancy and family matters are fully guided, with questions and deadlines. "
           "Fallbrücke recognises 66 case types in total and passes the others to a suitable lawyer with a basic intake.",
           ("problem", "problems", "case", "cases", "type", "types", "area", "areas", "employment", "tenancy", "family",
            "dismissal", "rent", "divorce", "support", "which", "kündigung", "miete", "familie", "arbeitsrecht", "mietrecht"),
           audience="people", follow_up=("start", "deadline")),
    Answer("start", "How do I start a case?",
           "Create a free account, click Start a new case, write what happened in your own words and upload the letter. "
           "A photo or a PDF works, and you can also speak instead of typing. You can save at any time and come back later.",
           ("start", "begin", "new", "create", "open", "upload", "letter", "photo", "pdf", "register", "account", "sign",
            "anfangen", "starten", "hochladen", "brief"),
           ("Start your case", "accounts:register"), audience="people", follow_up=("deadline", "lawyers")),
    Answer("deadline", "How are my deadlines calculated?",
           "Deadlines come from fixed legal rules, never from AI. They start from the date you received the letter, "
           "move off weekends and public holidays, and the closest one is shown first. Your lawyer confirms every deadline. "
           "If a deadline is very close, only lawyers who reply within 24 hours are shown.",
           ("deadline", "deadlines", "date", "dates", "time", "days", "weeks", "late", "urgent", "frist", "fristen",
            "calculated", "calculate", "when", "soon", "three"),
           audience="people", follow_up=("lawyers", "after-send")),
    Answer("lawyers", "How do I choose a lawyer?",
           "After you confirm your case summary, you see verified lawyers who handle your type of case, speak your language "
           "and have time this week. Tick up to 6 and send your case to all of them at once. The first lawyer to accept gets "
           "your case. You decide which parts each lawyer may see.",
           ("lawyer", "lawyers", "choose", "pick", "select", "find", "anwalt", "anwältin", "anwälte", "rechtsanwalt",
            "six", "many", "several", "match", "matching", "who"),
           audience="people", follow_up=("ranking", "after-send", "verified")),
    Answer("ranking", "How are lawyers ranked?",
           "The same published formula for everyone: specialist title (30 points), experience with your type of case (25), "
           "free capacity (20), same city or video (15) and typical response time (10). No AI picks lawyers, and no lawyer "
           "can pay for a better place.",
           ("rank", "ranking", "ranked", "order", "formula", "score", "points", "first", "top", "paid", "fair", "better", "place"),
           follow_up=("verified", "lawyers")),
    Answer("verified", "Are the lawyers checked?",
           "Yes. Before a lawyer is shown, we check the federal lawyer directory for their admission and specialist titles, "
           "and confirm their contact through the lawyers' secure mailbox (beA). The check is repeated every year.",
           ("verified", "verify", "checked", "check", "real", "trust", "admitted", "directory", "licence", "license",
            "geprüft", "zugelassen", "fake", "safe"),
           follow_up=("ranking", "lawyers")),
    Answer("after-send", "What happens after I send my case?",
           "Each lawyer you chose gets an email and a notice in their Fallbrücke inbox right away. They have 72 hours to "
           "answer, or 24 hours if your deadline is within 7 days, and are reminded until they do. The first to accept gets "
           "your case; the others are told it is taken. You can withdraw a request at any time.",
           ("after", "send", "sent", "happens", "next", "wait", "waiting", "answer", "reply", "accept", "accepted",
            "decline", "email", "notified", "notification", "reminder", "hours", "withdraw"),
           audience="people", follow_up=("lawyers", "privacy")),
    Answer("privacy", "Who can see my information?",
           "Only you, until you choose a lawyer and agree to share. Each case is encrypted with its own key, and names and "
           "contact details are kept in a separate vault. Platform staff see technical data and the audit log, not your case.",
           ("privacy", "private", "data", "see", "secure", "security", "encrypted", "encryption", "safe", "gdpr", "dsgvo",
            "datenschutz", "share", "shared", "who", "confidential", "secret"),
           ("Privacy notice", "core:privacy_notice"), follow_up=("delete", "ai")),
    Answer("delete", "Can I delete my data?",
           "Yes. You can download a copy of your data, correct it, or delete a case or your whole account. Deleting a case "
           "destroys its key, so every copy becomes unreadable, including backups. Requests are answered within one month.",
           ("delete", "remove", "erase", "deletion", "download", "export", "copy", "löschen", "account", "forget"),
           audience="people", follow_up=("privacy",)),
    Answer("ai", "Does my story go to an AI company?",
           "Not by default. The assistants run on rules and on the platform's own machine. A cloud model is used only if it is "
           "switched on, only from an EU provider, and only after names and contact details are removed. "
           "AI-written text is labelled, and a reviewer removes anything that sounds like legal advice.",
           ("ai", "ki", "chatgpt", "gpt", "model", "openai", "artificial", "intelligence", "company", "cloud", "robot", "bot",
            "automated"),
           follow_up=("privacy", "advice")),
    Answer("language", "Which languages can I use?",
           "You can use Fallbrücke in English or German, and choose lawyers who speak your language, for example Turkish, "
           "Arabic, Russian, Ukrainian, Polish, French, Spanish, Hindi or Telugu.",
           ("language", "languages", "english", "german", "deutsch", "englisch", "speak", "turkish", "arabic", "russian",
            "ukrainian", "polish", "french", "spanish", "hindi", "telugu", "sprache", "translate"),
           follow_up=("lawyers",)),
    Answer("for-lawyers", "I am a lawyer. How do I join?",
           "Register as a lawyer, then send your details for the directory check. Once verified, you receive prepared cases "
           "in your inbox: facts with their source sentences, deadlines, open questions and a draft first message.",
           ("join", "register", "lawyer", "anwalt", "kanzlei", "firm", "become", "listed", "profile", "signup", "i'm", "am"),
           ("Register as a lawyer", "accounts:register"), audience="lawyers", follow_up=("plans", "ranking")),
    Answer("plans", "What do lawyers pay?",
           "A flat monthly fee, never per client or per case, because fees for referrals are not allowed (§ 49b (3) BRAO). "
           "Free: profile, matching and prepared cases. Lawyer Pro, 79 euros a month: adds the AI case brief and a draft "
           "first message. Kanzlei, 199 euros a month: Pro for up to 5 lawyers of a firm. A plan never changes your ranking.",
           ("plan", "plans", "pricing", "subscription", "pro", "kanzlei", "monthly", "lawyer", "lawyers", "pay", "fee", "price", "charge",
            "abo", "brief"),
           audience="lawyers", follow_up=("for-lawyers", "ranking")),
    Answer("demo", "Is this a demo?",
           "Yes. This public version contains only invented people, cases and lawyers. Please do not enter real personal "
           "information. Every demo account uses the password advocate-demo-2026.",
           ("demo", "test", "try", "invented", "fake", "example", "password", "account", "accounts"),
           ("Try a demo account", "accounts:sign_in"), follow_up=("what",)),
]

BY_KEY = {a.key: a for a in ANSWERS}
STARTERS = ("what", "cost", "lawyers", "privacy")

# Words that mean a question about one's own legal position: answered only by a lawyer (RDG).
LEGAL_QUESTION = [re.compile(p, re.IGNORECASE) for p in [
    r"\bshould i\b", r"\bdo i have to\b", r"\bam i (entitled|allowed|obliged|right)\b", r"\bcan i (sue|win|claim|refuse|keep|stay|get)\b",
    r"\bwill i (win|lose|get)\b", r"\b(is|was) (my|the|this|our) \w+( \w+)? (legal|illegal|valid|invalid|lawful|unlawful|fair)\b",
    r"\bhow much (severance|compensation|money|support|will i)\b", r"\bmy (chances|odds)\b", r"\bwhat should i do\b",
    r"\b(must|can) (my|the) (employer|landlord|ex|husband|wife|partner)\b", r"\bis (it|this) (legal|illegal|allowed)\b",
    r"\bsoll ich\b", r"\bmuss ich\b", r"\b(habe|hab) ich (einen )?anspruch\b", r"\bist (meine|die|das|der) \w+ (rechtens|wirksam|unwirksam|legal|illegal)\b",
    r"\bdarf (mein|meine|der|die) \w+\b", r"\bwie viel (abfindung|unterhalt|geld)\b",
]]
DANGER = re.compile(r"\b(hit|hits|beat|beats|hurt|hurts|threaten|threatens|threatened|violence|violent|abuse|abused|danger|unsafe|kill|"
                    r"suicide|gewalt|schlägt|bedroht|droht|gefahr|notfall|emergency)\b", re.IGNORECASE)

LEGAL_REPLY = ("I can't answer legal questions about your own situation. Only a lawyer can do that. "
               "Start your case and choose up to 6 verified lawyers who fit it; it is free for you. "
               "If you received a letter, check the date: some deadlines are only a few weeks.")
DANGER_REPLY = ("If you or someone else is in danger, call 110 (police) or 112 (emergency) now. "
                "The violence against women helpline 116 016 is free, open day and night and speaks many languages. "
                "When you are safe, Fallbrücke can help you prepare a protection case for a lawyer.")
GREETING = re.compile(r"^\s*(hi|hello|hey|hallo|moin|servus|guten (tag|morgen|abend)|what is this|was ist das)\W*$", re.IGNORECASE)
GREETING_REPLY = "Hi! I answer questions about how Fallbrücke works. I can't give legal advice. What would you like to know?"
UNSURE_REPLY = ("I'm not sure I understood. I can answer questions about how Fallbrücke works: costs, deadlines, "
                "choosing lawyers, privacy and more. Try one of these:")

SYNONYMS = {"anwalt": "lawyer", "anwältin": "lawyer", "anwälte": "lawyer", "rechtsanwalt": "lawyer", "attorney": "lawyer",
            "solicitor": "lawyer", "kosten": "cost", "kostet": "cost", "preis": "price", "frist": "deadline", "fristen": "deadline",
            "datenschutz": "privacy", "löschen": "delete", "sprache": "language", "ki": "ai", "geprüft": "verified",
            "wähle": "choose", "wählen": "choose", "auswählen": "choose", "aussuchen": "choose", "finde": "find", "finden": "find",
            "suche": "find", "daten": "data", "sieht": "see", "sehen": "see", "kostenlos": "free", "gratis": "free",
            "umsonst": "free", "anfangen": "start", "fange": "start", "beginnen": "start", "starten": "start", "passiert": "happens",
            "danach": "after", "geschickt": "sent", "senden": "send", "fall": "case", "fälle": "case", "geprüft": "verified",
            "echt": "real", "sicher": "safe", "verschlüsselt": "encrypted", "sprachen": "language", "zahlen": "pay",
            "anwälte": "lawyer", "fristen": "deadline", "berechnet": "calculated"}

_WORD = re.compile(r"[a-zäöüß']+")


def _norm(text: str) -> list[str]:
    words = []
    for w in _WORD.findall((text or "").lower()):
        w = SYNONYMS.get(w, w)
        words.append(w)
        if len(w) > 4 and w.endswith("s"):
            words.append(w[:-1])
    return words


def _ascii(word: str) -> str:
    return unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode()


_INDEX = [(a, {_ascii(SYNONYMS.get(w, w)) for w in a.words} | {_ascii(w) for w in _norm(a.question)}) for a in ANSWERS]
_DF: dict[str, int] = {}
for _a, _ws in _INDEX:
    for _w in _ws:
        _DF[_w] = _DF.get(_w, 0) + 1
_IDF = {w: math.log((len(ANSWERS) + 1) / (df + 0.5)) for w, df in _DF.items()}
STOP = {"the", "a", "an", "is", "are", "do", "does", "i", "my", "me", "you", "your", "can", "to", "of", "and", "or", "it",
        "in", "on", "for", "with", "how", "what", "who", "which", "this", "be", "ich", "und", "die", "der", "das", "ist", "wie"}


@dataclass
class Reply:
    kind: str  # answer | legal | danger | unsure | greeting
    text: str
    answer: Answer | None = None
    suggestions: list[Answer] = field(default_factory=list)


def score(question: str) -> list[tuple[float, Answer]]:
    words = {_ascii(w) for w in _norm(question)} - STOP
    ranked = []
    for a, ws in _INDEX:
        s = sum(_IDF.get(w, 0) for w in words & ws)
        if s:
            ranked.append((s, a))
    ranked.sort(key=lambda t: (-t[0], ANSWERS.index(t[1])))
    return ranked


def ask(question: str, audience: str = "people") -> Reply:
    q = " ".join((question or "").split())[:300]
    if DANGER.search(q):
        return Reply("danger", DANGER_REPLY, suggestions=[BY_KEY["lawyers"], BY_KEY["privacy"]])
    if any(p.search(q) for p in LEGAL_QUESTION) or is_advice(q):
        return Reply("legal", LEGAL_REPLY, suggestions=[BY_KEY["start"], BY_KEY["lawyers"], BY_KEY["cost"]])
    if not q or GREETING.match(q):
        return Reply("greeting", GREETING_REPLY, suggestions=[BY_KEY[k] for k in STARTERS])
    key = next((a.key for a in ANSWERS if a.question.lower() == q.lower()), None)
    if key:
        a = BY_KEY[key]
    else:
        ranked = score(q)
        if not ranked or ranked[0][0] < 1.0:
            return Reply("unsure", UNSURE_REPLY, suggestions=[BY_KEY[k] for k in STARTERS])
        # on a near tie, prefer the answer written for this audience (a lawyer asking about pay gets the plans)
        best = ranked[0][0]
        close = [a for s, a in ranked if s >= best * 0.85]
        a = close[0] if close[0].audience in ("all", audience) else next((x for x in close if x.audience in ("all", audience)), close[0])
    return Reply("answer", a.text, a, [BY_KEY[k] for k in a.follow_up if k in BY_KEY][:3])
