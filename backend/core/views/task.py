from types import SimpleNamespace
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from core.models import Customer, Invoice, Project, Task
from core.request_helpers import request_user
from core.serializers import TaskSerializer
from core.services.numbering import next_number
from core.services.task_billing import billable_tasks, with_figures

from .base import OwnedViewSet, owned_param


class _BillableTasksSerializer(serializers.Serializer[Any]):
    customer = serializers.UUIDField()
    project = serializers.UUIDField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    invoice = serializers.UUIDField(required=False)


class TaskViewSet(OwnedViewSet[Task]):
    queryset = Task.objects.select_related("project", "customer", "invoice", "parent")
    serializer_class = TaskSerializer
    filterset_fields = ["customer", "project", "visit", "status", "priority", "billing", "parent"]

    def get_queryset(self) -> QuerySet[Task]:
        return with_figures(super().get_queryset())

    def perform_destroy(self, instance: Task) -> None:
        if instance.invoice_id:
            raise ValidationError(_("The task is billed on an invoice and cannot be deleted."))
        super().perform_destroy(instance)

    @extend_schema(
        parameters=[
            OpenApiParameter("customer", OpenApiTypes.UUID, required=True),
            OpenApiParameter("project", OpenApiTypes.UUID),
            OpenApiParameter("date_from", OpenApiTypes.DATE),
            OpenApiParameter("date_to", OpenApiTypes.DATE),
            OpenApiParameter("invoice", OpenApiTypes.UUID, description="A draft being edited"),
        ],
        responses=TaskSerializer(many=True),
    )
    @action(detail=False, methods=["get"], pagination_class=None, filter_backends=[])
    def billable(self, request: Request) -> Response:
        """The customer's completed tasks with fixed hours that no invoice bills yet."""
        params = _BillableTasksSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        p = params.validated_data
        owner = request_user(request)
        customer = owned_param(Customer, owner, p, "customer")
        if customer is None:
            raise ValidationError({"customer": _("Invalid customer.")})
        tasks = billable_tasks(
            owner=owner,
            customer=customer,
            project=owned_param(Project, owner, p, "project"),
            date_from=p.get("date_from"),
            date_to=p.get("date_to"),
            invoice=owned_param(Invoice, owner, p, "invoice"),
        )
        return Response(TaskSerializer(tasks, many=True, context={"request": request}).data)

    search_fields = ["number", "title", "description"]
    ordering_fields = [
        "number",
        "title",
        "customer__name",
        "project__name",
        "due_date",
        "priority",
        "status",
        "position",
        "created_at",
    ]

    def perform_create(self, serializer: BaseSerializer[Task]) -> None:
        project = serializer.validated_data.get("project")
        customer = serializer.validated_data.get("customer")
        if not customer and project:
            customer = project.customer
        task_data = {**serializer.validated_data, "customer": customer}
        task = SimpleNamespace(**task_data)
        serializer.save(
            number=next_number(
                request_user(self.request),
                "task",
                {
                    "customer": customer,
                    "project": project,
                    "task": task,
                    "visit": serializer.validated_data.get("visit"),
                },
            )
        )
