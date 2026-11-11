import json
from unittest import mock

from django.test import Client, TestCase, override_settings

from cases.models import Consent
from cases.tests import make_lawyer

from .models import User

LI = dict(LINKEDIN_CLIENT_ID="li-id", LINKEDIN_CLIENT_SECRET="li-secret")


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_linkedin(profile):
    def urlopen(req, timeout=None):
        if "accessToken" in req.full_url:
            return FakeResponse({"access_token": "tok", "id_token": "x"})
        assert req.headers.get("Authorization") == "Bearer tok"
        return FakeResponse(profile)
    return mock.patch("urllib.request.urlopen", side_effect=urlopen)


@override_settings(**LI)
class LinkedInTests(TestCase):
    def start(self, c, mode="signin"):
        r = c.get(f"/accounts/linkedin/?mode={mode}")
        self.assertTrue(r["Location"].startswith("https://www.linkedin.com/oauth/v2/authorization?"))
        self.assertIn("scope=openid+profile+email", r["Location"])
        return c.session["li_state"]

    def test_off_without_keys(self):
        with override_settings(LINKEDIN_CLIENT_ID="", LINKEDIN_CLIENT_SECRET=""):
            r = Client().get("/accounts/linkedin/")
            self.assertRedirects(r, "/accounts/sign-in/", fetch_redirect_response=False)
            self.assertNotContains(Client().get("/accounts/sign-in/"), "Sign in with LinkedIn")

    def test_wrong_state_is_refused(self):
        c = Client()
        self.start(c)
        with fake_linkedin({"sub": "abc", "email": "x@example.com", "email_verified": True}):
            c.get("/accounts/linkedin/callback/?code=1&state=forged")
        self.assertNotIn("_auth_user_id", c.session)

    def test_existing_lawyer_signs_in_and_gets_linked(self):
        lp = make_lawyer("kessler")
        c = Client()
        state = self.start(c)
        with fake_linkedin({"sub": "li-123", "name": "K", "email": "kessler@example.com", "email_verified": True}):
            r = c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertEqual(int(c.session["_auth_user_id"]), lp.user.pk)
        self.assertEqual(User.objects.get(pk=lp.user.pk).linkedin_sub, "li-123")
        self.assertEqual(r["Location"], "/lawyer/")

    def test_unverified_email_is_refused(self):
        make_lawyer("kessler")
        c = Client()
        state = self.start(c)
        with fake_linkedin({"sub": "li-123", "email": "kessler@example.com", "email_verified": False}):
            c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertNotIn("_auth_user_id", c.session)

    def test_second_factor_still_required(self):
        lp = make_lawyer("kessler")
        User.objects.filter(pk=lp.user.pk).update(totp_enabled=True, linkedin_sub="li-123")
        c = Client()
        state = self.start(c)
        with fake_linkedin({"sub": "li-123", "email": "kessler@example.com", "email_verified": True}):
            r = c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertEqual(r["Location"], "/accounts/sign-in/verify/")
        self.assertNotIn("_auth_user_id", c.session)

    def test_new_lawyer_registers_after_confirming(self):
        c = Client()
        state = self.start(c, "lawyer")
        with fake_linkedin({"sub": "li-new", "name": "Nina Neu", "email": "nina@kanzlei.example", "email_verified": True}):
            r = c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertEqual(r["Location"], "/accounts/linkedin/confirm/")
        self.assertFalse(User.objects.filter(email="nina@kanzlei.example").exists())  # nothing created before consent
        r = c.post("/accounts/linkedin/confirm/", {"full_name": "Nina Neu", "preferred_language": "de", "firm_name": "Neu Arbeitsrecht",
                                                  "city": "Berlin", "areas": ["employment"], "languages": ["de"], "accept_notice": "on"})
        user = User.objects.get(email="nina@kanzlei.example")
        self.assertEqual((user.role, user.linkedin_sub, user.has_usable_password()), ("lawyer", "li-new", False))
        self.assertEqual(user.lawyer.verification, "pending")
        self.assertTrue(Consent.objects.filter(user=user).exists())
        self.assertEqual(r["Location"], "/lawyer/verification/")

    def test_unknown_person_is_not_auto_created(self):
        c = Client()
        state = self.start(c)
        with fake_linkedin({"sub": "li-x", "email": "someone@example.com", "email_verified": True}):
            c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertFalse(User.objects.filter(email="someone@example.com").exists())

    def test_link_from_security_page_and_disconnect_needs_password(self):
        lp = make_lawyer("kessler")
        c = Client()
        c.force_login(lp.user)
        state = self.start(c, "link")
        with fake_linkedin({"sub": "li-777", "email": "other@example.com", "email_verified": True}):
            c.get(f"/accounts/linkedin/callback/?code=1&state={state}")
        self.assertEqual(User.objects.get(pk=lp.user.pk).linkedin_sub, "li-777")
        c.post("/accounts/linkedin/disconnect/")
        self.assertIsNone(User.objects.get(pk=lp.user.pk).linkedin_sub)
