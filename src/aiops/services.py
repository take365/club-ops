from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from urllib import error as urllib_error
from urllib import request as urllib_request
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction

from attendance.models import AttendanceRecord, EmployeeStatusLog
from cashbook.models import CashCollection, DailyPayout, EmployeeAdvance, EmployeeDeduction, ExpenseRecord
from cashbook.services import DailyPayoutService
from core.exceptions import ValidationError
from core.services import BusinessDateService, NowService
from masters.models import EmployeeProfile, ExpenseCategory, Product, TableMaster
from sales.models import SalesSlip
from sales.services import ExtensionService, SeatingService, SlipBuilderService

from .models import UserAIAssistantSetting

logger = logging.getLogger(__name__)


def _debug_log_path():
    return Path(settings.BASE_DIR).parent / "logs" / "aiops_debug.jsonl"


def _write_debug_log(event_type: str, payload: dict):
    path = _debug_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "logged_at": datetime.now().isoformat(),
        "event_type": event_type,
        **payload,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _normalize_text(value: str) -> str:
    return (value or "").strip().replace("　", " ")


def _normalize_lookup_text(value: str) -> str:
    normalized = _normalize_text(value).lower()
    normalized = normalized.replace(" ", "")
    normalized = normalized.replace("番席", "番").replace("席", "")
    normalized = normalized.replace("テーブル", "")
    normalized = normalized.replace("vip", "vip")
    normalized = normalized.replace("ピップ", "vip")
    normalized = normalized.replace("びっぷ", "vip")
    normalized = normalized.replace("ブイアイピー", "vip")
    return normalized


def _clean_assistant_text(value: str) -> str:
    text = (value or "").strip()
    text = re.sub(r"（\s*従業員ID[^）]*）", "", text)
    text = re.sub(r"\(\s*従業員ID[^)]*\)", "", text)
    text = re.sub(r"続けて何をしますか。*$", "", text)
    text = re.sub(r"続けて.*$", "", text)
    text = re.sub(r"（例：[^）]*）", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" 。") + ("。" if text else "")


def _ensure_confirmation_reply(value: str) -> str:
    text = (value or "").strip().rstrip("。")
    if not text:
        return "この内容で実行してよろしいですか？"
    if re.search(r"(ですか|ますか|でしょうか|よろしいですか|よろしいでしょうか)[？?。]?$", text):
        return re.sub(r"[。？?]+$", "", text) + "？"
    return f"{text}でよろしいですか？"


def _normalize_number_text(value: str) -> int | None:
    if not value:
        return None
    normalized = (
        value.replace(",", "")
        .replace("円", "")
        .replace("名", "")
        .replace("本", "")
        .replace("杯", "")
        .replace("分", "")
    )
    match = re.search(r"(\d+)(万)?", normalized)
    if not match:
        return None
    amount = int(match.group(1))
    if match.group(2):
        amount *= 10000
    return amount


def _table_aliases(table_code: str):
    code = table_code.strip().upper()
    aliases = {code, code.replace(" ", "")}
    compact = code.replace(" ", "")
    match = re.match(r"([A-Z]+)(\d+)$", compact)
    if match:
        prefix = match.group(1)
        number = match.group(2)
        aliases.update(
            {
                f"{prefix} {number}",
                f"{prefix}{number}番",
                f"{prefix} {number}番",
                f"{number}番",
                number,
            }
        )
        if prefix == "VIP":
            aliases.update(
                {
                    f"VIP{number}",
                    f"VIP {number}",
                    f"VIP{number}番",
                    f"VIP {number}番",
                    f"ピップ{number}",
                    f"ピップ {number}",
                    f"ピップ{number}番",
                    f"ピップ {number}番",
                }
            )
    return sorted(aliases)


