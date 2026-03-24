from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import redirect, render

from core.exceptions import DomainError
from core.services import BusinessDateService, NowService
from masters.models import EmployeeProfile, ExpenseCategory
from sales.models import SalesPayment, SalesSlip

from .forms import (
    CashCollectionForm,
    CashClosingForm,
    CashPreparationForm,
    DailyPayoutForm,
    EmployeeAdvanceForm,
    EmployeeDeductionForm,
    ExpenseRecordForm,
)
from .models import CashClosing, CashCollection, CashPreparation, DailyPayout, EmployeeAdvance, EmployeeDeduction, ExpenseRecord
from .services import CashClosingService, CashPreparationService, DailyPayoutService


def _yen(value):
    sign = "-" if value < 0 else "+"
    return f"{sign}¥{abs(value):,}"


def _timeline_event(*, happened_at, category, title, detail, amount, cash_delta=0, balance_after=None):
    return {
        "happened_at": happened_at,
        "category": category,
        "title": title,
        "detail": detail,
        "amount": amount,
        "cash_delta": cash_delta,
        "cash_delta_label": _yen(cash_delta) if cash_delta else "±¥0",
        "balance_after": balance_after,
    }


def _build_daily_timeline(*, business_date):
    events = []

    preparation = CashPreparation.objects.filter(business_date=business_date).select_related("prepared_by").first()
    if preparation:
        events.append(
            _timeline_event(
                happened_at=preparation.prepared_at,
                category="opening",
                title="レジ準備",
                detail=preparation.remarks or f"登録者: {preparation.prepared_by.username}",
                amount=preparation.opening_cash_amount,
                cash_delta=preparation.opening_cash_amount,
            )
        )

    closed_slips = (
        SalesSlip.objects.filter(business_date=business_date, status=SalesSlip.Status.CLOSED)
        .select_related("table")
        .prefetch_related("payments")
        .order_by("closed_at", "id")
    )
    for slip in closed_slips:
        cash_amount = sum(payment.amount for payment in slip.payments.all() if payment.payment_method == SalesPayment.PaymentMethod.CASH)
        card_amount = sum(payment.amount for payment in slip.payments.all() if payment.payment_method == SalesPayment.PaymentMethod.CARD)
        payment_parts = []
        if cash_amount:
            payment_parts.append(f"現金 ¥{cash_amount:,}")
        if card_amount:
            payment_parts.append(f"カード ¥{card_amount:,}")
        detail = f"{slip.table.table_code} / {slip.guest_count}名"
        if payment_parts:
            detail = f"{detail} / {' ・ '.join(payment_parts)}"
        events.append(
            _timeline_event(
                happened_at=slip.closed_at or slip.updated_at,
                category="sales",
                title="売上確定",
                detail=detail,
                amount=slip.final_total_amount,
                cash_delta=cash_amount,
            )
        )

    payouts = DailyPayout.objects.filter(payout_date=business_date).select_related("employee", "created_by").order_by("operation_at", "id")
    for payout in payouts:
        cash_delta = -payout.handed_amount if payout.payment_method == DailyPayout.PaymentMethod.CASH else 0
        events.append(
            _timeline_event(
                happened_at=payout.operation_at,
                category="payout",
                title="日払い",
                detail=f"{payout.employee.display_name} / {payout.payment_method}",
                amount=payout.handed_amount,
                cash_delta=cash_delta,
            )
        )

    advances = EmployeeAdvance.objects.filter(advance_date=business_date).select_related("employee", "created_by").order_by("operation_at", "id")
    for advance in advances:
        cash_delta = -advance.amount if advance.funding_source == EmployeeAdvance.FundingSource.CASH_REGISTER else 0
        events.append(
            _timeline_event(
                happened_at=advance.operation_at,
                category="advance",
                title="前借り",
                detail=f"{advance.employee.display_name} / {advance.get_funding_source_display()}",
                amount=advance.amount,
                cash_delta=cash_delta,
            )
        )

    deductions = EmployeeDeduction.objects.filter(deduction_date=business_date).select_related("employee", "created_by").order_by("operation_at", "id")
    for deduction in deductions:
        events.append(
            _timeline_event(
                happened_at=deduction.operation_at,
                category="deduction",
                title="天引き",
                detail=f"{deduction.employee.display_name} / {deduction.get_deduction_type_display()}",
                amount=deduction.amount,
                cash_delta=0,
            )
        )

    expenses = ExpenseRecord.objects.filter(expense_date=business_date).select_related("created_by").order_by("operation_at", "id")
    for expense in expenses:
        cash_delta = -expense.amount if expense.payment_method == ExpenseRecord.PaymentMethod.CASH else 0
        detail_label = expense.expense_subcategory.name if expense.expense_subcategory else expense.get_category_display()
        events.append(
            _timeline_event(
                happened_at=expense.operation_at,
                category="expense",
                title="経費",
                detail=f"{detail_label} / {expense.description} / {expense.get_payment_method_display()}",
                amount=expense.amount,
                cash_delta=cash_delta,
            )
        )

    collections = CashCollection.objects.filter(business_date=business_date).select_related("created_by").order_by("operation_at", "id")
    for collection in collections:
        detail = collection.get_collection_type_display()
        if collection.collection_type == CashCollection.CollectionType.OTHER and collection.remarks:
            detail = f"{detail} / {collection.remarks}"
        elif collection.remarks:
            detail = f"{detail} / {collection.remarks}"
        events.append(
            _timeline_event(
                happened_at=collection.operation_at,
                category="collection",
                title="途中回収",
                detail=detail,
                amount=collection.amount,
                cash_delta=-collection.amount,
            )
        )

    closings = CashClosing.objects.filter(business_date=business_date).select_related("closed_by").order_by("closed_at", "id")
    for closing in closings:
        detail = f"実際有高 ¥{closing.actual_cash_amount:,} / 差額 ¥{closing.cash_difference_amount:,}"
        if closing.remarks:
            detail = f"{detail} / {closing.remarks}"
        events.append(
            _timeline_event(
                happened_at=closing.closed_at,
                category="closing",
                title="レジ締め",
                detail=detail,
                amount=closing.actual_cash_amount,
                cash_delta=0,
            )
        )

    events.sort(key=lambda row: (row["happened_at"], row["category"], row["title"]))

    running_balance = 0
    for event in events:
        running_balance += event["cash_delta"]
        event["balance_after"] = running_balance
        event["balance_after_label"] = f"¥{running_balance:,}"

    return events


