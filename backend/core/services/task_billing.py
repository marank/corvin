"""Tasks: what they bill.

A completed task bills nothing, a fixed number of hours (one invoice line, at the hourly
rate of the day it was completed) or its time entries (through the normal consolidation).
With fixed hours the task's entries are not billed themselves.
"""

from datetime import date
from decimal import Decimal
from typing import Any, NotRequired, TypedDict

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Customer, Invoice, InvoiceLineItem, Project, Task, TimeEntry

from .rates import resolve_rate


class TaskLineSpec(TypedDict):
    """A task the invoice bills, with the user's text (none: the generated one)."""

    task_id: Any
    description: NotRequired[str | None]


# Entries a new invoice would still bill.
_OPEN = Q(billable=True, contract__isnull=True, invoice__isnull=True, end_datetime__isnull=False)


def with_figures(tasks: QuerySet[Task]) -> QuerySet[Task]:
    """Tasks with what `logged_minutes` and `billing_status` need, in one query."""
    entries = TimeEntry.objects.filter(task=OuterRef("pk"))
    # A subquery, not a join: grouping the tasks would drop their default ordering.
    minutes = (
        entries.filter(end_datetime__isnull=False)
        .order_by()
        .values("task")
        .annotate(minutes=Sum("duration_minutes"))
        .values("minutes")
    )
    return tasks.annotate(
        entry_minutes=Coalesce(Subquery(minutes), 0),
        has_open_entries=Exists(entries.filter(_OPEN)),
        has_invoiced_entries=Exists(entries.filter(invoice__isnull=False)),
    )


def _figures(task: Task) -> Task:
    if hasattr(task, "entry_minutes"):
        return task
    return with_figures(Task.objects.filter(pk=task.pk)).get()


def logged_minutes(task: Task) -> int:
    """The minutes of the task's finished time entries."""
    return int(_figures(task).entry_minutes)  # type: ignore[attr-defined]


def billing_status(task: Task) -> str:
    """`open`: something is left to invoice; `invoiced`: all of it is on invoices;
    `none`: the task bills nothing (yet)."""
    if task.status != Task.Status.DONE or task.billing == Task.Billing.NONE:
        return "none"
    if task.billing == Task.Billing.FIXED:
        return "invoiced" if task.invoice_id else "open"
    figures = _figures(task)
    if figures.has_open_entries:  # type: ignore[attr-defined]
        return "open"
    return "invoiced" if figures.has_invoiced_entries else "none"  # type: ignore[attr-defined]


def _require_unbilled(task: Task) -> None:
    if task.invoice is not None:
        raise ValidationError(
            _("The task is billed on invoice %(number)s.") % {"number": task.invoice.number}
        )


def _check_billing(
    task: Task | None, *, billing: str, fixed_hours: Decimal | None, has_customer: bool, done: bool
) -> None:
    entries = task.time_entries.all() if task is not None else TimeEntry.objects.none()
    if billing == Task.Billing.FIXED:
        if not fixed_hours or fixed_hours <= 0:
            raise ValidationError({"fixed_hours": _("Enter the hours to bill.")})
        if not has_customer:
            raise ValidationError({"billing": _("A billed task needs a customer.")})
        if entries.filter(invoice__isnull=False).exists():
            raise ValidationError({"billing": _("Time entries of the task are already invoiced.")})
    # An open task may plan to bill entries it doesn't have yet.
    elif billing == Task.Billing.ENTRIES and done and not entries.exists():
        raise ValidationError({"billing": _("The task has no time entries.")})


_BILLING_FIELDS = ("billing", "fixed_hours", "completed_on")


