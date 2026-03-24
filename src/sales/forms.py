from django import forms
from django.utils import timezone

from masters.models import EmployeeProfile, Product, TableMaster
from sales.models import SalesDiscount


class SlipCreateForm(forms.Form):
    table = forms.ModelChoiceField(queryset=TableMaster.objects.filter(is_active=True).order_by("display_order", "table_code"))
    guest_count = forms.IntegerField(min_value=1, initial=1, label="人数")
    initial_set_count = forms.IntegerField(min_value=1, max_value=2, initial=1, label="予定時間")
    started_at = forms.DateTimeField(
        initial=timezone.localtime,
        label="入店時刻",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M"],
    )


class ProductAddForm(forms.Form):
    product = forms.ChoiceField(label="商品")
    quantity = forms.IntegerField(min_value=1, initial=1, label="数量")
    employee = forms.ModelChoiceField(
        queryset=EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.CAST).order_by("display_name"),
        required=False,
        label="対象キャスト",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        products = list(Product.objects.filter(is_active=True).order_by("display_order", "name"))
        self.fields["product"].choices = [
            (str(product.pk), f"{product.name} (¥{product.unit_price_ex_tax:,})")
            for product in products
        ]
        if products:
            self.fields["product"].initial = str(products[0].pk)


class ExtendForm(forms.Form):
    extension_minutes = forms.TypedChoiceField(
        label="延長時間",
        choices=((30, "30分"), (60, "60分"), (90, "90分")),
        coerce=int,
        initial=30,
    )


class DiscountForm(forms.Form):
    discount_amount = forms.IntegerField(min_value=0, required=True, label="値引き額")
    reason_category = forms.ChoiceField(choices=SalesDiscount.ReasonCategory.choices, label="理由区分", required=True)
    reason_text = forms.CharField(max_length=255, required=False, label="理由詳細")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("discount_amount") is None:
            self.add_error("discount_amount", "値引き額を入力してください。")
        if not cleaned.get("reason_category"):
            self.add_error("reason_category", "理由区分を選択してください。")
        if cleaned.get("reason_category") == SalesDiscount.ReasonCategory.OTHER and not cleaned.get("reason_text"):
            self.add_error("reason_text", "理由区分がその他の場合は理由詳細を入力してください。")
        return cleaned


class CheckoutForm(forms.Form):
    cash_amount = forms.IntegerField(min_value=0, initial=0, label="現金")
    card_amount = forms.IntegerField(min_value=0, initial=0, label="カード")
    apply_customer_card_fee = forms.BooleanField(required=False, initial=False, label="顧客向けカード手数料を加算")


class CancelSlipForm(forms.Form):
    reason = forms.CharField(max_length=255, label="取消理由")


class SeatingAssignmentForm(forms.Form):
    employee = forms.ModelChoiceField(
        queryset=EmployeeProfile.objects.filter(is_active=True, employee_type=EmployeeProfile.EmployeeType.CAST).order_by("display_name"),
        label="キャスト",
    )
