from django.db import models

from .base import OwnedModel


class TaxRule(OwnedModel):
    """How an invoice is taxed: the VAT category of EN 16931 (what e-invoices carry), the
    rate and the note the invoice must show, e.g. small-business exemption (§ 19 UStG).
    One rule per owner is the default; invoices keep a copy of theirs."""

    class Category(models.TextChoices):
        STANDARD = "S", "Standard rate"
        ZERO = "Z", "Zero rated"
        EXEMPT = "E", "Exempt from tax"
        REVERSE_CHARGE = "AE", "Reverse charge"
        INTRA_COMMUNITY = "K", "Intra-community supply"
        EXPORT = "G", "Export outside the EU"
        NOT_SUBJECT = "O", "Not subject to VAT"

    name = models.CharField(max_length=100)
    category = models.CharField(max_length=2, choices=Category.choices, default=Category.STANDARD)
    # Only the standard rate charges tax; every other category is 0.
    rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    note = models.TextField(blank=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_default", "name", "id"]

    def __str__(self) -> str:
        return self.name