def apply_edit(task: Task | None, attrs: dict[str, Any]) -> None:
    """Checks an edit of a task (None: a new one) and completes it: a task done without a
    completion day is done today; what it bills stays planned until it is done. An invoiced
    task keeps its billing and stays done."""

    def current(name: str, default: Any = None) -> Any:
        return attrs[name] if name in attrs else getattr(task, name, default)

    status = current("status", Task.Status.OPEN)
    billing = current("billing", Task.Billing.NONE)
    if billing != Task.Billing.FIXED:
        attrs["fixed_hours"] = None
    if status == Task.Status.DONE and not current("completed_on"):
        attrs["completed_on"] = timezone.localdate()
    if (
        task is not None
        and task.invoice_id
        and any(
            attrs.get(name, getattr(task, name)) != getattr(task, name)
            for name in ("status", *_BILLING_FIELDS)
        )
    ):
        _require_unbilled(task)
    _check_billing(
        task,
        billing=billing,
        fixed_hours=current("fixed_hours"),
        has_customer=current("customer") is not None,
        done=status == Task.Status.DONE,
    )


# Fields a finished task may still change: where it sits and what it bills.
_OPEN_FIELDS = {"status", "parent", "position", *_BILLING_FIELDS}


def check_editable(task: Task, changes: dict[str, Any]) -> None:
    """A finished task stays as it is until it is reopened."""
    if task.status != Task.Status.DONE or changes.get("status", task.status) != Task.Status.DONE:
        return
    if any(
        getattr(task, name) != value for name, value in changes.items() if name not in _OPEN_FIELDS
    ):
        raise ValidationError(_("Finished tasks cannot be changed. Reopen the task first."))


def check_parent(task: Task | None, parent: Task | None) -> None:
    """A task is not its own parent, directly or further up."""
    seen = {task.pk} if task else set()
    while parent is not None:
        if parent.pk in seen:
            raise ValidationError({"parent": _("A task cannot be part of itself.")})
        seen.add(parent.pk)
        parent = parent.parent


def billable_tasks(
    *,
    owner: User,
    customer: Customer,
    project: Project | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    task_ids: list[Any] | None = None,
    invoice: Invoice | None = None,
) -> list[Task]:
    """The customer's completed tasks with fixed hours no invoice bills yet. With `invoice`
    (a draft being edited), the tasks it bills count as open too."""
    open_ = Q(invoice__isnull=True)
    if invoice is not None:
        open_ |= Q(invoice=invoice)
    qs = Task.objects.filter(
        open_,
        owner=owner,
        customer=customer,
        status=Task.Status.DONE,
        billing=Task.Billing.FIXED,
    )
    if project:
        qs = qs.filter(project=project)
    if date_from:
        qs = qs.filter(completed_on__gte=date_from)
    if date_to:
        qs = qs.filter(completed_on__lte=date_to)
    if task_ids is not None:
        qs = qs.filter(id__in=task_ids)
    return list(qs.select_related("customer", "project").order_by("completed_on", "number", "id"))


def task_description(task: Task) -> str:
    return f"{task.number} {task.title}" if task.number else task.title


def task_line(task: Task, description: str | None = None) -> dict[str, Any]:
    """The invoice line for a task's fixed hours."""
    customer = task.customer
    if customer is None:
        raise ValidationError(_("A billed task needs a customer."))
    on_date = task.completed_on or timezone.localdate()
    rate = resolve_rate(owner=task.owner, customer=customer, project=task.project, on_date=on_date)
    if rate is None:
        raise ValidationError(
            _("No hourly rate found for %(customer)s on %(date)s.")
            % {"customer": customer.name, "date": on_date.strftime("%d.%m.%Y")}
        )
    return {
        "description": description or task_description(task),
        "quantity": task.fixed_hours,
        "unit": InvoiceLineItem.Unit.HOURS,
        "unit_price": rate,
    }


def task_lines(
    *, owner: User, customer: Customer, specs: list[TaskLineSpec], invoice: Invoice | None = None
) -> list[tuple[Task, dict[str, Any]]]:
    """The tasks the user put on the invoice, each once, with its line."""
    ids = [str(spec["task_id"]) for spec in specs]
    tasks = {
        str(t.id): t
        for t in billable_tasks(owner=owner, customer=customer, task_ids=ids, invoice=invoice)
    }
    if len(set(ids)) != len(ids) or any(i not in tasks for i in ids):
        raise ValidationError(_("Some tasks are not open (any more)."))
    return [
        (
            tasks[str(spec["task_id"])],
            task_line(tasks[str(spec["task_id"])], spec.get("description")),
        )
        for spec in specs
    ]
