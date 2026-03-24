from django.conf import settings
from django.db import models

from core.models import ActiveFlagModel, TimeStampedModel


class EmployeeProfile(TimeStampedModel, ActiveFlagModel):
    class EmployeeType(models.TextChoices):
        CAST = "cast", "キャスト"
        BOY = "boy", "黒服"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="employee_profiles",
    )
    employee_code = models.CharField(max_length=30, unique=True)
    employee_type = models.CharField(max_length=20, choices=EmployeeType.choices)
    real_name = models.CharField(max_length=100)
    display_name = models.CharField(max_length=100)
    display_order = models.PositiveIntegerField(default=0)
    base_hourly_wage = models.PositiveIntegerField()
    joined_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["employee_type", "display_order", "employee_code", "display_name"]

    def __str__(self):
        return self.display_name


class CastProfile(TimeStampedModel):
    employee = models.OneToOneField(EmployeeProfile, on_delete=models.CASCADE, related_name="cast_profile")
    sales_guarantee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    back_fee_food_drink = models.PositiveIntegerField(default=0)
    back_fee_honshi = models.PositiveIntegerField(default=0)
    back_fee_douhan = models.PositiveIntegerField(default=0)
    remarks = models.TextField(blank=True)

    def __str__(self):
        return f"CastProfile({self.employee})"


class BoyProfile(TimeStampedModel):
    employee = models.OneToOneField(EmployeeProfile, on_delete=models.CASCADE, related_name="boy_profile")
    remarks = models.TextField(blank=True)

    def __str__(self):
        return f"BoyProfile({self.employee})"


class TableMaster(TimeStampedModel, ActiveFlagModel):
    table_code = models.CharField(max_length=30, unique=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "table_code"]

    def __str__(self):
        return self.table_code


class RatePlan(TimeStampedModel, ActiveFlagModel):
    name = models.CharField(max_length=100)
    start_time = models.TimeField()
    amount_ex_tax = models.PositiveIntegerField()
    duration_minutes = models.PositiveIntegerField()

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return self.name


class OptionPrice(TimeStampedModel, ActiveFlagModel):
    class OptionType(models.TextChoices):
        DOUHAN = "douhan", "同伴"
        HONSHI = "honshi", "本指名"
        JONAI = "jonai", "場内指名"

    option_type = models.CharField(max_length=30, choices=OptionType.choices, unique=True)
    name = models.CharField(max_length=100)
    amount_ex_tax = models.PositiveIntegerField()

    def __str__(self):
        return self.name


class Product(TimeStampedModel, ActiveFlagModel):
    class ProductCategory(models.TextChoices):
        DRINK = "drink", "ドリンク"
        BOTTLE = "bottle", "ボトル"
        FOOD = "food", "フード"
        OTHER = "other", "その他"

    class BackCategory(models.TextChoices):
        FD_BACK = "fd_back", "FDバック"
        NO_BACK = "no_back", "バックなし"

    product_code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)
    product_category = models.CharField(max_length=30, choices=ProductCategory.choices)
    back_category = models.CharField(max_length=30, choices=BackCategory.choices, blank=True)
    unit_price_ex_tax = models.PositiveIntegerField()
    is_back_target = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class ExpenseCategory(TimeStampedModel, ActiveFlagModel):
    class CategoryLevel(models.TextChoices):
        PRIMARY = "primary", "大区分"
        SECONDARY = "secondary", "内訳"

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)
    level = models.CharField(max_length=20, choices=CategoryLevel.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    mapped_cashbook_category = models.CharField(
        max_length=30,
        choices=(
            ("purchase", "仕入れ"),
            ("tax", "税金"),
            ("misc", "雑費"),
        ),
    )
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["level", "display_order", "name"]

    def __str__(self):
        return self.name
