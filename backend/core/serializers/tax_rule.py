from typing import Any

from django.utils.translation import gettext as _
from rest_framework import serializers

from core.models import TaxRule
from core.services.tax import normalized_rate

from .base import OwnedSerializer


class TaxRuleSerializer(OwnedSerializer[TaxRule]):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        category: str = attrs.get("category", getattr(self.instance, "category", ""))
        rate = attrs.get("rate", getattr(self.instance, "rate", 0))
        if category == TaxRule.Category.STANDARD and rate <= 0:
            raise serializers.ValidationError({"rate": _("The standard rate must be above 0.")})
        attrs["rate"] = normalized_rate(category, rate)
        return attrs

    class Meta:
        model = TaxRule
        fields = [
            "id",
            "name",
            "category",
            "rate",
            "note",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]