@login_required
def operations(request):
    business_date = BusinessDateService.resolve()
    current_time = NowService.localtime()
    preparation = CashPreparation.objects.filter(business_date=business_date).first()
    opening_cash_amount = preparation.opening_cash_amount if preparation else 0
    cash_sales_amount = (
        SalesPayment.objects.filter(
            sales_slip__business_date=business_date,
            sales_slip__status=SalesSlip.Status.CLOSED,
            payment_method=SalesPayment.PaymentMethod.CASH,
        ).aggregate(total=Sum("amount"))["total"]
        or 0
    )
    card_sales_amount = (
        SalesPayment.objects.filter(
            sales_slip__business_date=business_date,
            sales_slip__status=SalesSlip.Status.CLOSED,
            payment_method=SalesPayment.PaymentMethod.CARD,
        ).aggregate(total=Sum("amount"))["total"]
        or 0
    )
    daily_payout_amount = DailyPayout.objects.filter(
        payout_date=business_date, payment_method=DailyPayout.PaymentMethod.CASH
    ).aggregate(total=Sum("handed_amount"))["total"] or 0
    advance_amount = EmployeeAdvance.objects.filter(
        advance_date=business_date, funding_source=EmployeeAdvance.FundingSource.CASH_REGISTER
    ).aggregate(total=Sum("amount"))["total"] or 0
    expense_amount = ExpenseRecord.objects.filter(
        expense_date=business_date, payment_method=ExpenseRecord.PaymentMethod.CASH
    ).aggregate(total=Sum("amount"))["total"] or 0
    collection_amount = CashCollection.objects.filter(business_date=business_date).aggregate(total=Sum("amount"))["total"] or 0
    expected_cash_amount = opening_cash_amount + cash_sales_amount - daily_payout_amount - advance_amount - expense_amount - collection_amount
    timeline_events = _build_daily_timeline(business_date=business_date)
    expense_primary_categories = list(
        ExpenseCategory.objects.filter(is_active=True, level=ExpenseCategory.CategoryLevel.PRIMARY).order_by("display_order", "name")
    )
    expense_subcategories = list(
        ExpenseCategory.objects.filter(is_active=True, level=ExpenseCategory.CategoryLevel.SECONDARY)
        .select_related("parent")
        .order_by("parent__display_order", "display_order", "name")
    )

    context = {
        "business_date": business_date,
        "business_date_label": business_date.isoformat(),
        "current_time": current_time,
        "opening_cash_amount": opening_cash_amount,
        "sales_total_amount": cash_sales_amount + card_sales_amount,
        "cash_sales_amount": cash_sales_amount,
        "cash_out_amount": daily_payout_amount + advance_amount + expense_amount,
        "expected_cash_amount": expected_cash_amount,
        "latest_cash_closing": CashClosing.objects.filter(business_date=business_date).first(),
        "cash_preparation_form": CashPreparationForm(),
        "cash_preparation_business_date": business_date.isoformat(),
        "cash_collection_form": CashCollectionForm(),
        "cash_collection_business_date": business_date.isoformat(),
        "daily_payout_form": DailyPayoutForm(),
        "daily_payout_business_date": business_date.isoformat(),
        "daily_payout_casts": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.CAST).order_by("display_order", "display_name"),
        "daily_payout_boys": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.BOY).order_by("display_order", "display_name"),
        "advance_form": EmployeeAdvanceForm(),
        "advance_business_date": business_date.isoformat(),
        "advance_casts": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.CAST).order_by("display_order", "display_name"),
        "advance_boys": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.BOY).order_by("display_order", "display_name"),
        "deduction_form": EmployeeDeductionForm(),
        "deduction_business_date": business_date.isoformat(),
        "deduction_casts": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.CAST).order_by("display_order", "display_name"),
        "deduction_boys": EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.BOY).order_by("display_order", "display_name"),
        "expense_form": ExpenseRecordForm(initial={"category": ExpenseRecord.Category.PURCHASE}),
        "expense_business_date": business_date.isoformat(),
        "expense_primary_categories": expense_primary_categories,
        "expense_subcategories": expense_subcategories,
        "cash_closing_business_date": business_date.isoformat(),
        "cash_closing_form": CashClosingForm(
            initial={
                "opening_cash_amount": opening_cash_amount,
                "actual_cash_amount": expected_cash_amount,
            }
        ),
        "timeline_events": timeline_events,
        "menu_items": [
            {"key": "prepare", "label": "レジ準備"},
            {"key": "collection", "label": "途中回収"},
            {"key": "payout", "label": "日払い"},
            {"key": "advance", "label": "前借り"},
            {"key": "deduction", "label": "天引き"},
            {"key": "expense", "label": "経費"},
            {"key": "closing", "label": "レジ締め"},
        ],
    }
    return render(request, "cashbook/operations.html", context)


