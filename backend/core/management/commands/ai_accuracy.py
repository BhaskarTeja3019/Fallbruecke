"""
Run the AI accuracy test set and print the scores.

    python manage.py ai_accuracy           # with the AI model if it is switched on, else rules only
    python manage.py ai_accuracy --no-ai   # rules only
    python manage.py ai_accuracy --min 80  # fail (exit code 1) if the overall score is below 80
"""
from django.core.management.base import BaseCommand, CommandError

from intelligence import llm
from intelligence.evals import jobs


class Command(BaseCommand):
    help = "Run the AI accuracy test set (invented letters with known answers)."

    def add_arguments(self, parser):
        parser.add_argument("--no-ai", action="store_true", help="Rules only, even if a model is switched on.")
        parser.add_argument("--min", type=int, default=None, help="Fail if the overall score is below this number.")

    def handle(self, *args, no_ai=False, min=None, **opts):
        use_ai = llm.llm_enabled() and not no_ai
        self.stdout.write(f"Running {'with the AI model' if use_ai else 'rules only'}. A small local model can take a few minutes.")
        run = jobs.start(None, use_ai, sync=True)
        if run.status != run.Status.DONE:
            raise CommandError(f"The run failed: {run.error}")
        s = run.summary
        line = lambda name, t: self.stdout.write(f"  {name:<26} {t['score']}%  ({t['correct']} right, {t['wrong']} wrong, {t['missed']} missed)")  # noqa: E731
        self.stdout.write(self.style.MIGRATE_HEADING(f"\nOverall score: {s['overall']}%   ({s['provider']}, {s['seconds']} s)"))
        line("Case type (first choice)", s["case_type"])
        self.stdout.write(f"  {'Case type (top two)':<26} {s['case_type']['top2']}%")
        line("Letter facts, rules", s["rules"])
        if s.get("ai"):
            line("Letter facts, AI reader", s["ai"])
        a = s["advice"]
        self.stdout.write(f"  {'Advice removed':<26} {a['recall']}%")
        self.stdout.write(f"  {'Neutral sentences kept':<26} {a['keeps_neutral']}%")
        sp = s.get("spoken")
        if sp:
            self.stdout.write(f"  {'Spoken stories (no letter)':<26} {sp['score']}%  ({sp['correct']} of {sp['total']})")
            for m in sp["mistakes"]:
                self.stdout.write(f"    - {m['case']}: expected {m['expected']}, got {m['got']}")
        g = s.get("generated")
        if g:
            self.stdout.write(f"  {'Generated text: bad caught':<26} {g['catch_rate']}%  ({g['caught']} of {g['should_catch']})")
            self.stdout.write(f"  {'Generated text: good kept':<26} {g['keep_rate']}%  ({g['kept']} of {g['should_keep']})")
            for m in g["mistakes"]:
                self.stdout.write(self.style.WARNING(f"    generated text ({m['case']}): expected {m['expected']}, {m['got']}: {m['sentence']}"))
        for m in a["mistakes"]:
            self.stdout.write(self.style.WARNING(f"    advice filter: expected {m['expected']}, {m['got']}: {m['sentence']}"))
        for item in run.items:
            ct = item["case_type"]
            if ct["result"] != "correct":
                self.stdout.write(self.style.WARNING(f"    {item['id']}: case type {ct['found']} instead of {ct['expected']}"))
        if min is not None and (s["overall"] or 0) < min:
            raise CommandError(f"Overall score {s['overall']}% is below {min}%.")
