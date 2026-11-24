"""
Runs the AI accuracy test set and scores the answers.

Four checks:
  1. Case type   - does the rule classifier pick the right case type (first choice, or in the top two)?
  2. Rules read  - dates, sender and amounts found by the rule reader in each letter.
  3. AI read     - the same facts from the reader agent (only fields that passed the quote check).
                   "Wrong" here means a quoted but wrong answer, the most important number to watch.
  4. Advice      - does the advice filter remove legal advice and keep neutral sentences?
  5. Spoken      - is the right case type found from everyday spoken words alone (voice input, no letter)?
"""
from __future__ import annotations

import time

from intelligence import llm
from intelligence.classify import rule_candidates
from intelligence.extract import extract_facts
from intelligence.guardrails import is_advice

from .dataset import ADVICE_SENTENCES, CASES, GENERATED, SPOKEN

FIELDS = ("letter_date", "sender", "end_date", "effective_date", "amounts")
AI_FIELDS = ("letter_date", "sender", "end_date", "effective_date")
LABELS = {"letter_date": "Letter date", "sender": "Sender", "end_date": "End date", "effective_date": "Start date", "amounts": "Amounts"}


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def judge(field: str, expected, found) -> str:
    """correct | wrong | missed"""
    if found in (None, "", []):
        return "missed"
    if field == "sender":
        return "correct" if _norm(expected) in _norm(found) else "wrong"
    if field == "amounts":
        got = {round(float(a), 2) for a in found}
        return "correct" if {round(float(a), 2) for a in expected} <= got else "wrong"
    return "correct" if str(found) == str(expected) else "wrong"


def _tally(rows: list[dict]) -> dict:
    out = {"correct": 0, "wrong": 0, "missed": 0}
    for r in rows:
        out[r["result"]] += 1
    total = sum(out.values())
    out["total"] = total
    out["score"] = round(100 * out["correct"] / total) if total else None
    return out


def run(use_ai: bool | None = None, progress=None) -> dict:
    progress = progress or (lambda *a, **k: None)
    use_ai = llm.llm_enabled() if use_ai is None else (use_ai and llm.llm_enabled())
    started = time.monotonic()
    items, type_rows, rule_rows, ai_rows = [], [], [], []
    ai_errors = 0

    for i, case in enumerate(CASES, start=1):
        progress(f"Case {i} of {len(CASES)}: {case['title']}")
        exp = case["expected"]
        item = {"id": case["id"], "title": case["title"], "fields": []}

        cands = rule_candidates(case["story"], case["letter"])
        top = [c["case_type"] for c in cands]
        type_result = "correct" if top[:1] == [exp["case_type"]] else ("missed" if not top else "wrong")
        type_rows.append({"result": type_result, "top2": exp["case_type"] in top[:2]})
        item["case_type"] = {"expected": exp["case_type"], "found": top[0] if top else None, "result": type_result,
                             "in_top_two": exp["case_type"] in top[:2]}

        facts = extract_facts(case["letter"])
        ai_fields = {}
        if use_ai:
            try:
                from agents.reader import read_with_ai

                ai_fields = {k: v["value"] for k, v in read_with_ai(case["letter"], []).items()}
            except llm.LlmError as exc:
                ai_errors += 1
                item["ai_error"] = str(exc)[:200]
        for field in FIELDS:
            if field not in exp:
                continue
            row = {"field": field, "label": LABELS[field], "expected": exp[field], "rules": facts.get(field), "rules_result": judge(field, exp[field], facts.get(field))}
            rule_rows.append({"result": row["rules_result"]})
            if use_ai and field in AI_FIELDS:
                row["ai"] = ai_fields.get(field)
                row["ai_result"] = judge(field, exp[field], ai_fields.get(field))
                ai_rows.append({"result": row["ai_result"]})
            item["fields"].append(row)
        items.append(item)

    progress("Advice filter")
    advice = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "mistakes": []}
    for sentence, should_block in ADVICE_SENTENCES:
        blocked = is_advice(sentence)
        key = ("tp" if should_block else "fp") if blocked else ("fn" if should_block else "tn")
        advice[key] += 1
        if key in ("fp", "fn"):
            advice["mistakes"].append({"sentence": sentence, "expected": "remove" if should_block else "keep",
                                       "got": "removed" if blocked else "kept"})
    caught = advice["tp"] + advice["fn"]
    advice["recall"] = round(100 * advice["tp"] / caught) if caught else None
    kept_ok = advice["tn"] + advice["fp"]
    advice["keeps_neutral"] = round(100 * advice["tn"] / kept_ok) if kept_ok else None

    progress("Generated text check")
    by_id = {c["id"]: c for c in CASES}
    gen = {"caught": 0, "should_catch": 0, "kept": 0, "should_keep": 0, "mistakes": []}
    from agents.reviewer import Reviewer

    for case_id, sentence, keep in GENERATED:
        src = by_id[case_id]
        survived = bool(Reviewer(f"{src['story']}\n{src['letter']}").text(sentence).strip())
        if keep:
            gen["should_keep"] += 1
            gen["kept"] += survived
        else:
            gen["should_catch"] += 1
            gen["caught"] += not survived
        if survived != keep:
            gen["mistakes"].append({"case": case_id, "sentence": sentence, "expected": "keep" if keep else "remove",
                                    "got": "kept" if survived else "removed"})
    gen["catch_rate"] = round(100 * gen["caught"] / gen["should_catch"]) if gen["should_catch"] else None
    gen["keep_rate"] = round(100 * gen["kept"] / gen["should_keep"]) if gen["should_keep"] else None

    progress("Spoken stories")
    spoken = {"correct": 0, "total": len(SPOKEN), "mistakes": []}
    for sid, said, expected in SPOKEN:
        cands = rule_candidates(said, "")
        got = cands[0]["case_type"] if cands else None
        if got == expected:
            spoken["correct"] += 1
        else:
            spoken["mistakes"].append({"case": sid, "said": said, "expected": expected, "got": got or "nothing found"})
    spoken["score"] = round(100 * spoken["correct"] / spoken["total"]) if spoken["total"] else None

    case_type = _tally(type_rows)
    case_type["top2"] = round(100 * sum(1 for r in type_rows if r["top2"]) / len(type_rows)) if type_rows else None
    summary = {
        "cases": len(CASES),
        "case_type": case_type,
        "rules": _tally(rule_rows),
        "ai": _tally(ai_rows) if use_ai else None,
        "ai_errors": ai_errors,
        "advice": advice,
        "generated": gen,
        "spoken": spoken,
        "seconds": round(time.monotonic() - started, 1),
        "provider": f"{llm.llm_config().model} via {llm.llm_config().base_url}" if use_ai else "rules only",
    }
    parts = [case_type["score"], summary["rules"]["score"], advice["recall"], advice["keeps_neutral"], gen["catch_rate"], gen["keep_rate"], spoken["score"]]
    if use_ai and summary["ai"]["total"]:
        parts.append(summary["ai"]["score"])
    parts = [p for p in parts if p is not None]
    summary["overall"] = round(sum(parts) / len(parts)) if parts else None
    return {"summary": summary, "items": items}
