from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.models import Task
from core.services.task_billing import (
    billing_status,
    check_editable,
    check_parent,
    follow_status,
    logged_minutes,
)

from .base import NumberedSerializer


class TaskSerializer(NumberedSerializer[Task]):
    owner_fk_fields = ("customer", "project", "visit", "parent")

    customer_name = serializers.CharField(source="customer.name", read_only=True, default=None)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)
    invoice_number = serializers.CharField(source="invoice.number", read_only=True, default=None)
    parent_number = serializers.CharField(source="parent.number", read_only=True, default=None)
    parent_title = serializers.CharField(source="parent.title", read_only=True, default=None)
    # The task's finished time entries.
    logged_minutes = serializers.SerializerMethodField()
    billing_status = serializers.SerializerMethodField()

    def get_logged_minutes(self, obj: Task) -> int:
        return logged_minutes(obj)

    @extend_schema_field(serializers.ChoiceField(choices=["none", "open", "invoiced"]))
    def get_billing_status(self, obj: Task) -> str:
        return billing_status(obj)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        try:
            if self.instance is not None:
                check_editable(self.instance, attrs)
            if "parent" in attrs:
                check_parent(self.instance, attrs["parent"])
        except DjangoValidationError as e:
            detail = e.message_dict if hasattr(e, "error_dict") else {"detail": e.messages}
            raise serializers.ValidationError(detail) from e
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Task:
        if validated_data.get("status") == Task.Status.DONE:
            validated_data["completed_on"] = timezone.localdate()
        return super().create(validated_data)

    def update(self, instance: Task, validated_data: dict[str, Any]) -> Task:
        try:
            follow_status(instance, validated_data.get("status", instance.status))
        except DjangoValidationError as e:
            raise serializers.ValidationError({"detail": e.messages}) from e
        return super().update(instance, validated_data)

    class Meta:
        model = Task
        fields = [
            "id",
            "number",
            "customer",
            "customer_name",
            "project",
            "project_name",
            "visit",
            "parent",
            "parent_number",
            "parent_title",
            "title",
            "description",
            "due_date",
            "priority",
            "status",
            "position",
            "billing",
            "fixed_hours",
            "completed_on",
            "invoice",
            "invoice_number",
            "logged_minutes",
            "billing_status",
            "created_at",
            "updated_at",
        ]
        # Completing a task sets what it bills (the `complete` action), invoicing links it.
        read_only_fields = [
            "billing",
            "fixed_hours",
            "completed_on",
            "invoice",
            "created_at",
            "updated_at",
        ]
