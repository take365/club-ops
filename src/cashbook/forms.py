from django import forms
from masters.models import EmployeeProfile, ExpenseCategory

from .models import CashCollection, CashPreparation, DailyPayout, EmployeeAdvance, EmployeeDeduction, ExpenseRecord


class DailyPayoutForm(forms.Form):
    employee = forms.ModelChoiceField(queryset=EmployeeProfile.objects.filter(is_active=True).order_by("display_name"))
    requested_amount = forms.IntegerField(min_value=1, label="申請額")
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="備考")


class EmployeeAdvanceForm(forms.Form):
    employee = forms.ModelChoiceField(queryset=EmployeeProfile.objects.filter(is_active=True).order_by("display_name"))
    amount = forms.IntegerField(min_value=1, label="金額")
    funding_source = forms.ChoiceField(choices=EmployeeAdvance.FundingSource.choices, label="出金元")
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="備考")


class EmployeeDeductionForm(forms.Form):
    employee = forms.ModelChoiceField(queryset=EmployeeProfile.objects.filter(is_active=True).order_by("display_name"))
    deduction_type = forms.ChoiceField(choices=EmployeeDeduction.DeductionType.choices, label="種別")
    amount = forms.IntegerField(min_value=1, label="金額")
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="備考")

    def clean(self):
        cleaned_data = super().clean()
        deduction_type = cleaned_data.get("deduction_type")
        remarks = (cleaned_data.get("remarks") or "").strip()
        if deduction_type == EmployeeDeduction.DeductionType.OTHER and not remarks:
            self.add_error("remarks", "その他の場合は備考を入力してください。")
        return cleaned_data


class ExpenseRecordForm(forms.Form):
    category = forms.ChoiceField(choices=ExpenseRecord.Category.choices, label="区分")
    expense_subcategory = forms.ModelChoiceField(
        queryset=ExpenseCategory.objects.filter(is_active=True, level=ExpenseCategory.CategoryLevel.SECONDARY).select_related("parent").order_by("parent__display_order", "display_order", "name"),
        label="内訳",
    )
    amount = forms.IntegerField(min_value=1, label="金額")
    payment_method = forms.ChoiceField(choices=ExpenseRecord.PaymentMethod.choices, label="支払方法")
    description = forms.CharField(max_length=255, required=False, label="内容")

    def clean(self):
        cleaned_data = super().clean()
        subcategory = cleaned_data.get("expense_subcategory")
        category = cleaned_data.get("category")
        if subcategory and category and subcategory.mapped_cashbook_category != category:
            self.add_error("expense_subcategory", "区分と内訳が一致していません。")
        return cleaned_data


class CashClosingForm(forms.Form):
    opening_cash_amount = forms.IntegerField(min_value=0, label="レジ準備金")
    actual_cash_amount = forms.IntegerField(min_value=0, label="実際有高")
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="備考")


class CashPreparationForm(forms.Form):
    opening_cash_amount = forms.IntegerField(min_value=0, label="レジ準備金")
    remarks = forms.CharField(required=False, max_length=255, label="備考")


class CashCollectionForm(forms.Form):
    collection_type = forms.ChoiceField(choices=CashCollection.CollectionType.choices, label="内容")
    amount = forms.IntegerField(min_value=1, label="金額")
    remarks = forms.CharField(required=False, max_length=255, label="備考")

    def clean(self):
        cleaned_data = super().clean()
        collection_type = cleaned_data.get("collection_type")
        remarks = (cleaned_data.get("remarks") or "").strip()
        if collection_type == CashCollection.CollectionType.OTHER and not remarks:
            self.add_error("remarks", "その他の場合は備考を入力してください。")
        return cleaned_data
