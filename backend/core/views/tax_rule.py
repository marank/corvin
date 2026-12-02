from rest_framework.serializers import BaseSerializer

from core.models import TaxRule
from core.serializers import TaxRuleSerializer
from core.services.tax import make_default

from .base import OwnedViewSet


class TaxRuleViewSet(OwnedViewSet[TaxRule]):
    """How invoices are taxed; the default applies to new invoices."""

    queryset = TaxRule.objects.all()
    serializer_class = TaxRuleSerializer
    search_fields = ["name"]
    ordering_fields = ["name", "rate"]

    def perform_create(self, serializer: BaseSerializer[TaxRule]) -> None:
        super().perform_create(serializer)
        self._keep_one_default(serializer)

    def perform_update(self, serializer: BaseSerializer[TaxRule]) -> None:
        super().perform_update(serializer)
        self._keep_one_default(serializer)

    @staticmethod
    def _keep_one_default(serializer: BaseSerializer[TaxRule]) -> None:
        rule = serializer.instance
        if rule is not None and rule.is_default:
            make_default(rule)
