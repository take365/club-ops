from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render

from core.exceptions import DomainError
from core.services import BusinessDateService, NowService
from masters.models import EmployeeProfile, Product, TableMaster
from attendance.models import AttendanceRecord, EmployeeStatusLog
from attendance.services import AttendanceStatusService

from .forms import CancelSlipForm, CheckoutForm, DiscountForm, ExtendForm, ProductAddForm, SeatingAssignmentForm, SlipCreateForm
from .models import SalesSlip, SeatingAssignment
from .services import (
    CancellationService,
    CheckoutService,
    DiscountService,
    ExtensionService,
    NominationService,
    RatePlanResolver,
    SeatingService,
    SlipCalculatorService,
    SlipBuilderService,
)


def _resolve_next(request, default_name="sales:slip_detail", pk=None):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url:
        return next_url
    if pk is not None:
        return redirect(default_name, pk=pk)
    return redirect(default_name)


def _remaining_minutes(slip):
    if not slip.planned_end_at:
        return None
    delta = slip.planned_end_at - NowService.now()
    return int(delta.total_seconds() // 60)


def _card_status(slip):
    if not slip:
        return "empty"
    remaining = _remaining_minutes(slip)
    if remaining is not None and remaining < 0:
        return "overdue"
    if remaining is not None and remaining <= 10:
        return "warning"
    return "in_use"


def _time_badge(slip):
    remaining = _remaining_minutes(slip)
    if remaining is None:
        return {"label": "", "minutes": None}
    if remaining < 0:
        return {"label": f"超過 {min(abs(remaining), 999)}分", "minutes": remaining}
    return {"label": f"残り {remaining}分", "minutes": remaining}


def _grouped_product_choices():
    products = list(Product.objects.filter(is_active=True).order_by("display_order", "name"))
    category_labels = dict(Product.ProductCategory.choices)
    grouped = []
    current_category = None
    current_items = []
    for product in products:
        if product.product_category != current_category:
            if current_items:
                grouped.append(
                    {
                        "key": current_category,
                        "label": category_labels.get(current_category, current_category),
                        "items": current_items,
                    }
                )
            current_category = product.product_category
            current_items = []
        current_items.append(
            {
                "value": product.id,
                "label": f"{product.name} (¥{product.unit_price_ex_tax:,})",
            }
        )
    if current_items:
        grouped.append(
            {
                "key": current_category,
                "label": category_labels.get(current_category, current_category),
                "items": current_items,
            }
        )
    return grouped


def _build_active_assignment_rows(slip):
    honshi_ids = set(
        slip.items.filter(item_type="honshi", employee_id__isnull=False).values_list("employee_id", flat=True)
    )
    jonai_ids = set(
        slip.items.filter(item_type="jonai", employee_id__isnull=False).values_list("employee_id", flat=True)
    )
    rows = []
    for assignment in slip.seating_assignments.filter(unassigned_at__isnull=True).select_related("employee").order_by("assigned_at", "id"):
        rows.append(
            {
                "assignment": assignment,
                "employee": assignment.employee,
                "has_honshi": assignment.employee_id in honshi_ids,
                "has_jonai": assignment.employee_id in jonai_ids,
            }
        )
    return rows


def _employee_nomination_flags(slip):
    honshi_ids = set(
        slip.items.filter(item_type="honshi", employee_id__isnull=False).values_list("employee_id", flat=True)
    )
    jonai_ids = set(
        slip.items.filter(item_type="jonai", employee_id__isnull=False).values_list("employee_id", flat=True)
    )
    return {
        employee_id: {
            "has_honshi": employee_id in honshi_ids,
            "has_jonai": employee_id in jonai_ids,
        }
        for employee_id in honshi_ids | jonai_ids
    }


def _order_target_casts(slip):
    nomination_flags = _employee_nomination_flags(slip)
    casts = []
    for seat in slip.seating_assignments.filter(unassigned_at__isnull=True).select_related("employee").order_by("assigned_at", "id"):
        flags = nomination_flags.get(seat.employee_id, {})
        casts.append(
            {
                "employee_id": seat.employee.id,
                "display_name": seat.employee.display_name,
                "has_honshi": flags.get("has_honshi", False),
                "has_jonai": flags.get("has_jonai", False),
            }
        )
    return casts


def _card_cast_badges(slip):
    rows = _build_active_assignment_rows(slip)
    badges = [
        {
            "name": row["employee"].display_name,
            "has_honshi": row["has_honshi"],
            "has_jonai": row["has_jonai"],
        }
        for row in rows[:4]
    ]
    extra_count = max(len(rows) - 4, 0)
    return badges, extra_count


def _format_minutes_label(total_minutes):
    hours, minutes = divmod(max(total_minutes, 0), 60)
    if hours and minutes:
        return f"{hours}時間{minutes}分"
    if hours:
        return f"{hours}時間"
    return f"{minutes}分"


def _format_total_minutes_label(total_minutes):
    return f"{max(int(total_minutes or 0), 0)}分"


def _available_waiting_casts(*, business_date, active_cast_ids):
    attendance_records = {
        record.employee_id: record
        for record in AttendanceRecord.objects.filter(
            work_date=business_date,
            status=AttendanceRecord.Status.WORKING,
            employee__is_active=True,
            employee__employee_type=EmployeeProfile.EmployeeType.CAST,
        ).select_related("employee")
    }
    active_status_logs = {}
    for log in (
        EmployeeStatusLog.objects.filter(
            business_date=business_date,
            ended_at__isnull=True,
            attendance_record__status=AttendanceRecord.Status.WORKING,
            employee__is_active=True,
            employee__employee_type=EmployeeProfile.EmployeeType.CAST,
        )
        .select_related("employee")
        .order_by("-started_at", "-id")
    ):
        active_status_logs.setdefault(log.employee_id, log)
    now = NowService.now()
    options = []
    for employee_id, attendance in attendance_records.items():
        if employee_id in active_cast_ids:
            continue
        status_log = active_status_logs.get(employee_id)
        if not status_log or status_log.status != EmployeeStatusLog.Status.WAITING:
            continue
        waiting_minutes = max(int((now - status_log.started_at).total_seconds() // 60), 0)
        options.append(
            {
                "id": attendance.employee.id,
                "display_name": attendance.employee.display_name,
                "waiting_minutes": waiting_minutes,
                "waiting_label": _format_total_minutes_label(waiting_minutes),
                "display_with_waiting": f"{attendance.employee.display_name}（{_format_total_minutes_label(waiting_minutes)}）",
            }
        )
    options.sort(key=lambda cast: (-cast["waiting_minutes"], cast["display_name"]))
    return options


def _reception_cast_candidates(*, business_date, active_cast_ids):
    attendance_records = {
        record.employee_id: record
        for record in AttendanceRecord.objects.filter(
            work_date=business_date,
            status=AttendanceRecord.Status.WORKING,
            employee__is_active=True,
            employee__employee_type=EmployeeProfile.EmployeeType.CAST,
        ).select_related("employee")
    }
    active_status_logs = {}
    for log in (
        EmployeeStatusLog.objects.filter(
            business_date=business_date,
            ended_at__isnull=True,
            attendance_record__status=AttendanceRecord.Status.WORKING,
            employee__is_active=True,
            employee__employee_type=EmployeeProfile.EmployeeType.CAST,
        )
        .select_related("employee")
        .order_by("-started_at", "-id")
    ):
        active_status_logs.setdefault(log.employee_id, log)
    all_casts = list(
        EmployeeProfile.objects.filter(
            is_active=True,
            employee_type=EmployeeProfile.EmployeeType.CAST,
        ).order_by("display_order", "employee_code", "display_name")
    )
    now = NowService.now()
    candidates = []
    for cast in all_casts:
        if cast.id in active_cast_ids:
            continue
        attendance = attendance_records.get(cast.id)
        status_log = active_status_logs.get(cast.id)
        is_waiting = bool(attendance and status_log and status_log.status == EmployeeStatusLog.Status.WAITING)
        waiting_minutes = max(int((now - status_log.started_at).total_seconds() // 60), 0) if is_waiting else 0
        is_working = bool(attendance)
        status_label = "待機中" if is_waiting else ("勤務中" if is_working else "未出勤")
        display_suffix = _format_total_minutes_label(waiting_minutes) if is_waiting else status_label
        candidates.append(
            {
                "id": cast.id,
                "display_name": cast.display_name,
                "is_working": is_working,
                "is_waiting": is_waiting,
                "waiting_minutes": waiting_minutes,
                "display_with_waiting": f"{cast.display_name}（{display_suffix}）",
            }
        )
    candidates.sort(
        key=lambda cast: (
            0 if cast["is_waiting"] else 1 if cast["is_working"] else 2,
            -cast["waiting_minutes"],
            cast["display_name"],
        )
    )
    return candidates


def _seat_history_rows(slip):
    rows = _build_active_assignment_rows(slip)
    row_map = {row["assignment"].id: row for row in rows}
    history = []
    now = NowService.localtime()
    for assignment in slip.seating_assignments.select_related("employee").order_by("assigned_at", "id"):
        row = row_map.get(assignment.id, {})
        assigned_at = NowService.localtime(assignment.assigned_at)
        ended_at = NowService.localtime(assignment.unassigned_at) if assignment.unassigned_at else None
        duration_end = ended_at or now
        duration_minutes = max(int((duration_end - assigned_at).total_seconds() // 60), 0)
        history.append(
            {
                "employee": assignment.employee,
                "has_honshi": row.get("has_honshi", False),
                "has_jonai": row.get("has_jonai", False),
                "assigned_at": assigned_at,
                "unassigned_at": ended_at,
                "duration_label": _format_minutes_label(duration_minutes),
            }
        )
    return history


def _extend_options(slip):
    base_at = slip.planned_end_at or slip.started_at
    rate_plan = RatePlanResolver.resolve(base_at)
    price_per_minute = Decimal(rate_plan.amount_ex_tax) / Decimal(rate_plan.duration_minutes)
    options = []
    for minutes in (30, 60):
        amount = int((price_per_minute * Decimal(minutes)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        options.append(
            {
                "minutes": minutes,
                "amount": amount,
            }
        )
    return {
        "rate_plan_name": rate_plan.name,
        "base_at": base_at,
        "options": options,
    }


def _tax_included_amount(amount_ex_tax):
    tax_amount = int((Decimal(amount_ex_tax) * SlipCalculatorService.TAX_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return amount_ex_tax + tax_amount


def _print_preview_context(slip):
    extension_pricing = _extend_options(slip)
    remaining_minutes = _remaining_minutes(slip)
    if remaining_minutes is not None and remaining_minutes < 0:
        time_notice = "ご延長確認"
    elif remaining_minutes is not None and remaining_minutes <= 10:
        time_notice = "お時間10分前"
    else:
        time_notice = "ご利用状況確認"
    return {
        "store_name": "CLUB 管理システムデモ",
        "printed_at": NowService.localtime(),
        "current_total_amount": slip.final_total_amount,
        "time_notice": time_notice,
        "extension_options": [
            {
                "minutes": option["minutes"],
                "amount": _tax_included_amount(option["amount"]),
            }
            for option in extension_pricing["options"]
        ],
    }


def _receipt_preview_context(slip):
    total_amount = slip.final_total_amount
    subtotal_amount = int((Decimal(total_amount) / (Decimal("1.0") + SlipCalculatorService.TAX_RATE)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    tax_amount = max(total_amount - subtotal_amount, 0)
    return {
        "store_name": "CLUB 管理システムデモ",
        "printed_at": NowService.localtime(),
        "addressee": "",
        "proviso": "飲食代として",
        "total_amount": total_amount,
        "subtotal_amount": subtotal_amount,
        "tax_amount": tax_amount,
    }


def _reception_pricing(started_at):
    options = []
    current_at = started_at
    for set_count in (1, 2):
        total_amount = 0
        plan_names = []
        cursor = started_at
        for _ in range(set_count):
            rate_plan = RatePlanResolver.resolve(cursor)
            total_amount += rate_plan.amount_ex_tax
            plan_names.append(rate_plan.name)
            cursor += timedelta(minutes=rate_plan.duration_minutes)
        options.append(
            {
                "set_count": set_count,
                "label": f"{set_count}時間",
                "amount": total_amount,
                "detail": " + ".join(plan_names),
            }
        )
    return {
        "started_at": started_at,
        "options": options,
    }


@login_required
def floor_list(request):
    if request.GET.get("floor_refresh") == "1" and NowService.is_demo_active():
        NowService.advance_demo_time_seconds(
            seconds=settings.DEMO_AUTO_ADVANCE_SECONDS_PER_REFRESH,
            operated_by=request.user,
        )
    business_date = BusinessDateService.resolve()
    filter_key = request.GET.get("filter", "all")
    tables = TableMaster.objects.filter(is_active=True).order_by("display_order", "table_code")
    open_slip_qs = SalesSlip.objects.filter(
        business_date=business_date,
        status=SalesSlip.Status.OPEN,
    ).select_related("table").prefetch_related("seating_assignments__employee", "items__employee")
    slips = {}
    for slip in open_slip_qs.order_by("table_id", "-id"):
        slips.setdefault(slip.table_id, slip)
    form = SlipCreateForm(initial={"guest_count": 1, "started_at": NowService.localtime().strftime("%Y-%m-%dT%H:%M")})
    active_cast_ids = set()
    for slip in open_slip_qs:
        active_cast_ids.update(
            slip.seating_assignments.filter(unassigned_at__isnull=True).values_list("employee_id", flat=True)
        )
    available_waiting_casts = _available_waiting_casts(
        business_date=business_date,
        active_cast_ids=active_cast_ids,
    )
    reception_cast_candidates = _reception_cast_candidates(
        business_date=business_date,
        active_cast_ids=active_cast_ids,
    )
    cards = []
    for table in tables:
        slip = slips.get(table.id)
        remaining = _remaining_minutes(slip) if slip else None
        status = _card_status(slip)
        card = {
            "table": table,
            "slip": slip,
            "remaining_minutes": remaining,
            "status": status,
            "is_alert": status in {"warning", "overdue"},
            "time_badge": _time_badge(slip) if slip else {"label": "", "minutes": None},
            "active_assignment_rows": _build_active_assignment_rows(slip) if slip else [],
        }
        if slip:
            card["cast_badges"], card["extra_cast_count"] = _card_cast_badges(slip)
            card["order_target_casts"] = _order_target_casts(slip)
            card["extend_pricing"] = _extend_options(slip)
            card["print_preview"] = _print_preview_context(slip)
            card["reception_pricing"] = None
        else:
            card["cast_badges"], card["extra_cast_count"] = [], 0
            card["order_target_casts"] = []
            card["extend_pricing"] = None
            card["print_preview"] = None
            card["reception_pricing"] = _reception_pricing(NowService.now())
        card["available_casts"] = available_waiting_casts
        card["reception_cast_candidates"] = reception_cast_candidates
        if filter_key == "in_use" and not slip:
            continue
        if filter_key == "empty" and slip:
            continue
        if filter_key == "warning" and status != "warning":
            continue
        if filter_key == "overdue" and status != "overdue":
            continue
        if filter_key == "checkout" and (not slip or slip.status != SalesSlip.Status.CHECKOUT):
            continue
        cards.append(
            card
        )
    product_groups = _grouped_product_choices()
    first_product_value = product_groups[0]["items"][0]["value"] if product_groups else ""
    summary = {
        "sales_amount": SalesSlip.objects.filter(
            business_date=business_date,
            status__in=[SalesSlip.Status.OPEN, SalesSlip.Status.CLOSED],
        ).aggregate(total=Sum("final_total_amount"))["total"]
        or 0,
        "guest_count": SalesSlip.objects.filter(
            business_date=business_date,
            status__in=[SalesSlip.Status.OPEN, SalesSlip.Status.CLOSED],
        ).aggregate(total=Sum("guest_count"))["total"]
        or 0,
        "seated_cast_count": len(active_cast_ids),
        "waiting_cast_count": len(available_waiting_casts),
        "waiting_cast_names": [cast["display_name"] for cast in available_waiting_casts[:8]],
        "waiting_cast_extra_count": max(len(available_waiting_casts) - 8, 0),
    }
    filter_counts = {
        "all": tables.count(),
        "in_use": len([1 for _table in tables if slips.get(_table.id)]),
        "empty": len([1 for _table in tables if not slips.get(_table.id)]),
        "warning": len([1 for _table in tables if _card_status(slips.get(_table.id)) == "warning"]),
        "overdue": len([1 for _table in tables if _card_status(slips.get(_table.id)) == "overdue"]),
        "checkout": len([1 for _table in tables if slips.get(_table.id) and slips.get(_table.id).status == SalesSlip.Status.CHECKOUT]),
    }
    return render(
        request,
        "sales/floor_list.html",
        {
            "cards": cards,
            "create_form": form,
            "business_date": business_date,
            "summary": summary,
            "filter_key": filter_key,
            "filter_counts": filter_counts,
            "current_started_at": NowService.localtime().strftime("%Y-%m-%dT%H:%M"),
            "product_groups": product_groups,
            "first_product_value": first_product_value,
            "floor_refresh_interval_seconds": settings.DEMO_FLOOR_REFRESH_INTERVAL_SECONDS,
        },
    )


@login_required
@transaction.atomic
def slip_create(request):
    if request.method != "POST":
        return redirect("sales:floor_list")
    form = SlipCreateForm(request.POST)
    if form.is_valid():
        try:
            slip = SlipBuilderService.create_slip(created_by=request.user, **form.cleaned_data)
            selected_honshi_ids = set(value for value in request.POST.getlist("honshi_employee_ids") if value)
            selected_jonai_ids = set(value for value in request.POST.getlist("jonai_employee_ids") if value)
            selected_douhan_ids = set(value for value in request.POST.getlist("douhan_employee_ids") if value)
            selected_employee_ids = selected_honshi_ids | selected_jonai_ids | selected_douhan_ids
            for employee_id in selected_employee_ids:
                employee = get_object_or_404(
                    EmployeeProfile,
                    pk=employee_id,
                    employee_type=EmployeeProfile.EmployeeType.CAST,
                )
                AttendanceStatusService.clock_in(employee=employee, operated_by=request.user)
                SeatingService.assign(
                    slip=slip,
                    employee=employee,
                    assigned_at=form.cleaned_data["started_at"],
                    created_by=request.user,
                )
                if employee_id in selected_honshi_ids:
                    NominationService.add_item(
                        slip=slip,
                        item_type="honshi",
                        employee=employee,
                    )
                if employee_id in selected_jonai_ids:
                    NominationService.add_item(
                        slip=slip,
                        item_type="jonai",
                        employee=employee,
                    )
                if employee_id in selected_douhan_ids:
                    NominationService.add_item(
                        slip=slip,
                        item_type="douhan",
                        employee=employee,
                    )
            messages.success(request, f"伝票 {slip.slip_no} を作成しました。")
            return redirect("sales:floor_list")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "入力内容を確認してください。")
    return redirect("sales:floor_list")


@login_required
def slip_detail(request, pk):
    slip = get_object_or_404(
        SalesSlip.objects.select_related("table").prefetch_related("items__product", "items__employee", "seating_assignments__employee", "payments"),
        pk=pk,
    )
    discount_amount = slip.discount.discount_amount if hasattr(slip, "discount") else 0
    discounted_total = slip.discount.final_total_amount if hasattr(slip, "discount") else slip.regular_total_amount
    discount_reason_category = slip.discount.reason_category if hasattr(slip, "discount") else ""
    discount_reason_text = slip.discount.reason_text if hasattr(slip, "discount") else ""
    discount_breakdown = {"rounding": 0, "service": 0, "coupon": 0, "other": 0}
    if discount_reason_category in discount_breakdown:
        discount_breakdown[discount_reason_category] = discount_amount
    non_rounding_discount_amount = (
        discount_breakdown["service"] + discount_breakdown["coupon"] + discount_breakdown["other"]
    )
    rounding_base_amount = max(slip.regular_total_amount - non_rounding_discount_amount, 0)
    discount_rows = [
        {
            "value": value,
            "label": label,
            "amount": discount_breakdown.get(value, 0),
            "is_active": bool(discount_breakdown.get(value, 0)),
            "is_other": value == "other",
        }
        for value, label in DiscountForm().fields["reason_category"].choices
    ]
    context = {
        "slip": slip,
        "discount_form": DiscountForm(),
        "checkout_form": CheckoutForm(initial={"cash_amount": discounted_total}),
        "cancel_form": CancelSlipForm(),
        "remaining_minutes": _remaining_minutes(slip),
        "seat_history_rows": _seat_history_rows(slip),
        "discount_reason_choices": DiscountForm().fields["reason_category"].choices,
        "discount_amount_value": discount_amount,
        "discounted_total_value": discounted_total,
        "discount_reason_category_value": discount_reason_category,
        "discount_reason_text_value": discount_reason_text,
        "discount_breakdown": discount_breakdown,
        "discount_rows": discount_rows,
        "rounding_suggestion_amount": DiscountService.suggest_rounding_amount(rounding_base_amount),
        "rounding_max_rate_percent": int(DiscountService.ROUNDING_MAX_RATE * 100),
        "customer_card_fee_rate_percent": int(SlipCalculatorService.CUSTOMER_CARD_FEE_RATE * 100),
        "receipt_preview": _receipt_preview_context(slip),
    }
    return render(request, "sales/slip_detail.html", context)


@login_required
def add_product_item(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = ProductAddForm(request.POST)
    active_cast_ids = list(slip.seating_assignments.filter(unassigned_at__isnull=True).values_list("employee_id", flat=True))
    form.fields["employee"].queryset = EmployeeProfile.objects.filter(id__in=active_cast_ids).order_by("display_name") if active_cast_ids else EmployeeProfile.objects.none()
    if form.is_valid():
        try:
            product = get_object_or_404(Product, pk=form.cleaned_data["product"], is_active=True)
            SlipBuilderService.add_product_item(
                slip=slip,
                product=product,
                quantity=form.cleaned_data["quantity"],
                employee=form.cleaned_data["employee"],
            )
            messages.success(request, "商品を追加しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, f"商品追加の入力内容を確認してください。 {form.errors.as_text()}")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def extend_slip(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = ExtendForm(request.POST)
    if form.is_valid():
        try:
            ExtensionService.extend(slip=slip, operated_by=request.user, **form.cleaned_data)
            messages.success(request, "延長を追加しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, f"延長入力を確認してください。 {form.errors.as_text()}")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def apply_discount(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = DiscountForm(request.POST)
    if form.is_valid():
        try:
            DiscountService.apply_discount(slip=slip, operated_by=request.user, **form.cleaned_data)
            messages.success(request, "値引きを適用しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "値引き入力を確認してください。")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def checkout_slip(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = CheckoutForm(request.POST)
    if form.is_valid():
        try:
            DiscountService.apply_breakdown(
                slip=slip,
                rounding_amount=request.POST.get("rounding_amount") or 0,
                service_amount=request.POST.get("service_amount") or 0,
                coupon_amount=request.POST.get("coupon_amount") or 0,
                other_amount=request.POST.get("other_amount") or 0,
                other_reason_text=request.POST.get("other_reason_text", ""),
                operated_by=request.user,
            )
            CheckoutService.checkout(slip=slip, operated_by=request.user, **form.cleaned_data)
            messages.success(request, "会計を確定しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "会計入力を確認してください。")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:floor_list")


@login_required
def cancel_slip(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = CancelSlipForm(request.POST)
    if form.is_valid():
        try:
            CancellationService.cancel_slip(slip=slip, operated_by=request.user, **form.cleaned_data)
            messages.success(request, "伝票を取消しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "取消理由を入力してください。")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def add_seating_assignment(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    form = SeatingAssignmentForm(request.POST)
    if form.is_valid():
        try:
            SeatingService.assign(
                slip=slip,
                employee=form.cleaned_data["employee"],
                assigned_at=NowService.now(),
                created_by=request.user,
            )
            messages.success(request, "卓へキャストを追加しました。")
        except DomainError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "キャスト選択を確認してください。")
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
@transaction.atomic
def apply_cast_actions(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    selected_in_ids = [value for value in request.POST.getlist("in_employee_ids") if value]
    selected_out_ids = [value for value in request.POST.getlist("out_assignment_ids") if value]
    selected_honshi_ids = [value for value in request.POST.getlist("honshi_employee_ids") if value]
    selected_jonai_ids = [value for value in request.POST.getlist("jonai_employee_ids") if value]
    try:
        for employee_id in selected_in_ids:
            employee = get_object_or_404(EmployeeProfile, pk=employee_id, employee_type=EmployeeProfile.EmployeeType.CAST)
            SeatingService.assign(
                    slip=slip,
                    employee=employee,
                    assigned_at=NowService.now(),
                    created_by=request.user,
                )
        for employee_id in selected_honshi_ids:
            employee = get_object_or_404(EmployeeProfile, pk=employee_id, employee_type=EmployeeProfile.EmployeeType.CAST)
            NominationService.add_item(
                slip=slip,
                item_type="honshi",
                employee=employee,
            )
        for employee_id in selected_jonai_ids:
            employee = get_object_or_404(EmployeeProfile, pk=employee_id, employee_type=EmployeeProfile.EmployeeType.CAST)
            NominationService.add_item(
                slip=slip,
                item_type="jonai",
                employee=employee,
            )
        for assignment_id in selected_out_ids:
            assignment = get_object_or_404(SeatingAssignment, pk=assignment_id, sales_slip=slip)
            SeatingService.unassign(assignment=assignment, operated_at=NowService.now())
        if any([selected_in_ids, selected_out_ids, selected_honshi_ids, selected_jonai_ids]):
            messages.success(request, "キャスト操作を反映しました。")
        else:
            messages.error(request, "選択された操作がありません。")
    except DomainError as exc:
        messages.error(request, str(exc))
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def remove_seating_assignment(request, pk, assignment_id):
    slip = get_object_or_404(SalesSlip, pk=pk)
    assignment = get_object_or_404(SeatingAssignment, pk=assignment_id, sales_slip=slip)
    try:
        SeatingService.unassign(assignment=assignment, operated_at=NowService.now())
        messages.success(request, f"{assignment.employee.display_name} をOUTにしました。")
    except DomainError as exc:
        messages.error(request, str(exc))
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)


@login_required
def add_nomination_item(request, pk):
    slip = get_object_or_404(SalesSlip, pk=pk)
    item_type = request.POST.get("item_type")
    employee = None
    employee_id = request.POST.get("employee_id")
    if employee_id:
        employee = get_object_or_404(EmployeeProfile, pk=employee_id, employee_type=EmployeeProfile.EmployeeType.CAST)
    try:
        NominationService.add_item(slip=slip, item_type=item_type, employee=employee)
        label_map = {"honshi": "本指名", "jonai": "場内指名", "douhan": "同伴"}
        messages.success(request, f"{label_map.get(item_type, '項目')}を追加しました。")
    except DomainError as exc:
        messages.error(request, str(exc))
    resolved = request.POST.get("next")
    return redirect(resolved) if resolved else redirect("sales:slip_detail", pk=pk)
