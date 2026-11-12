from datetime import date

from django.test import SimpleTestCase

from .catalog import AREAS, CASE_TYPES, SUPPORTED_AREAS
from .deadlines import add_months, berlin_holidays, compute_deadlines, easter_sunday, next_working_day
from .questions import questions_for

TODAY = date(2026, 10, 29)


class CatalogTests(SimpleTestCase):
    def test_counts(self):
        self.assertEqual(len(AREAS), 25)
        self.assertEqual(len(CASE_TYPES), 66)
        self.assertEqual(sum(1 for a in AREAS.values() if a.specialist_title), 24)
        self.assertEqual(SUPPORTED_AREAS, ["employment", "tenancy", "family"])

    def test_every_case_type_has_a_known_area(self):
        for ct in CASE_TYPES.values():
            self.assertIn(ct.area, AREAS)

    def test_questions_depend_on_case_type(self):
        keys = {q.key for q in questions_for("employment.dismissal")}
        self.assertIn("company_size", keys)
        self.assertNotIn("proposed_rent", keys)
        self.assertIn("proposed_rent", {q.key for q in questions_for("tenancy.rent_increase")})
        self.assertIn("received_date", {q.key for q in questions_for("traffic.fine")})  # generic set


class DateRuleTests(SimpleTestCase):
    def test_easter(self):
        self.assertEqual(easter_sunday(2026), date(2026, 4, 5))
        self.assertEqual(easter_sunday(2027), date(2027, 3, 28))

    def test_month_end_rule(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))  # §188(3) BGB
        self.assertEqual(add_months(date(2026, 11, 30), 3), date(2027, 2, 28))
        self.assertEqual(add_months(date(2026, 12, 31), -2), date(2026, 10, 31))

    def test_holiday_and_weekend_shift(self):
        self.assertIn(date(2026, 3, 8), berlin_holidays(2026))
        moved, reasons = next_working_day(date(2026, 12, 25))  # Fri holiday, Sat 26 holiday, Sun
        self.assertEqual(moved, date(2026, 12, 28))
        self.assertEqual(reasons, ["Christmas Day", "Second Day of Christmas", "Sunday"])


class DeadlineTests(SimpleTestCase):
    def test_dismissal_three_weeks(self):
        ds = {d.key: d for d in compute_deadlines("employment.dismissal", {"received_date": "2026-10-12"}, TODAY)}
        self.assertEqual(ds["claim_filing"].date, date(2026, 11, 2))
        self.assertEqual(ds["claim_filing"].days_left, 4)
        self.assertEqual(ds["jobseeker_registration"].date, date(2026, 10, 15))

    def test_dismissal_claim_moves_over_christmas(self):
        ds = {d.key: d for d in compute_deadlines("employment.dismissal", {"received_date": "2026-12-04"}, TODAY)}
        self.assertEqual(ds["claim_filing"].date, date(2026, 12, 28))
        self.assertEqual(ds["claim_filing"].shifted_from, date(2026, 12, 25))

    def test_falls_back_to_letter_date_with_note(self):
        ds = compute_deadlines("employment.dismissal", {"letter_date": "2026-10-10"}, TODAY)
        claim = next(d for d in ds if d.key == "claim_filing")
        self.assertEqual(claim.date, date(2026, 11, 2))  # 31 Oct is a Saturday
        self.assertIn("date written on the letter", claim.basis)
        self.assertIn("earliest possible start", claim.note)

    def test_jobseeker_three_months_before_long_notice(self):
        ds = {d.key: d for d in compute_deadlines("employment.dismissal", {"received_date": "2026-10-01", "employment_end_date": "2027-03-31"}, TODAY)}
        self.assertEqual(ds["jobseeker_registration"].date, date(2026, 12, 31))

    def test_rent_increase_end_of_second_month(self):
        d = compute_deadlines("tenancy.rent_increase", {"received_date": "2026-10-20"}, TODAY)[0]
        self.assertEqual(d.date, date(2026, 12, 31))

    def test_eviction_arrears_cure_period(self):
        keys = {d.key for d in compute_deadlines("tenancy.notice", {"tenancy_end_date": "2027-03-31", "lawsuit_served_date": "2026-10-20", "notice_reason": "arrears"}, TODAY)}
        self.assertEqual(keys, {"hardship_objection", "court_response", "cure_period"})

    def test_family_appeal_interim_vs_final(self):
        interim = compute_deadlines("family.custody", {"court_decision_received": "2026-10-20", "decision_type": "interim"}, TODAY)[0]
        final = compute_deadlines("family.custody", {"court_decision_received": "2026-10-20", "decision_type": "final"}, TODAY)[0]
        self.assertEqual(interim.date, date(2026, 11, 3))
        self.assertEqual(final.date, date(2026, 11, 20))

    def test_support_request_prompt(self):
        ds = compute_deadlines("family.support", {}, TODAY)
        self.assertEqual(ds[0].key, "request_support")
        self.assertEqual(ds[0].kind, "guidance")

    def test_routed_area_objection(self):
        d = compute_deadlines("traffic.fine", {"received_date": "2026-10-20"}, TODAY)[0]
        self.assertEqual(d.date, date(2026, 11, 3))
        self.assertEqual(d.legal_basis, "§67 OWiG")

    def test_no_dates_no_deadlines(self):
        self.assertEqual(compute_deadlines("employment.dismissal", {}, TODAY), [])
        self.assertEqual(compute_deadlines(None, {"received_date": "2026-10-20"}, TODAY), [])
