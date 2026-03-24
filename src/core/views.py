from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from cashbook.models import DailyPayout, EmployeeAdvance, ExpenseRecord

from core.services import BusinessDateService, NowService
from sales.models import SalesPayment, SalesSlip


@login_required
def dashboard(request):
    business_date = BusinessDateService.resolve()
    open_slips = SalesSlip.objects.filter(business_date=business_date, status=SalesSlip.Status.OPEN)
    closed_slips = SalesSlip.objects.filter(business_date=business_date, status=SalesSlip.Status.CLOSED)
    payment_summary = {
        row["payment_method"]: row["total"]
        for row in SalesPayment.objects.filter(
            sales_slip__business_date=business_date,
            sales_slip__status=SalesSlip.Status.CLOSED,
        )
        .values("payment_method")
        .annotate(total=Sum("amount"))
    }
    context = {
        "business_date": business_date,
        "current_time": NowService.localtime(),
        "open_slip_count": open_slips.count(),
        "closed_slip_count": closed_slips.count(),
        "cash_sales_amount": payment_summary.get("cash", 0),
        "card_sales_amount": payment_summary.get("card", 0),
        "daily_payout_amount": DailyPayout.objects.filter(payout_date=business_date).aggregate(total=Sum("handed_amount"))["total"] or 0,
        "advance_amount": EmployeeAdvance.objects.filter(advance_date=business_date).aggregate(total=Sum("amount"))["total"] or 0,
        "expense_amount": ExpenseRecord.objects.filter(expense_date=business_date).aggregate(total=Sum("amount"))["total"] or 0,
        "active_tables": open_slips.values("table_id").aggregate(count=Count("table_id", distinct=True))["count"] or 0,
    }
    return render(request, "core/dashboard.html", context)


@login_required
def maintenance_notice(request, *, title):
    return render(
        request,
        "core/maintenance_notice.html",
        {
            "title_text": title,
            "message": "この画面は現在整備中です。",
        },
    )


def system_intro(request):
    return render(request, "core/system_intro.html")


def _force_close_demo_open_slips(*, operated_by):
    from sales.services import CheckoutService

    for slip in SalesSlip.objects.filter(status__in=[SalesSlip.Status.OPEN, SalesSlip.Status.CHECKOUT]).order_by("id"):
        slip.refresh_from_db()
        CheckoutService.checkout(
            slip=slip,
            cash_amount=slip.final_total_amount,
            card_amount=0,
            apply_customer_card_fee=False,
            operated_by=operated_by,
        )


@login_required
@require_POST
def demo_time_advance(request, minutes):
    if not NowService.is_demo_allowed():
        messages.error(request, "デモ時刻機能は無効です。")
        return redirect(request.POST.get("next") or "sales:floor_list")
    NowService.advance_demo_time(minutes=minutes, operated_by=request.user)
    messages.success(request, f"デモ時刻を {minutes} 分進めました。")
    return redirect(request.POST.get("next") or "sales:floor_list")


@login_required
@require_POST
def demo_time_jump_next_day(request):
    if not NowService.is_demo_allowed():
        messages.error(request, "デモ時刻機能は無効です。")
        return redirect(request.POST.get("next") or "sales:floor_list")
    _force_close_demo_open_slips(operated_by=request.user)
    NowService.jump_next_day_evening(operated_by=request.user)
    messages.success(request, "営業中伝票を自動で現金会計して、翌日 19:00 に進めました。")
    return redirect(request.POST.get("next") or "sales:floor_list")


@login_required
@require_POST
def demo_time_reset(request):
    if not NowService.is_demo_allowed():
        messages.error(request, "デモ時刻機能は無効です。")
        return redirect(request.POST.get("next") or "sales:floor_list")
    NowService.reset_demo_time(operated_by=request.user)
    messages.success(request, "実時刻に戻しました。")
    return redirect(request.POST.get("next") or "sales:floor_list")
