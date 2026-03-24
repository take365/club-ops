from datetime import time

from django.core.management.base import BaseCommand

from masters.models import ExpenseCategory, OptionPrice, Product, RatePlan, TableMaster


class Command(BaseCommand):
    help = "Seed default master data from the current design."

    def handle(self, *args, **options):
        rate_plans = [
            {"name": "20:00 セット", "start_time": time(20, 0), "amount_ex_tax": 4000, "duration_minutes": 60},
            {"name": "22:00 セット", "start_time": time(22, 0), "amount_ex_tax": 5000, "duration_minutes": 60},
            {"name": "24:00 セット", "start_time": time(0, 0), "amount_ex_tax": 6000, "duration_minutes": 60},
        ]
        option_prices = [
            {"option_type": OptionPrice.OptionType.DOUHAN, "name": "同伴料金", "amount_ex_tax": 4000},
            {"option_type": OptionPrice.OptionType.HONSHI, "name": "本指名", "amount_ex_tax": 1500},
            {"option_type": OptionPrice.OptionType.JONAI, "name": "場内指名", "amount_ex_tax": 500},
        ]
        tables = [
            {"table_code": "A1", "display_order": 1},
            {"table_code": "A2", "display_order": 2},
            {"table_code": "B1", "display_order": 3},
            {"table_code": "VIP1", "display_order": 4},
        ]
        products = [
            {
                "product_code": "DR001",
                "name": "ハウスドリンク",
                "product_category": Product.ProductCategory.DRINK,
                "back_category": Product.BackCategory.FD_BACK,
                "unit_price_ex_tax": 1000,
                "is_back_target": True,
                "display_order": 1,
            },
            {
                "product_code": "DR002",
                "name": "キャストドリンク",
                "product_category": Product.ProductCategory.DRINK,
                "back_category": Product.BackCategory.FD_BACK,
                "unit_price_ex_tax": 1500,
                "is_back_target": True,
                "display_order": 2,
            },
            {
                "product_code": "DR003",
                "name": "氷",
                "product_category": Product.ProductCategory.OTHER,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 500,
                "is_back_target": False,
                "display_order": 3,
            },
            {
                "product_code": "DR004",
                "name": "緑茶",
                "product_category": Product.ProductCategory.OTHER,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 800,
                "is_back_target": False,
                "display_order": 4,
            },
            {
                "product_code": "DR005",
                "name": "ウーロン茶",
                "product_category": Product.ProductCategory.OTHER,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 800,
                "is_back_target": False,
                "display_order": 5,
            },
            {
                "product_code": "BT001",
                "name": "鏡月",
                "product_category": Product.ProductCategory.BOTTLE,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 8000,
                "is_back_target": False,
                "display_order": 10,
            },
            {
                "product_code": "BT002",
                "name": "黒霧島",
                "product_category": Product.ProductCategory.BOTTLE,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 10000,
                "is_back_target": False,
                "display_order": 11,
            },
            {
                "product_code": "BT003",
                "name": "吉四六",
                "product_category": Product.ProductCategory.BOTTLE,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 12000,
                "is_back_target": False,
                "display_order": 12,
            },
            {
                "product_code": "CH001",
                "name": "モエ・エ・シャンドン",
                "product_category": Product.ProductCategory.BOTTLE,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 25000,
                "is_back_target": False,
                "display_order": 20,
            },
            {
                "product_code": "CH002",
                "name": "ドン・ペリニヨン",
                "product_category": Product.ProductCategory.BOTTLE,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 60000,
                "is_back_target": False,
                "display_order": 21,
            },
            {
                "product_code": "FD001",
                "name": "ミックスナッツ",
                "product_category": Product.ProductCategory.FOOD,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 1200,
                "is_back_target": False,
                "display_order": 30,
            },
            {
                "product_code": "FD002",
                "name": "チョコ盛り",
                "product_category": Product.ProductCategory.FOOD,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 1500,
                "is_back_target": False,
                "display_order": 31,
            },
            {
                "product_code": "FD003",
                "name": "チーズ盛り",
                "product_category": Product.ProductCategory.FOOD,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 1800,
                "is_back_target": False,
                "display_order": 32,
            },
            {
                "product_code": "FD004",
                "name": "からあげ",
                "product_category": Product.ProductCategory.FOOD,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 2000,
                "is_back_target": False,
                "display_order": 33,
            },
            {
                "product_code": "FD005",
                "name": "フルーツ盛り",
                "product_category": Product.ProductCategory.FOOD,
                "back_category": Product.BackCategory.NO_BACK,
                "unit_price_ex_tax": 3500,
                "is_back_target": False,
                "display_order": 34,
            },
        ]
        expense_categories = [
            {"code": "EXP_PURCHASE", "name": "仕入れ", "level": ExpenseCategory.CategoryLevel.PRIMARY, "parent_code": None, "mapped_cashbook_category": "purchase", "display_order": 1},
            {"code": "EXP_TAX", "name": "税金", "level": ExpenseCategory.CategoryLevel.PRIMARY, "parent_code": None, "mapped_cashbook_category": "tax", "display_order": 2},
            {"code": "EXP_MISC", "name": "雑費", "level": ExpenseCategory.CategoryLevel.PRIMARY, "parent_code": None, "mapped_cashbook_category": "misc", "display_order": 3},
            {"code": "EXP_PURCHASE_ALCOHOL", "name": "酒", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_PURCHASE", "mapped_cashbook_category": "purchase", "display_order": 10},
            {"code": "EXP_PURCHASE_FOOD", "name": "食品", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_PURCHASE", "mapped_cashbook_category": "purchase", "display_order": 11},
            {"code": "EXP_PURCHASE_DELIVERY", "name": "出前", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_PURCHASE", "mapped_cashbook_category": "purchase", "display_order": 12},
            {"code": "EXP_PURCHASE_SUPPLY", "name": "備品", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_PURCHASE", "mapped_cashbook_category": "purchase", "display_order": 13},
            {"code": "EXP_TAX_STAMP", "name": "印紙", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_TAX", "mapped_cashbook_category": "tax", "display_order": 20},
            {"code": "EXP_TAX_VEHICLE", "name": "車両", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_TAX", "mapped_cashbook_category": "tax", "display_order": 21},
            {"code": "EXP_TAX_OTHER", "name": "その他税金", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_TAX", "mapped_cashbook_category": "tax", "display_order": 22},
            {"code": "EXP_MISC_HAIRLIST", "name": "ヘアリスト代", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_MISC", "mapped_cashbook_category": "misc", "display_order": 30},
            {"code": "EXP_MISC_CONSUMABLE", "name": "消耗品", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_MISC", "mapped_cashbook_category": "misc", "display_order": 31},
            {"code": "EXP_MISC_TRANSPORT", "name": "交通費", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_MISC", "mapped_cashbook_category": "misc", "display_order": 32},
            {"code": "EXP_MISC_OTHER", "name": "その他雑費", "level": ExpenseCategory.CategoryLevel.SECONDARY, "parent_code": "EXP_MISC", "mapped_cashbook_category": "misc", "display_order": 33},
        ]
        for payload in rate_plans:
            RatePlan.objects.update_or_create(
                start_time=payload["start_time"],
                defaults=payload,
            )
        for payload in option_prices:
            OptionPrice.objects.update_or_create(
                option_type=payload["option_type"],
                defaults=payload,
            )
        for payload in tables:
            TableMaster.objects.update_or_create(
                table_code=payload["table_code"],
                defaults=payload,
            )
        for payload in products:
            Product.objects.update_or_create(
                product_code=payload["product_code"],
                defaults=payload,
            )
        expense_category_map = {}
        for payload in expense_categories:
            parent_code = payload.pop("parent_code")
            obj, _ = ExpenseCategory.objects.update_or_create(
                code=payload["code"],
                defaults={
                    **payload,
                    "parent": expense_category_map.get(parent_code) if parent_code else None,
                },
            )
            expense_category_map[obj.code] = obj
        self.stdout.write(self.style.SUCCESS("Initial master data seeded."))