def _find_table_candidate(*, text: str):
    raw_text = _normalize_text(text)
    normalized_text = _normalize_lookup_text(text)
    candidates = [
        {
            "id": table.id,
            "name": table.table_code,
            "aliases": _table_aliases(table.table_code),
        }
        for table in TableMaster.objects.filter(is_active=True).order_by("display_order", "table_code")
    ]

    vip_candidates = [candidate for candidate in candidates if _normalize_lookup_text(candidate["name"]).startswith("vip")]
    if "vip" in normalized_text:
        for candidate in vip_candidates:
            for alias in candidate["aliases"]:
                alias_key = _normalize_lookup_text(alias)
                if alias_key.startswith("vip") and alias_key in normalized_text:
                    return candidate
        if len(vip_candidates) == 1:
            return vip_candidates[0]

    compact_text = raw_text.upper().replace(" ", "")
    for candidate in candidates:
        code = candidate["name"].upper().replace(" ", "")
        if code and code in compact_text:
            return candidate

    numbered_mentions = set()
    for match in re.finditer(r"(?<!\d)(\d+)\s*番(?!\d)", raw_text):
        numbered_mentions.add(match.group(1))
    if numbered_mentions:
        for candidate in candidates:
            compact_code = candidate["name"].upper().replace(" ", "")
            suffix_match = re.match(r"[A-Z]+(\d+)$", compact_code)
            if suffix_match and suffix_match.group(1) in numbered_mentions:
                return candidate
    return None


def _find_first_matching_name(*, text: str, candidates):
    lowered = _normalize_lookup_text(text)
    for candidate in candidates:
        aliases = candidate.get("aliases") or [candidate["name"]]
        for alias in aliases:
            if _normalize_lookup_text(alias) in lowered:
                return candidate
    return None


@dataclass
class InterpretedAction:
    scope: str
    action_type: str
    summary: str
    reply: str
    payload: dict
    confidence: float = 0.0
    needs_confirmation: bool = True
    ambiguities: list[str] | None = None
    executable: bool = False
    blocked_reason: str = ""

    def as_dict(self):
        return {
            "scope": self.scope,
            "action_type": self.action_type,
            "summary": self.summary,
            "reply": self.reply,
            "payload": self.payload,
            "confidence": self.confidence,
            "needs_confirmation": self.needs_confirmation,
            "ambiguities": self.ambiguities or [],
            "executable": self.executable,
            "blocked_reason": self.blocked_reason,
        }


class AISettingService:
    @classmethod
    def get_for_user(cls, user):
        setting, _created = UserAIAssistantSetting.objects.get_or_create(user=user)
        return setting


class AIAccessService:
    @classmethod
    def is_black_staff_target(cls, user):
        if not user.is_authenticated:
            return False
        return not user.groups.filter(name="cast").exists()

    @classmethod
    def assistant_available_for_path(cls, *, user, path):
        if not cls.is_black_staff_target(user):
            return False
        return path.startswith("/sales/floor/")


