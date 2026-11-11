from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, role=User.Role.ADMIN)
        return self._create(email, password, **extra)


class User(AbstractUser):
    class Role(models.TextChoices):
        CLIENT = "client", "Person seeking help"
        LAWYER = "lawyer", "Lawyer"
        ADMIN = "admin", "Platform admin"

    username = None
    first_name = None
    last_name = None
    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=120)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CLIENT)
    preferred_language = models.CharField(max_length=5, default="en")
    is_demo = models.BooleanField(default=False)
    totp_secret_enc = models.TextField(blank=True)
    totp_enabled = models.BooleanField(default=False)
    totp_last_step = models.BigIntegerField(default=-1)
    # LinkedIn's stable member id ("sub" in OpenID Connect). Only the id is stored, never a token.
    linkedin_sub = models.CharField(max_length=64, null=True, blank=True, unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    def __str__(self):
        return self.full_name or self.email

    @property
    def is_client(self):
        return self.role == self.Role.CLIENT

    @property
    def is_lawyer(self):
        return self.role == self.Role.LAWYER

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def initials(self):
        parts = [p for p in (self.full_name or self.email).replace(".", " ").split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def home_url(self):
        from django.urls import reverse

        return reverse({"client": "cases:dashboard", "lawyer": "lawyers:inbox", "admin": "console:overview"}[self.role])
