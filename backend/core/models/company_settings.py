from copy import deepcopy
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import models

from .base import UuidModel
from .tax_rule import TaxRule

NUMBERING_SCHEMES = {
    "customer": {"format": "K-{counter:4}", "scope": [], "start": 1000},
    "project": {"format": "P-{counter:4}", "scope": ["customer"], "start": 1},
    "invoice": {"format": "RE-{year:4}-{counter:4}", "scope": ["year"], "start": 1},
    "contract": {"format": "V-{counter:4}", "scope": [], "start": 1},
    "visit": {"format": "B-{year:4}-{counter:4}", "scope": ["year"], "start": 1},
    "task": {"format": "T-{counter:4}", "scope": ["project"], "start": 1},
}


def default_numbering_schemes() -> dict[str, dict[str, Any]]:
    return deepcopy(NUMBERING_SCHEMES)


class CompanySettings(UuidModel):
    """Per-user company profile used on invoices."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_settings",
    )
    company_name = models.CharField(max_length=255, blank=True)
    street = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=100, default="Deutschland")
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    website = models.URLField(blank=True)
    tax_id = models.CharField(max_length=50, blank=True)
    vat_id = models.CharField(max_length=50, blank=True)
    iban = models.CharField(max_length=34, blank=True)
    bic = models.CharField(max_length=11, blank=True)
    default_bank_account = models.ForeignKey(
        "BankAccount",
        on_delete=models.SET_NULL,
        related_name="default_for_companies",
        null=True,
        blank=True,
    )
    logo = models.ImageField(upload_to="logos/", null=True, blank=True)
    numbering_schemes = models.JSONField(default=default_numbering_schemes)
    payment_terms_days = models.PositiveIntegerField(default=14)
    locale = models.CharField(max_length=5, default="de")
    date_format = models.CharField(max_length=50, default="DD.MM.YYYY")
    time_format = models.CharField(max_length=50, default="HH:mm")
    decimal_separator = models.CharField(max_length=1, default=",")
    thousands_separator = models.CharField(max_length=1, default=".")
    currency = models.CharField(max_length=3, default="EUR")
    currency_display = models.CharField(
        max_length=10,
        choices=[("symbol", "Symbol"), ("code", "Code")],
        default="symbol",
    )
    currency_position = models.CharField(
        max_length=10,
        choices=[("before", "Before"), ("after", "After")],
        default="after",
    )

    class TimeRoundingDirection(models.TextChoices):
        NEAREST = "nearest", "Nearest"
        BACKWARDS = "backwards", "Backwards"
        FORWARDS = "forwards", "Forwards"

    class OpenStoppedTimeEntry(models.TextChoices):
        ASK = "ask", "Ask"
        YES = "yes", "Yes"
        NO = "no", "No"

    currency_space = models.BooleanField(default=True)
    theme = models.CharField(max_length=10, default="light")
    template_assignments = models.JSONField(default=dict, blank=True)
    # Mail kind (MailTemplate.Kind) -> MailTemplate id.
    mail_template_assignments = models.JSONField(default=dict, blank=True)
    time_rounding_start_direction = models.CharField(
        max_length=10,
        choices=TimeRoundingDirection.choices,
        default=TimeRoundingDirection.NEAREST,
    )
    time_rounding_start_minutes = models.PositiveIntegerField(default=5)
    time_rounding_end_direction = models.CharField(
        max_length=10,
        choices=TimeRoundingDirection.choices,
        default=TimeRoundingDirection.NEAREST,
    )
    time_rounding_end_minutes = models.PositiveIntegerField(default=5)
    timer_counts_during_break = models.BooleanField(default=False)
    always_show_timer_widget = models.BooleanField(default=False)
    open_stopped_time_entry = models.CharField(
        max_length=3,
        choices=OpenStoppedTimeEntry.choices,
        default=OpenStoppedTimeEntry.ASK,
    )

    @property
    def default_tax_rule(self) -> TaxRule | None:
        rule: TaxRule | None = TaxRule.objects.filter(owner=self.user_id).first()
        return rule  # ordered default first

    # Earlier settings, which templates may still use (`company.vat_enabled`).
    @property
    def vat_enabled(self) -> bool:
        rule = self.default_tax_rule
        return rule is None or rule.category == TaxRule.Category.STANDARD

    @property
    def default_vat_rate(self) -> Decimal:
        rule = self.default_tax_rule
        return rule.rate if rule else Decimal(19)

    def __str__(self) -> str:
        return f"Settings of {self.user}"