class AIInterpreterService:
    @classmethod
    def interpret(cls, *, user, scope, message, history=None):
        action, _debug = cls.interpret_with_debug(user=user, scope=scope, message=message, history=history)
        return action

    @classmethod
    def interpret_with_debug(cls, *, user, scope, message, history=None):
        started = time.perf_counter()
        debug = {
            "scope": scope,
            "used_llm": False,
            "fallback_used": False,
            "llm_ms": 0,
            "total_ms": 0,
        }
        normalized = _normalize_text(message)
        if not normalized:
            raise ValidationError("指示が空です。")
        llm_action, llm_debug = cls._interpret_with_llm(
            user=user,
            scope=scope,
            message=normalized,
            history=history or [],
        )
        debug.update(llm_debug)
        if llm_action is not None:
            debug["total_ms"] = round((time.perf_counter() - started) * 1000, 1)
            return llm_action, debug
        debug["fallback_used"] = True
        if scope == "floor":
            action = cls._interpret_floor(message=normalized)
            debug["total_ms"] = round((time.perf_counter() - started) * 1000, 1)
            return action, debug
        if scope == "cashbook":
            action = cls._interpret_cashbook(message=normalized)
            debug["total_ms"] = round((time.perf_counter() - started) * 1000, 1)
            return action, debug
        raise ValidationError("AI操作の対象画面ではありません。")

    @classmethod
    def _interpret_with_llm(cls, *, user, scope, message, history):
        if not settings.OPENAI_API_KEY:
            return None, {"used_llm": False, "llm_ms": 0}
        started = time.perf_counter()
        try:
            action = cls._call_openai_interpreter(user=user, scope=scope, message=message, history=history)
            return action, {
                "used_llm": True,
                "llm_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM interpret failed, falling back to rules: %s", exc)
            return None, {
                "used_llm": True,
                "llm_ms": round((time.perf_counter() - started) * 1000, 1),
                "llm_error": str(exc),
            }

    @classmethod
    def _call_openai_interpreter(cls, *, user, scope, message, history):
        setting = AISettingService.get_for_user(user)
        context_payload = cls._build_context_payload(scope=scope)
        normalized_history = []
        for item in history or []:
            role = item.get("role")
            content = _normalize_text(item.get("content", ""))
            if role not in {"user", "assistant"} or not content:
                continue
            normalized_history.append({"role": role, "content": content})
        normalized_history = normalized_history[-8:]
        schema = {
            "name": "club_ai_action",
            "schema": {
                "type": "object",
                "additionalProperties": False,
                        "properties": {
                            "action_type": {
                                "type": "string",
                                "enum": [
                                    "create_slip",
                                    "add_product_item",
                                    "add_seating_assignment",
                                    "extend_slip",
                                    "answer",
                                    "reject",
                                    "create_cash_collection",
                                    "create_daily_payout",
                                    "create_employee_advance",
                                    "create_employee_deduction",
                                    "create_expense",
                                    "clarify",
                                ],
                            },
                            "summary": {"type": "string"},
                            "reply": {"type": "string"},
                            "confidence": {"type": "number"},
                            "needs_confirmation": {"type": "boolean"},
                            "executable": {"type": "boolean"},
                            "blocked_reason": {"type": "string"},
                            "ambiguities": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                    "payload": {"type": "object"},
                },
                "required": [
                    "action_type",
                    "summary",
                    "reply",
                    "confidence",
                    "needs_confirmation",
                    "executable",
                    "blocked_reason",
                    "ambiguities",
                    "payload",
                ],
            },
        }
        system_prompt = (
            "あなたはキャバクラ店舗の黒服補佐AIです。"
            "入力は音声認識後のテキストなので誤変換を含みます。"
            "現在画面で許可された操作だけを選び、候補一覧にない卓・商品・従業員・区分は作らないでください。"
            "会計確定、取消、削除、マスタ変更は対象外です。"
            "曖昧なら action_type=clarify を返してください。"
            "参照だけの問いは action_type=answer を返してください。"
            "対象外や危険操作は action_type=reject を返してください。"
            "実行可能なときだけ executable=true にしてください。"
            "返答は短く業務的にしてください。"
            "reply は1文だけ、summary も短くしてください。"
            "実行可能で needs_confirmation=true のときは、reply を確認用の疑問形にしてください。"
            "reply を過去形にしないでください。"
            "氏名は名前だけを使い、従業員IDや補足説明は出さないでください。"
            "『続けて何をしますか』のような案内は不要です。"
            "JSON 以外は返さないでください。"
        )
        user_prompt = {
            "scope": scope,
            "message": message,
            "conversation_history": normalized_history,
            "personal_instruction": setting.personal_instruction,
            "speech_hint": {
                "engine": setting.speech_recognition_engine,
                "note": "VIPはピップ、モエは萌え、番号や卓名は揺れる可能性があります。",
            },
            "context": context_payload,
        }
        request_body = {
            "model": settings.AI_INTERPRETER_MODEL,
            "reasoning_effort": settings.AI_INTERPRETER_REASONING_EFFORT,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": schema,
            },
        }
        if setting.debug_logging_enabled:
            _write_debug_log(
                "openai_interpret_request",
                {
                    "user_id": user.id,
                    "username": user.username,
                    "scope": scope,
                    "message": message,
                    "model": settings.AI_INTERPRETER_MODEL,
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "request_body": request_body,
                },
            )
        req = urllib_request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib_error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            if setting.debug_logging_enabled:
                _write_debug_log(
                    "openai_interpret_error",
                    {
                        "user_id": user.id,
                        "username": user.username,
                        "scope": scope,
                        "message": message,
                        "error": detail,
                    },
                )
            raise RuntimeError(f"OpenAI API error: {detail}") from exc
        content = payload["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if setting.debug_logging_enabled:
            _write_debug_log(
                "openai_interpret_response",
                {
                    "user_id": user.id,
                    "username": user.username,
                    "scope": scope,
                    "message": message,
                    "raw_response": payload,
                    "parsed_response": parsed,
                },
            )
        reply = _clean_assistant_text(parsed["reply"])
        needs_confirmation = bool(parsed.get("needs_confirmation", True))
        executable = bool(parsed.get("executable", False))
        if executable and needs_confirmation:
            reply = _ensure_confirmation_reply(reply)
        return InterpretedAction(
            scope=scope,
            action_type=parsed["action_type"],
            summary=_clean_assistant_text(parsed["summary"]),
            reply=reply,
            payload=parsed.get("payload") or {},
            confidence=float(parsed.get("confidence") or 0),
            needs_confirmation=needs_confirmation,
            ambiguities=parsed.get("ambiguities") or [],
            executable=executable,
            blocked_reason=_clean_assistant_text(parsed.get("blocked_reason", "")) if parsed.get("blocked_reason") else "",
        )

    @classmethod
    def _build_context_payload(cls, *, scope):
        business_date = BusinessDateService.resolve()
        if scope == "floor":
            open_slips = (
                SalesSlip.objects.filter(status=SalesSlip.Status.OPEN)
                .select_related("table")
                .prefetch_related("seating_assignments__employee")
                .order_by("table__display_order", "table__table_code")
            )
            open_tables = []
            open_table_ids = set()
            for slip in open_slips:
                open_table_ids.add(slip.table_id)
                open_tables.append(
                    {
                        "table_id": slip.table_id,
                        "table_code": slip.table.table_code,
                        "guest_count": slip.guest_count,
                        "remaining_minutes": max(int(((slip.planned_end_at or slip.started_at) - NowService.now()).total_seconds() // 60), 0),
                        "casts": [
                            assignment.employee.display_name
                            for assignment in slip.seating_assignments.all()
                            if assignment.unassigned_at is None
                        ],
                    }
                )
            empty_tables = [
                {"table_id": table.id, "table_code": table.table_code}
                for table in TableMaster.objects.filter(is_active=True).order_by("display_order", "table_code")
                if table.id not in open_table_ids
            ]
            products = [
                {
                    "product_id": product.id,
                    "name": product.name,
                    "category": product.get_product_category_display(),
                    "price": product.unit_price_ex_tax,
                }
                for product in Product.objects.filter(is_active=True).order_by("display_order", "name")
            ]
            cast_states = []
            active_logs = {
                log.employee_id: log
                for log in EmployeeStatusLog.objects.filter(
                    business_date=business_date,
                    ended_at__isnull=True,
                    employee__employee_type=EmployeeProfile.EmployeeType.CAST,
                    employee__is_active=True,
                ).select_related("employee")
            }
            for employee in EmployeeProfile.objects.filter(
                employee_type=EmployeeProfile.EmployeeType.CAST,
                is_active=True,
            ).order_by("display_order", "display_name"):
                log = active_logs.get(employee.id)
                cast_states.append(
                    {
                        "employee_id": employee.id,
                        "name": employee.display_name,
                        "status": log.get_status_display() if log else "未出勤",
                    }
                )
            return {
                "open_tables": open_tables,
                "empty_tables": empty_tables,
                "products": products,
                "casts": cast_states,
            }
        if scope == "cashbook":
            employees = [
                {
                    "employee_id": employee.id,
                    "name": employee.display_name,
                    "employee_type": employee.get_employee_type_display(),
                }
                for employee in EmployeeProfile.objects.filter(is_active=True).order_by("employee_type", "display_order", "display_name")
            ]
            expense_subcategories = [
                {
                    "subcategory_id": category.id,
                    "name": category.name,
                    "parent": category.parent.name if category.parent else "",
                    "mapped_cashbook_category": category.mapped_cashbook_category,
                }
                for category in ExpenseCategory.objects.filter(
                    is_active=True,
                    level=ExpenseCategory.CategoryLevel.SECONDARY,
                ).select_related("parent").order_by("display_order", "name")
            ]
            return {
                "employees": employees,
                "cash_collection_types": [
                    {"value": value, "label": label} for value, label in CashCollection.CollectionType.choices
                ],
                "deduction_types": [
                    {"value": value, "label": label} for value, label in EmployeeDeduction.DeductionType.choices
                ],
                "expense_subcategories": expense_subcategories,
            }
        return {}

    @classmethod
    def _interpret_floor(cls, *, message):
        if any(keyword in message for keyword in ["会計", "精算", "チェック", "取消", "キャンセル"]):
            return InterpretedAction(
                scope="floor",
                action_type="reject",
                summary="この操作はAI対象外",
                reply="会計や取消はAI対象外です。",
                payload={},
                confidence=0.9,
                executable=False,
                blocked_reason="会計や取消はAI対象外です。",
            )
        if any(keyword in message for keyword in ["未出勤", "誰が", "一覧", "教えて", "確認"]):
            return InterpretedAction(
                scope="floor",
                action_type="answer",
                summary="参照のみ",
                reply="確認のみの返答です。",
                payload={},
                confidence=0.7,
                executable=False,
            )
        table = _find_table_candidate(text=message)
        if table is None:
            raise ValidationError("卓が特定できません。A1や4番のように含めてください。")

        if "延長" in message:
            minutes = 60 if "60" in message or "1時間" in message else 30
            return InterpretedAction(
                scope="floor",
                action_type="extend_slip",
                summary=f"{table['name']} を {minutes}分延長",
                reply=f"{table['name']} を {minutes}分延長します。",
                payload={"table_id": table["id"], "extension_minutes": minutes},
                confidence=0.7,
                executable=True,
            )

        if "新規" in message or "受付" in message:
            guest_count = _normalize_number_text(message) or 1
            initial_set_count = 2 if "2時間" in message else 1
            return InterpretedAction(
                scope="floor",
                action_type="create_slip",
                summary=f"{table['name']} に {guest_count}名で新規受付",
                reply=f"{table['name']} の新規受付を {guest_count}名で登録します。",
                payload={
                    "table_id": table["id"],
                    "guest_count": guest_count,
                    "initial_set_count": initial_set_count,
                },
                confidence=0.7,
                executable=True,
            )

        if "キャスト" in message or "追加" in message or "つけ" in message:
            employees = [
                {"id": employee.id, "name": employee.display_name}
                for employee in EmployeeProfile.objects.filter(
                    is_active=True,
                    employee_type=EmployeeProfile.EmployeeType.CAST,
                ).order_by("display_order", "display_name")
            ]
            employee = _find_first_matching_name(text=message, candidates=employees)
            if employee:
                return InterpretedAction(
                    scope="floor",
                    action_type="add_seating_assignment",
                    summary=f"{table['name']} に {employee['name']} を接客追加",
                    reply=f"{table['name']} に {employee['name']} を追加します。",
                    payload={
                        "table_id": table["id"],
                        "employee_id": employee["id"],
                    },
                    confidence=0.7,
                    executable=True,
                )

        products = [
            {"id": product.id, "name": product.name}
            for product in Product.objects.filter(is_active=True).order_by("display_order", "name")
        ]
        product = _find_first_matching_name(text=message, candidates=products)
        if product:
            quantity = _normalize_number_text(message) or 1
            employees = [
                {"id": employee.id, "name": employee.display_name}
                for employee in EmployeeProfile.objects.filter(
                    is_active=True,
                    employee_type=EmployeeProfile.EmployeeType.CAST,
                ).order_by("display_order", "display_name")
            ]
            employee = _find_first_matching_name(text=message, candidates=employees)
            target_label = f" / 対象 {employee['name']}" if employee else ""
            return InterpretedAction(
                scope="floor",
                action_type="add_product_item",
                summary=f"{table['name']} に {product['name']} を {quantity}点追加{target_label}",
                reply=f"{table['name']} に {product['name']} を {quantity}点追加します。",
                payload={
                    "table_id": table["id"],
                    "product_id": product["id"],
                    "quantity": quantity,
                    "employee_id": employee["id"] if employee else None,
                },
                confidence=0.7,
                executable=True,
            )

        raise ValidationError("フロア管理の指示として解釈できませんでした。卓名と注文/延長/受付を含めてください。")

    @classmethod
    def _interpret_cashbook(cls, *, message):
        if "途中回収" in message or "回収" in message:
            amount = _normalize_number_text(message)
            if not amount:
                raise ValidationError("途中回収の金額が分かりません。")
            collection_type = CashCollection.CollectionType.OTHER
            if "金庫" in message:
                collection_type = CashCollection.CollectionType.SAFE_DEPOSIT
            elif "オーナー" in message:
                collection_type = CashCollection.CollectionType.OWNER_PICKUP
            remarks = message if collection_type == CashCollection.CollectionType.OTHER else ""
            label = dict(CashCollection.CollectionType.choices)[collection_type]
            return InterpretedAction(
                scope="cashbook",
                action_type="create_cash_collection",
                summary=f"{label} を ¥{amount:,} 登録",
                reply=f"{label} の途中回収を ¥{amount:,} で準備しました。",
                payload={"collection_type": collection_type, "amount": amount, "remarks": remarks},
                confidence=0.7,
            )

        employees = [
            {"id": employee.id, "name": employee.display_name}
            for employee in EmployeeProfile.objects.filter(is_active=True).order_by("display_order", "display_name")
        ]
        employee = _find_first_matching_name(text=message, candidates=employees)

        if "日払い" in message:
            amount = _normalize_number_text(message)
            if not employee or not amount:
                raise ValidationError("日払いは対象者と金額が必要です。")
            return InterpretedAction(
                scope="cashbook",
                action_type="create_daily_payout",
                summary=f"{employee['name']} の日払いを ¥{amount:,} 登録",
                reply=f"{employee['name']} の日払いを ¥{amount:,} で準備しました。",
                payload={"employee_id": employee["id"], "requested_amount": amount},
                confidence=0.7,
            )

        if "前借" in message:
            amount = _normalize_number_text(message)
            if not employee or not amount:
                raise ValidationError("前借りは対象者と金額が必要です。")
            funding_source = (
                EmployeeAdvance.FundingSource.OWNER_TRANSFER
                if "オーナー" in message or "振込" in message
                else EmployeeAdvance.FundingSource.CASH_REGISTER
            )
            return InterpretedAction(
                scope="cashbook",
                action_type="create_employee_advance",
                summary=f"{employee['name']} の前借りを ¥{amount:,} 登録",
                reply=f"{employee['name']} の前借りを ¥{amount:,} で準備しました。",
                payload={
                    "employee_id": employee["id"],
                    "amount": amount,
                    "funding_source": funding_source,
                    "remarks": "",
                },
                confidence=0.7,
            )

        if "天引" in message or "控除" in message:
            amount = _normalize_number_text(message)
            if not employee or not amount:
                raise ValidationError("天引きは対象者と金額が必要です。")
            deduction_type = EmployeeDeduction.DeductionType.OTHER
            if "ヘアメイク" in message:
                deduction_type = EmployeeDeduction.DeductionType.HAIR_MAKE
            elif "送り" in message:
                deduction_type = EmployeeDeduction.DeductionType.TRANSPORT
            elif "遅刻" in message:
                deduction_type = EmployeeDeduction.DeductionType.LATE_FEE
            remarks = message if deduction_type == EmployeeDeduction.DeductionType.OTHER else ""
            return InterpretedAction(
                scope="cashbook",
                action_type="create_employee_deduction",
                summary=f"{employee['name']} の天引きを ¥{amount:,} 登録",
                reply=f"{employee['name']} の天引きを ¥{amount:,} で準備しました。",
                payload={
                    "employee_id": employee["id"],
                    "deduction_type": deduction_type,
                    "amount": amount,
                    "remarks": remarks,
                },
                confidence=0.7,
            )

        if "経費" in message:
            amount = _normalize_number_text(message)
            if not amount:
                raise ValidationError("経費の金額が分かりません。")
            subcategories = [
                {"id": category.id, "name": category.name}
                for category in ExpenseCategory.objects.filter(level=ExpenseCategory.CategoryLevel.SECONDARY, is_active=True)
            ]
            subcategory = _find_first_matching_name(text=message, candidates=subcategories)
            if subcategory is None:
                raise ValidationError("経費の内訳が分かりません。酒や印紙のように含めてください。")
            expense_subcategory = ExpenseCategory.objects.select_related("parent").get(pk=subcategory["id"])
            payment_method = (
                ExpenseRecord.PaymentMethod.BANK_TRANSFER
                if "振込" in message
                else ExpenseRecord.PaymentMethod.CASH
            )
            return InterpretedAction(
                scope="cashbook",
                action_type="create_expense",
                summary=f"経費 {expense_subcategory.name} を ¥{amount:,} 登録",
                reply=f"経費 {expense_subcategory.name} を ¥{amount:,} で準備しました。",
                payload={
                    "category": expense_subcategory.mapped_cashbook_category,
                    "expense_subcategory_id": expense_subcategory.id,
                    "amount": amount,
                    "payment_method": payment_method,
                    "description": "",
                },
                confidence=0.7,
            )

        raise ValidationError("日次管理の指示として解釈できませんでした。途中回収、日払い、前借り、天引き、経費のいずれかを含めてください。")


class AIExecutionService:
    @classmethod
    @transaction.atomic
    def execute(cls, *, user, action_type, payload):
        payload = dict(payload or {})
        if action_type == "add_product_item":
            return cls._execute_add_product_item(user=user, payload=payload)
        if action_type == "add_seating_assignment":
            return cls._execute_add_seating_assignment(user=user, payload=payload)
        if action_type == "extend_slip":
            return cls._execute_extend_slip(user=user, payload=payload)
        if action_type == "create_slip":
            return cls._execute_create_slip(user=user, payload=payload)
        if action_type == "create_cash_collection":
            return cls._execute_create_cash_collection(user=user, payload=payload)
        if action_type == "create_daily_payout":
            return cls._execute_create_daily_payout(user=user, payload=payload)
        if action_type == "create_employee_advance":
            return cls._execute_create_employee_advance(user=user, payload=payload)
        if action_type == "create_employee_deduction":
            return cls._execute_create_employee_deduction(user=user, payload=payload)
        if action_type == "create_expense":
            return cls._execute_create_expense(user=user, payload=payload)
        raise ValidationError("実行できない操作です。")

    @classmethod
    def _find_open_slip_by_table_id(cls, table_id):
        table = TableMaster.objects.filter(pk=table_id, is_active=True).first()
        if table is None:
            raise ValidationError("卓が見つかりません。")
        slip = (
            SalesSlip.objects.filter(table=table, status=SalesSlip.Status.OPEN)
            .select_related("table")
            .order_by("-started_at", "-id")
            .first()
        )
        if slip is None:
            raise ValidationError("その卓に編集中の伝票がありません。")
        return slip

    @classmethod
    def _execute_add_product_item(cls, *, user, payload):
        from sales.services import SlipBuilderService

        slip = cls._find_open_slip_by_table_id(payload.get("table_id"))
        product = Product.objects.filter(pk=payload.get("product_id"), is_active=True).first()
        if product is None:
            raise ValidationError("商品が見つかりません。")
        employee = None
        employee_id = payload.get("employee_id")
        if employee_id:
            employee = EmployeeProfile.objects.filter(pk=employee_id, employee_type=EmployeeProfile.EmployeeType.CAST).first()
        quantity = int(payload.get("quantity") or 1)
        SlipBuilderService.add_product_item(slip=slip, product=product, quantity=quantity, employee=employee)
        return {
            "redirect_url": "/sales/floor/",
            "message": f"{slip.table.table_code} に {product.name} を追加しました。",
        }

    @classmethod
    def _execute_extend_slip(cls, *, user, payload):
        slip = cls._find_open_slip_by_table_id(payload.get("table_id"))
        minutes = int(payload.get("extension_minutes") or 30)
        ExtensionService.extend(slip=slip, extension_minutes=minutes, operated_by=user)
        return {
            "redirect_url": "/sales/floor/",
            "message": f"{slip.table.table_code} を {minutes}分延長しました。",
        }

    @classmethod
    def _execute_add_seating_assignment(cls, *, user, payload):
        slip = cls._find_open_slip_by_table_id(payload.get("table_id"))
        employee = EmployeeProfile.objects.filter(
            pk=payload.get("employee_id"),
            is_active=True,
            employee_type=EmployeeProfile.EmployeeType.CAST,
        ).first()
        if employee is None:
            raise ValidationError("キャストが見つかりません。")
        active_status = (
            EmployeeStatusLog.objects.filter(
                employee=employee,
                business_date=BusinessDateService.resolve(),
                ended_at__isnull=True,
            )
            .order_by("-started_at", "-id")
            .first()
        )
        if active_status is None or active_status.status != EmployeeStatusLog.Status.WAITING:
            raise ValidationError("そのキャストは待機中ではありません。")
        SeatingService.assign(
            slip=slip,
            employee=employee,
            assigned_at=NowService.now(),
            created_by=user,
        )
        return {
            "redirect_url": "/sales/floor/",
            "message": f"{slip.table.table_code} に {employee.display_name} を追加しました。",
        }

    @classmethod
    def _execute_create_slip(cls, *, user, payload):
        table = TableMaster.objects.filter(pk=payload.get("table_id"), is_active=True).first()
        if table is None:
            raise ValidationError("卓が見つかりません。")
        if table.sales_slips.filter(status=SalesSlip.Status.OPEN).exists():
            raise ValidationError("その卓には編集中の伝票があります。")
        guest_count = int(payload.get("guest_count") or 1)
        initial_set_count = int(payload.get("initial_set_count") or 1)
        slip = SlipBuilderService.create_slip(
            table=table,
            guest_count=guest_count,
            started_at=NowService.now(),
            created_by=user,
            initial_set_count=initial_set_count,
        )
        return {
            "redirect_url": "/sales/floor/",
            "message": f"{table.table_code} の新規受付を作成しました。",
            "slip_id": slip.id,
        }

    @classmethod
    def _execute_create_cash_collection(cls, *, user, payload):
        CashCollection.objects.create(
            business_date=BusinessDateService.resolve(),
            collection_type=payload["collection_type"],
            amount=int(payload["amount"]),
            remarks=payload.get("remarks", ""),
            created_by=user,
        )
        return {"redirect_url": "/cashbook/", "message": "途中回収を登録しました。"}

    @classmethod
    def _execute_create_daily_payout(cls, *, user, payload):
        employee = EmployeeProfile.objects.filter(pk=payload.get("employee_id"), is_active=True).first()
        if employee is None:
            raise ValidationError("対象者が見つかりません。")
        DailyPayoutService.create_payout(
            employee=employee,
            payout_date=BusinessDateService.resolve(),
            requested_amount=int(payload["requested_amount"]),
            payment_method=DailyPayout.PaymentMethod.CASH,
            created_by=user,
        )
        return {"redirect_url": "/cashbook/", "message": f"{employee.display_name} の日払いを登録しました。"}

    @classmethod
    def _execute_create_employee_advance(cls, *, user, payload):
        employee = EmployeeProfile.objects.filter(pk=payload.get("employee_id"), is_active=True).first()
        if employee is None:
            raise ValidationError("対象者が見つかりません。")
        funding_source = payload.get("funding_source") or EmployeeAdvance.FundingSource.CASH_REGISTER
        EmployeeAdvance.objects.create(
            employee=employee,
            advance_date=BusinessDateService.resolve(),
            amount=int(payload["amount"]),
            funding_source=funding_source,
            remarks=payload.get("remarks", ""),
            created_by=user,
        )
        return {"redirect_url": "/cashbook/", "message": f"{employee.display_name} の前借りを登録しました。"}

    @classmethod
    def _execute_create_employee_deduction(cls, *, user, payload):
        employee = EmployeeProfile.objects.filter(pk=payload.get("employee_id"), is_active=True).first()
        if employee is None:
            raise ValidationError("対象者が見つかりません。")
        EmployeeDeduction.objects.create(
            employee=employee,
            deduction_date=BusinessDateService.resolve(),
            deduction_type=payload["deduction_type"],
            amount=int(payload["amount"]),
            remarks=payload.get("remarks", ""),
            created_by=user,
        )
        return {"redirect_url": "/cashbook/", "message": f"{employee.display_name} の天引きを登録しました。"}

    @classmethod
    def _execute_create_expense(cls, *, user, payload):
        expense_subcategory = ExpenseCategory.objects.filter(pk=payload.get("expense_subcategory_id"), is_active=True).first()
        if expense_subcategory is None:
            raise ValidationError("経費の内訳が見つかりません。")
        category = payload.get("category") or expense_subcategory.mapped_cashbook_category
        payment_method = payload.get("payment_method") or ExpenseRecord.PaymentMethod.CASH
        ExpenseRecord.objects.create(
            expense_date=BusinessDateService.resolve(),
            category=category,
            expense_subcategory=expense_subcategory,
            amount=int(payload["amount"]),
            payment_method=payment_method,
            description=payload.get("description", ""),
            created_by=user,
        )
        return {"redirect_url": "/cashbook/", "message": f"経費 {expense_subcategory.name} を登録しました。"}