@login_required
def daily_sales_list(request):
    business_date = BusinessDateService.resolve()
    slips = (
        SalesSlip.objects.filter(business_date=business_date, status=SalesSlip.Status.CLOSED)
        .select_related("table", "discount")
        .prefetch_related("items__employee", "payments")
        .order_by("closed_at", "id")
    )
    total_amount = sum(slip.final_total_amount for slip in slips)
    context = {
        "business_date": business_date,
        "business_date_label": business_date.isoformat(),
        "slips": slips,
        "sales_count": len(slips),
        "total_amount": total_amount,
    }
    return render(request, "cashbook/daily_sales_list.html", context)


@login_required
def create_cash_preparation(request):
    form = CashPreparationForm(request.POST)
    if form.is_valid():
        CashPreparationService.prepare(
            business_date=BusinessDateService.resolve(),
            prepared_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "レジ準備を登録しました。")
    else:
        messages.error(request, "レジ準備入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_cash_collection(request):
    form = CashCollectionForm(request.POST)
    if form.is_valid():
        CashCollection.objects.create(
            business_date=BusinessDateService.resolve(),
            created_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "途中回収を登録しました。")
    else:
        messages.error(request, "途中回収入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_daily_payout(request):
    form = DailyPayoutForm(request.POST)
    if form.is_valid():
        DailyPayoutService.create_payout(
            payout_date=BusinessDateService.resolve(),
            payment_method=DailyPayout.PaymentMethod.CASH,
            created_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "日払いを登録しました。")
    else:
        messages.error(request, "日払い入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_employee_advance(request):
    form = EmployeeAdvanceForm(request.POST)
    if form.is_valid():
        EmployeeAdvance.objects.create(
            advance_date=BusinessDateService.resolve(),
            created_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "前借りを登録しました。")
    else:
        messages.error(request, "前借り入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_employee_deduction(request):
    form = EmployeeDeductionForm(request.POST)
    if form.is_valid():
        EmployeeDeduction.objects.create(
            deduction_date=BusinessDateService.resolve(),
            created_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "天引きを登録しました。")
    else:
        messages.error(request, "天引き入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_expense(request):
    form = ExpenseRecordForm(request.POST)
    if form.is_valid():
        ExpenseRecord.objects.create(
            expense_date=BusinessDateService.resolve(),
            created_by=request.user,
            **form.cleaned_data,
        )
        messages.success(request, "経費を登録しました。")
    else:
        messages.error(request, "経費入力を確認してください。")
    return redirect("cashbook:operations")


@login_required
def create_cash_closing(request):
    form = CashClosingForm(request.POST)
    if form.is_valid():
        try:
            CashClosingService.close(
                business_date=BusinessDateService.resolve(),
                closed_by=request.user,
                **form.cleaned_data,
            )
            messages.success(request, "レジ締めを保存しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "レジ締め入力を確認してください。")
    return redirect("cashbook:operations")
