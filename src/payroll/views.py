from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from core.exceptions import DomainError

from .forms import PayrollBatchConfirmForm, PayrollBatchCreateForm
from .models import PayrollBatch
from .services import PayrollBatchService


@login_required
def batch_list(request):
    batches = PayrollBatch.objects.order_by("-period_start").prefetch_related("results__employee")[:20]
    context = {
        "create_form": PayrollBatchCreateForm(),
        "confirm_form": PayrollBatchConfirmForm(),
        "batches": batches,
    }
    return render(request, "payroll/batch_list.html", context)


@login_required
def create_batch(request):
    form = PayrollBatchCreateForm(request.POST)
    if form.is_valid():
        try:
            batch = PayrollBatchService.build_batch(created_by=request.user, **form.cleaned_data)
            messages.success(request, f"給与締め {batch.id} を作成しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "給与締め入力を確認してください。")
    return redirect("payroll:batch_list")


@login_required
def batch_detail(request, pk):
    batch = get_object_or_404(PayrollBatch.objects.prefetch_related("results__employee", "results__lines"), pk=pk)
    return render(
        request,
        "payroll/batch_detail.html",
        {"batch": batch, "confirm_form": PayrollBatchConfirmForm()},
    )


@login_required
def confirm_batch(request, pk):
    batch = get_object_or_404(PayrollBatch, pk=pk)
    form = PayrollBatchConfirmForm(request.POST)
    if form.is_valid():
        PayrollBatchService.confirm_batch(batch=batch, confirmed_by=request.user)
        messages.success(request, "給与締めを確定しました。")
    else:
        messages.error(request, "確認チェックを入れてください。")
    return redirect("payroll:batch_detail", pk=pk)
