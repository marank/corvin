"""Tax rules: how invoices are taxed, and the copy each invoice keeps of its rule."""

from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import override

from core.models import Invoice, TaxRule

FALLBACK_RATE = Decimal(19)


def preset_rules(standard_rate: Decimal = FALLBACK_RATE) -> list[dict[str, Any]]:
    """The rules a new user starts with. Texts in LANGUAGE_CODE: they go onto documents."""
    with override(settings.LANGUAGE_CODE):
        return [
            {
                "name": _("Standard taxation"),
                "category": TaxRule.Category.STANDARD,
                "rate": standard_rate,
                "note": "",
            },
            {
                "name": _("Small business"),
                "category": TaxRule.Category.EXEMPT,
                "rate": Decimal(0),
                "note": _("Under § 19 UStG, no VAT is charged."),
            },
        ]


@transaction.atomic
def ensure_tax_rules(owner: User) -> None:
    """The preset rules, standard taxation as the default, unless the owner has rules."""
    if TaxRule.objects.filter(owner=owner).exists():
        return
    for index, preset in enumerate(preset_rules()):
        TaxRule.objects.create(owner=owner, is_default=index == 0, **preset)


def default_tax_rule(owner: User) -> TaxRule | None:
    return TaxRule.objects.filter(owner=owner).first()  # ordered default first


@transaction.atomic
def make_default(rule: TaxRule) -> None:
    TaxRule.objects.filter(owner=rule.owner, is_default=True).exclude(pk=rule.pk).update(
        is_default=False
    )
    if not rule.is_default:
        rule.is_default = True
        rule.save(update_fields=["is_default", "updated_at"])


def normalized_rate(category: str, rate: Decimal) -> Decimal:
    """Only the standard rate charges tax."""
    return rate if category == TaxRule.Category.STANDARD else Decimal(0)


def tax_fields(rule: TaxRule | None, vat_rate: Decimal | None = None) -> dict[str, Any]:
    """What an invoice copies from its rule. `vat_rate` overrides a standard rule's rate."""
    category: str
    if rule is None:
        category, note, rate = TaxRule.Category.STANDARD, "", FALLBACK_RATE
    else:
        category, note, rate = rule.category, rule.note, rule.rate
    if vat_rate is not None:
        rate = vat_rate
    return {
        "tax_rule": rule,
        "tax_category": category,
        "tax_note": note,
        "vat_rate": normalized_rate(category, rate),
    }


def changed_tax(
    invoice: Invoice, *, rule: TaxRule | None, rule_given: bool, vat_rate: Decimal | None
) -> dict[str, Any]:
    """A draft's tax fields after an edit: a rule given is copied anew (None: the fallback);
    a rate alone keeps the invoice's category."""
    if rule_given:
        return tax_fields(rule, vat_rate)
    if vat_rate is not None:
        return {"vat_rate": normalized_rate(invoice.tax_category, vat_rate)}
    return {}
