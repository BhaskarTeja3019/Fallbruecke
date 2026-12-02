"""
Create invented demo data: 4 people with cases, 18 lawyers (+200 invented ones), 1 admin.

    python manage.py seed_demo          # only if the database is empty
    python manage.py seed_demo --reset  # delete everything and start again (demo mode only)

All names, companies and cases are invented.
"""
from datetime import timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.test.utils import override_settings
from django.utils import timezone

from accounts.models import User
from audit.models import AuditEvent
from cases import services
from cases.models import Case, Mandate
from core.demo_letters import dismissal_letter, family_message, rent_increase_letter
from intelligence.analyse import run_analysis
from lawyers.matching import match_lawyers
from lawyers.models import LawyerProfile, Verification

PASSWORD = "advocate-demo-2026"

# name, email-key, firm, city, district, areas, titles, case types, languages, years, capacity, response h, legal aid, verified
CASES_PER_YEAR = {"kessler": 60, "oezdemir": 45, "berger": 80, "yilmaz": 50}

LAWYERS = [
    ("Dr. Miriam Kessler", "kessler", "Kessler Arbeitsrecht", "Berlin", "Mitte", ["employment"], ["employment"],
     ["employment.dismissal", "employment.severance", "employment.termination_agreement", "employment.warning", "employment.works_council"],
     ["de", "en"], 14, 6, 12, True, True),
    ("Deniz Özdemir", "oezdemir", "Özdemir & Partner", "Berlin", "Neukölln", ["employment"], ["employment"],
     ["employment.dismissal", "employment.wages", "employment.discrimination"], ["de", "tr", "en"], 9, 5, 24, True, True),
    ("Priya Reddy", "reddy", "Reddy Legal", "Berlin", "Kreuzberg", ["employment"], [],
     ["employment.fixed_term", "employment.wages", "employment.reference", "employment.dismissal"], ["de", "en", "hi", "te"], 5, 4, 24, False, True),
    ("Jan Hoffmann", "hoffmann", "Hoffmann Rechtsanwälte", "Potsdam", "", ["employment"], ["employment"],
     ["employment.dismissal", "employment.severance"], ["de"], 20, 3, 48, False, True),
    ("Katarzyna Nowak", "nowak", "Kanzlei Nowak", "Berlin", "Pankow", ["employment"], [], [], ["de", "pl"], 3, 4, 24, False, False),
    ("Tobias Berger", "berger", "Berger Mietrecht", "Berlin", "Friedrichshain", ["tenancy"], ["tenancy"],
     ["tenancy.rent_increase", "tenancy.rent_cap", "tenancy.notice", "tenancy.service_charges"], ["de", "en"], 11, 6, 24, True, True),
    ("Elena Petrova", "petrova", "Kanzlei Petrova", "Berlin", "Charlottenburg", ["tenancy"], ["tenancy"],
     ["tenancy.notice", "tenancy.deposit", "tenancy.defects"], ["de", "ru", "uk", "en"], 8, 5, 24, False, True),
    ("Lukas Schmidt", "schmidt", "Schmidt & Wolf", "Berlin", "Prenzlauer Berg", ["tenancy"], [],
     ["tenancy.condo", "tenancy.service_charges", "tenancy.defects"], ["de"], 6, 4, 48, False, True),
    ("Fatma Arslan", "arslan", "Arslan Rechtsanwälte", "Berlin", "Wedding", ["tenancy", "family"], ["tenancy"],
     ["tenancy.rent_increase", "tenancy.notice", "family.support"], ["de", "tr", "ar"], 7, 5, 24, True, True),
    ("Selin Yilmaz", "yilmaz", "Yilmaz Familienrecht", "Berlin", "Schöneberg", ["family"], ["family"],
     ["family.divorce", "family.custody", "family.support", "family.protection"], ["de", "tr", "en"], 12, 5, 12, True, True),
    ("Dr. Anna Lehmann", "lehmann", "Lehmann Familienrecht", "Berlin", "Steglitz", ["family"], ["family"],
     ["family.divorce", "family.assets", "family.support"], ["de", "en", "fr"], 18, 4, 24, False, True),
    ("Omar Haddad", "haddad", "Kanzlei Haddad", "Berlin", "Moabit", ["family", "migration"], ["migration"],
     ["family.custody", "family.protection", "family.support", "migration.family_reunion", "migration.residence_permit"],
     ["de", "ar", "en", "fr"], 6, 5, 24, True, True),
    ("Sophie Wagner", "wagner", "Wagner & Kollegen", "Hamburg", "", ["family"], ["family"],
     ["family.divorce", "family.assets"], ["de", "en"], 15, 4, 48, False, True),
    ("Markus Braun", "braun", "Braun Sozialrecht", "Berlin", "Lichtenberg", ["social"], ["social"],
     ["social.unemployment", "social.sanction", "social.disability", "social.care_level"], ["de", "en"], 10, 6, 24, True, True),
    ("Julia Krüger", "krueger", "Krüger Verkehrsrecht", "Berlin", "Spandau", ["traffic"], ["traffic"],
     ["traffic.fine", "traffic.accident", "traffic.driving_ban"], ["de"], 9, 6, 24, False, True),
    ("Ahmed Rahimi", "rahimi", "Rahimi Migrationsrecht", "Berlin", "Mitte", ["migration"], ["migration"],
     ["migration.residence_permit", "migration.blue_card", "migration.visa_refusal"], ["de", "en", "ar"], 8, 5, 24, True, True),
    ("Claudia Neumann", "neumann", "Neumann Strafverteidigung", "Berlin", "Tiergarten", ["criminal"], ["criminal"],
     ["criminal.summons", "criminal.penalty_order", "criminal.defence"], ["de", "en"], 16, 4, 6, True, True),
    ("Felix Schulz", "schulz", "Schulz Verbraucherrecht", "Berlin", "Friedenau", ["consumer", "it"], ["it"],
     ["consumer.online_purchase", "consumer.refund", "consumer.debt_collection", "it.gdpr_complaint"], ["de", "en"], 7, 6, 24, False, True),
]

