from django import forms
from django.utils import timezone

from .models import PayrollBatch


class PayrollBatchCreateForm(forms.Form):
    period_type = forms.ChoiceField(choices=PayrollBatch.PeriodType.choices, label="締め区分")
    period_start = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), label="開始日")
    period_end = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), label="終了日")
    payment_date = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}), label="支給日")


class PayrollBatchConfirmForm(forms.Form):
    confirm = forms.BooleanField(required=True, label="確定する")