BIOS = {
    "kessler": "Fachanwältin für Arbeitsrecht since 2016. Represents employees in dismissal and severance cases at the Berlin labour court.",
    "berger": "Fachanwalt für Mietrecht. Advises tenants on rent increases, the Berlin rent index and notices.",
    "yilmaz": "Fachanwältin für Familienrecht. Separation, child support and custody, in German, Turkish and English.",
}


class Command(BaseCommand):
    help = "Create invented demo data."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete all data first (demo mode only).")
        parser.add_argument("--lawyers", type=int, default=200, help="How many extra invented lawyers to add (0 for none).")

    def handle(self, *args, **opts):
        from django.test.utils import override_settings

        # Demo emails (invented people) are kept in memory, never sent or printed.
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            self._handle(*args, **opts)

    def _handle(self, *args, reset=False, lawyers=200, **opts):
        if reset:
            if not settings.DEMO_MODE:
                raise CommandError("--reset is only allowed with DEMO_MODE on.")
            self._wipe()
        elif User.objects.exists():
            self.stdout.write("The database already has users. Use --reset to start again.")
            return
        today = timezone.localdate()
        with transaction.atomic():
            admin = User.objects.create_user("admin.demo@example.com", PASSWORD, full_name="Platform admin", role="admin", is_demo=True)
            profiles = {}
            for (name, key, firm, city, district, areas, titles, types, langs, years, cap, hours, aid, verified) in LAWYERS:
                u = User.objects.create_user(f"{key}.demo@example.com", PASSWORD, full_name=name, role="lawyer", is_demo=True, preferred_language="de")
                profiles[key] = LawyerProfile.objects.create(
                    user=u, firm_name=firm, city=city, district=district, areas=areas, specialist_titles=titles, case_types=types,
                    languages=langs, years_experience=years, weekly_capacity=cap, typical_response_hours=hours, accepts_legal_aid=aid,
                    bio=BIOS.get(key, ""), verification="verified" if verified else "pending", verified_at=timezone.now() if verified else None,
                    cases_per_year=CASES_PER_YEAR.get(key),
                )
                admitted = today.replace(year=today.year - years, month=((len(key) * 5) % 12) + 1, day=1)
                if verified:  # invented directory results: both checks done
                    Verification.objects.create(
                        profile=profiles[key], claimed_name=name, claimed_chamber="Berlin", claimed_admitted_on=admitted,
                        claimed_address=f"{firm}, Berlin-{district or 'Mitte'}", claimed_at=timezone.now(), admitted_on=admitted,
                        chamber="Berlin", confirmed_titles=titles, no_restrictions=True, directory_checked_at=timezone.now(),
                        directory_checked_by=admin, directory_note="Demo: invented directory entry", contact_channel="bea",
                        contact_confirmed_at=timezone.now(),
                        valid_until=today + timedelta(days=20 if key == "berger" else 365),  # Berger shows a re-check due
                    )
                elif key == "nowak":  # sent details, waiting for the directory check
                    Verification.objects.create(profile=profiles[key], claimed_name=name, claimed_chamber="Berlin", claimed_admitted_on=admitted,
                                                claimed_address=f"{firm}, Berlin", claimed_at=timezone.now())
            # Demo plans: Kessler pays for Pro, Yilmaz has Kanzlei, Berger stays on Free (sees the Pro lock).
            from billing.models import Subscription

            for key, plan in {"kessler": "pro", "yilmaz": "kanzlei"}.items():
                Subscription.objects.create(lawyer=profiles[key], plan=plan, source=Subscription.Source.DEMO,
                                            current_period_end=timezone.now() + timedelta(days=30))
            lena = User.objects.create_user("lena.demo@example.com", PASSWORD, full_name="Lena Fischer", role="client", is_demo=True)
            jonas = User.objects.create_user("jonas.demo@example.com", PASSWORD, full_name="Jonas Weber", role="client", is_demo=True)
            aylin = User.objects.create_user("aylin.demo@example.com", PASSWORD, full_name="Aylin Kaya", role="client", is_demo=True)
            mara = User.objects.create_user("mara.demo@example.com", PASSWORD, full_name="Mara Schulz", role="client", is_demo=True)

        # Case 1 — Lena: dismissal, organised but not yet confirmed (shows the cross-check)
        received = today - timedelta(days=10)
        letter = received - timedelta(days=2)
        c1 = services.create_case(lena, "Dismissal from my warehouse job",
                                  f"My employer Nordlicht Logistik handed me a dismissal letter on {received:%d %B}. They say it is because of restructuring "
                                  "in warehouse planning. I have worked there since April 2021. Two colleagues with shorter service were kept.", "en", "Berlin")
        services.upload_evidence(c1, lena, SimpleUploadedFile("Kuendigung-Nordlicht.txt", dismissal_letter(letter, today.replace(month=12, day=31)).encode()), "letter")
        services.save_answers(c1, lena, {"other_party": "Nordlicht Logistik GmbH", "job_title": "Warehouse planner", "start_date": "2021-04-01",
                                         "received_date": received.isoformat(), "delivery": "in_person", "company_size": "over_10", "works_council": "yes"})
        services.update_story_and_type(c1, lena, c1.story, "employment.dismissal")
        run_analysis(c1, lena)

        # Case 2 — Jonas: rent increase, confirmed and sent to a lawyer (shows the lawyer inbox)
        letter2 = today - timedelta(days=15)
        c2 = services.create_case(jonas, "Rent increase for my flat",
                                  "My property manager wants to raise my rent from 890 to 980 euros a month. The letter refers to the Berlin rent index. "
                                  "I am not sure whether I have to agree.", "en", "Berlin")
        services.upload_evidence(c2, jonas, SimpleUploadedFile("Mieterhoehung-Spreeblick.txt", rent_increase_letter(letter2, (today.replace(day=1) + timedelta(days=95)).replace(day=1)).encode()), "letter")
        services.save_answers(c2, jonas, {"other_party": "Hausverwaltung Spreeblick GmbH", "city": "Berlin", "tenancy_start": "2019-06-01",
                                          "current_rent": 890.0, "proposed_rent": 980.0, "letter_date": letter2.isoformat(),
                                          "received_date": (letter2 + timedelta(days=2)).isoformat()})
        services.update_story_and_type(c2, jonas, c2.story, "tenancy.rent_increase")
        a2 = run_analysis(c2, jonas)
        services.confirm_analysis(c2, jonas, a2, "tenancy.rent_increase")
        c2.refresh_from_db()
        self._request(c2, jonas, profiles["berger"])
        services.create_data_request(jonas, "access", "Please send me everything you store about me.")

        # Case 3 — Aylin: child support, accepted by a lawyer, with messages
        c3 = services.create_case(aylin, "Child support for my two children",
                                  "I separated from my husband in March. Our two children (4 and 7) live with me. He paid support until September, "
                                  "and now he wrote that he will stop paying.", "en", "Berlin")
        services.upload_evidence(c3, aylin, SimpleUploadedFile("Nachricht-Unterhalt.txt", family_message(today - timedelta(days=20)).encode()), "message")
        services.save_answers(c3, aylin, {"other_party": "Murat Kaya", "separation_date": f"{today.year}-03-01", "children_count": 2.0,
                                          "children_ages": "4 and 7", "children_live_with": "me"})
        services.update_story_and_type(c3, aylin, c3.story, "family.support")
        a3 = run_analysis(c3, aylin)
        services.confirm_analysis(c3, aylin, a3, "family.support")
        c3.refresh_from_db()
        m3 = self._request(c3, aylin, profiles["yilmaz"])
        # Aylin also asked a second lawyer; Yilmaz accepted first, so the second one is "taken" and sends a proposal.
        second = next((x.lawyer for x in match_lawyers(c3, limit=20)[0] if x.lawyer.pk != profiles["yilmaz"].pk), None)
        m3b = self._request(c3, aylin, second) if second else None
        services.clear_conflict(m3, profiles["yilmaz"].user)
        services.decide_mandate(m3, profiles["yilmaz"].user, True, "family.support")
        if m3b:
            from cases.followups import submit_proposal

            m3b.refresh_from_db()
            submit_proposal(m3b, second.user, "Sorry I was a little late. I work on child support cases every week and could "
                                              "meet you in the next days, also by video. Fees follow the statutory fee rules (RVG).")
        c3.refresh_from_db()
        services.send_message(c3, profiles["yilmaz"].user, "Thank you, Ms Kaya. I have read your file. Please send me your last three payslips and, if you have it, your husband's salary information. We should send him a written request for support this week.")
        services.send_message(c3, aylin, "Thank you! I will upload the payslips tonight.")

        # Case 4 — Mara: dismissal, confirmed and sent to Dr. Kessler (Pro). The lawyer's first case, brief already prepared.
        received4 = today - timedelta(days=6)
        letter4 = received4 - timedelta(days=1)
        c4 = services.create_case(mara, "Dismissal during restructuring",
                                  f"My employer Hansa Medien GmbH gave me a dismissal letter on {received4:%d %B}. They say my position in the editing team no longer exists. "
                                  "I have worked there since September 2018 and we have a works council. Nobody else in my team was dismissed.", "en", "Berlin")
        services.upload_evidence(c4, mara, SimpleUploadedFile("Kuendigung-Hansa.txt", dismissal_letter(letter4, today.replace(month=12, day=31)).encode()), "letter")
        services.save_answers(c4, mara, {"other_party": "Hansa Medien GmbH", "job_title": "Editor", "start_date": "2018-09-01",
                                         "received_date": received4.isoformat(), "delivery": "in_person", "company_size": "over_10", "works_council": "yes"})
        services.update_story_and_type(c4, mara, c4.story, "employment.dismissal")
        a4 = run_analysis(c4, mara)
        services.confirm_analysis(c4, mara, a4, "employment.dismissal")
        c4.refresh_from_db()
        m4 = self._request(c4, mara, profiles["kessler"])
        services.clear_conflict(m4, profiles["kessler"].user)
        from agents import jobs
        from agents.models import AgentJob

        with override_settings(AGENT_JOBS_SYNC=True):
            jobs.start(c4, AgentJob.Kind.LAWYER_BRIEF, profiles["kessler"].user)

        if lawyers:  # after the prepared cases, so those stay exactly as they are
            from core.demo_lawyers import build_demo_lawyers

            made = build_demo_lawyers(lawyers, admin=admin, start=100)
            self.stdout.write(f"Added {len(made)} invented lawyers.")
        self.stdout.write(self.style.SUCCESS(f"Demo data created. Password for every demo account: {PASSWORD}"))
        self.stdout.write("Demo accounts: lena / jonas / aylin / mara (people), kessler / berger / yilmaz (lawyers), admin  — all @ .demo@example.com")

    def _request(self, case: Case, user, lp: LawyerProfile) -> Mandate:
        matches, _, _ = match_lawyers(case, limit=20)
        m = next((x for x in matches if x.lawyer.pk == lp.pk), None)
        score, reasons = (m.score, m.reasons) if m else (0, [])
        return services.request_lawyer(case, user, lp, ["summary", "documents", "messages"], score, reasons)

    def _wipe(self):
        for p in settings.EVIDENCE_ROOT.glob("*.bin"):
            p.unlink()
        with transaction.atomic():
            Case.objects.all().delete()
            User.objects.all().delete()
            # The audit log is append-only in the app; a full demo reset is the one exception.
            with connection.cursor() as cur:
                cur.execute(f"DELETE FROM {AuditEvent._meta.db_table}")
