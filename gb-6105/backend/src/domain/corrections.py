"""更正单（追溯撤销/恢复）的纯领域逻辑。

这里不依赖 FastAPI/SQLAlchemy，便于直接验证日期重叠、晚签优先和材料来源。
输入格式保持宽容：接口层接收的 JSON、数据库中规范化后的快照都可再次解析。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable

DATE_FIELDS = (
    "signed_on", "signed_date", "sign_date", "signature_date", "date_signed", "signed_at",
    "signedOn", "signedAt", "signDate",
    "签署日期", "签署时间", "签发日期", "签发时间",
)
ORDER_NO_FIELDS = (
    "order_no", "order_number", "order_code", "correction_no", "correction_order_no",
    "correction_number", "order_id", "correction_id", "correction_order_id",
    "bill_no", "document_no", "doc_no", "number", "id", "code",
    "idempotency_key", "idempotencyKey", "request_key",
    "orderNo", "orderNumber", "correctionNo", "correctionOrderNo",
    "单号", "更正单号", "更正单编号", "编号",
)
CODE_FIELDS = (
    "certificate_code", "cert_code", "certificate_number", "certificate_id",
    "cert_id", "certificate", "cert",
    "code", "certificateCode", "certificateId",
    "证书编号", "证号", "编号",
)
ACTION_FIELDS = (
    "action", "effect", "operation", "type", "status", "处理", "动作", "效力", "结论",
    "change", "kind",
)
LIST_FIELDS = (
    "items", "corrections", "entries", "records", "lines", "details",
    "明细", "更正事项", "orders",
)
DATE_LIST_FIELDS = (
    "dates", "effective_dates", "target_dates", "days", "date_list",
    "effectiveDates", "targetDates", "巡检日期", "日期",
)
START_FIELDS = (
    "start_on", "start_date", "startOn", "startDate",
    "effective_from", "effectiveFrom", "from_date", "from", "begin_on",
    "begin_date", "since", "valid_from", "validFrom",
    "生效日期", "适用开始日", "追溯开始日", "起始日期", "开始日期",
)
END_FIELDS = (
    "end_on", "end_date", "endOn", "endDate",
    "effective_to", "effectiveTo", "to_date", "to", "until",
    "valid_to", "validTo",
    "截止日期", "结束日期", "适用截止日", "追溯截止日",
)
EXACT_DATE_FIELDS = (
    "for_date", "inspection_date", "target_date", "on_date",
    "forDate", "inspectionDate", "targetDate", "onDate", "巡检日",
)
EFFECTIVE_START_FIELDS = (
    "effective_on", "effective_date", "effective_at",
    "effectiveOn", "effectiveDate", "effectiveFrom",
)
PERIOD_FIELDS = ("period", "range", "span", "validity", "date_range", "dateRange", "有效期", "区间")

REVOKE_WORDS = {
    "revoke", "revoked", "revocation", "cancel", "cancelled", "canceled",
    "withdraw", "withdrawn", "suspend", "suspended", "invalid",
    "撤销", "撤消", "吊销", "作废", "暂停",
}
RESTORE_WORDS = {
    "restore", "restored", "reinstate", "reinstated", "recover", "recovered",
    "valid", "active", "effective", "恢复", "恢复效力", "复原", "有效",
}


class CorrectionValidationError(ValueError):
    """更正单内容无法规范化。"""


@dataclass(frozen=True)
class MaterialSource:
    kind: str
    label: str
    order_no: str | None = None
    signed_on: str | None = None
    action: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "type": self.kind,
            "label": self.label,
            "name": self.label,
            "source": self.label,
            "material": self.label,
            "material_name": self.label,
            "order_no": self.order_no,
            "document_no": self.order_no,
            "reference": self.order_no,
            "id": self.order_no,
            "signed_on": self.signed_on,
            "action": self.action,
        }


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def order_fingerprint(order: dict[str, Any]) -> str:
    """计算更正单业务内容指纹；登记时间等传输元数据不参与。"""
    items = [
        {key: value for key, value in item.items() if key != "received_at"}
        for item in order.get("items", [])
    ]
    items.sort(key=lambda item: canonical_json(item))
    core = {
        "order_no": order.get("order_no"),
        "signed_on": order.get("signed_on"),
        "signed_sort": order.get("signed_sort"),
        "items": items,
    }
    return hashlib.sha256(canonical_json(core)).hexdigest()


def _first(d: dict[str, Any], fields: Iterable[str]) -> Any:
    for key in fields:
        value = d.get(key)
        if value not in (None, ""):
            return value
    return None


def _as_dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def parse_day(value: Any) -> date:
    day, _ = parse_date_value(value)
    return day


def parse_date_value(value: Any) -> tuple[date, int | None]:
    if isinstance(value, datetime):
        return value.date(), int(value.timestamp())
    if isinstance(value, date):
        return value, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if abs(number) > 10_000_000_000:  # milliseconds
            number /= 1000
        moment = datetime.fromtimestamp(number, tz=timezone.utc)
        return moment.date(), int(number)
    if not isinstance(value, str):
        raise CorrectionValidationError("日期须为 YYYY-MM-DD、ISO 时间或时间戳")
    text = value.strip()
    if re.fullmatch(r"\d{8}", text):
        return datetime.strptime(text, "%Y%m%d").date(), None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        try:
            return date.fromisoformat(text[:10]), None
        except ValueError:
            raise CorrectionValidationError("日期须用 YYYY-MM-DD") from exc
    timestamp = int(parsed.timestamp())
    return parsed.date(), timestamp


def _optional_day(value: Any) -> date | None:
    if value in (None, ""):
        return None
    return parse_day(value)


def normalize_action(item: dict[str, Any], raw_action: Any = None) -> bool:
    if isinstance(item.get("revoked"), bool):
        return item["revoked"]
    if isinstance(item.get("is_revoked"), bool):
        return item["is_revoked"]
    if isinstance(item.get("revoke"), bool):
        return item["revoke"]
    if isinstance(item.get("restored"), bool):
        return not item["restored"]
    if isinstance(item.get("is_restored"), bool):
        return not item["is_restored"]
    if isinstance(item.get("restore"), bool):
        return not item["restore"]
    candidates = []
    if raw_action is not None:
        candidates.append(raw_action)
    candidates.extend(item.get(field) for field in ACTION_FIELDS)
    for action in candidates:
        if action in (None, ""):
            continue
        if isinstance(action, bool):
            return action
        text = str(action).strip().lower().replace(" ", "_").replace("-", "_")
        if text in REVOKE_WORDS or "revok" in text or "撤销" in text or "吊销" in text:
            return True
        if text in RESTORE_WORDS or "restor" in text or "reinstat" in text or "恢复" in text:
            return False
    raise CorrectionValidationError("更正事项须说明撤销或恢复")


def _target_dates(item: dict[str, Any], parent: dict[str, Any]) -> dict[str, Any]:
    """返回 dates/start/end；同时兼容精确日期列表和闭区间。"""
    date_values = _first(item, DATE_LIST_FIELDS) or _first(parent, DATE_LIST_FIELDS)
    dates: set[str] = set()
    if isinstance(date_values, list):
        for value in date_values:
            dates.add(parse_day(value).isoformat())
    elif date_values not in (None, ""):
        dates.add(parse_day(date_values).isoformat())

    period = _as_dict(_first(item, PERIOD_FIELDS)) or _as_dict(_first(parent, PERIOD_FIELDS)) or {}
    start_value = (
        _first(item, START_FIELDS) or _first(item, EFFECTIVE_START_FIELDS)
        or _first(period, START_FIELDS + EFFECTIVE_START_FIELDS)
        or _first(parent, START_FIELDS) or _first(parent, EFFECTIVE_START_FIELDS)
        or _first(period, ("start", "from"))
    )
    end_value = (
        _first(item, END_FIELDS) or _first(period, END_FIELDS)
        or _first(parent, END_FIELDS) or _first(period, ("end", "to"))
    )
    exact_value = _first(item, EXACT_DATE_FIELDS) or _first(parent, EXACT_DATE_FIELDS)
    if exact_value not in (None, ""):
        dates.add(parse_day(exact_value).isoformat())

    start = _optional_day(start_value)
    end = _optional_day(end_value)
    if start is None and end is None and not dates:
        # effective_on/date/on 表示效力开始日；单独的 date/on 更像指定巡检日。
        effective_value = _first(item, EFFECTIVE_START_FIELDS) or _first(parent, EFFECTIVE_START_FIELDS)
        if effective_value not in (None, ""):
            start = parse_day(effective_value)
        else:
            single = _first(item, ("date", "on", "at")) or _first(parent, ("date", "on", "at"))
            if single not in (None, ""):
                dates.add(parse_day(single).isoformat())
    if start and end and start > end:
        start, end = end, start
    return {
        "dates": sorted(dates) or None,
        "start_on": start.isoformat() if start else None,
        "end_on": end.isoformat() if end else None,
    }


def _raw_items(raw: dict[str, Any]) -> list[dict[str, Any]]:
    items = _first(raw, LIST_FIELDS)
    if items is None:
        return [raw]
    if not isinstance(items, list) or not items:
        raise CorrectionValidationError("更正单须包含至少一条更正事项")
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise CorrectionValidationError("更正事项须为对象")
        result.append(item)
    return result


def parse_order(raw: Any, *, received_at: int | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CorrectionValidationError("更正单须为 JSON 对象")
    order_no = _first(raw, ORDER_NO_FIELDS)
    if order_no in (None, ""):
        raise CorrectionValidationError("更正单须有单号")
    order_no = str(order_no).strip()
    if not order_no or len(order_no) > 120:
        raise CorrectionValidationError("更正单号须为 1–120 个字符")

    signed_value = _first(raw, DATE_FIELDS) or _first(raw, ("签署", "签署日", "签署日期"))
    if signed_value in (None, ""):
        raise CorrectionValidationError("更正单须有签署日期")
    signed_day, signed_timestamp = parse_date_value(signed_value)

    received_value = _first(raw, ("received_at", "arrived_at", "registered_at", "created_at", "入库时间", "收到时间"))
    if received_at is None and received_value not in (None, ""):
        _, received_timestamp = parse_date_value(received_value)
        if isinstance(received_value, (int, float)) and not isinstance(received_value, bool):
            received_at = int(received_value if received_value < 10_000_000_000 else received_value / 1000)
        else:
            received_at = received_timestamp
    if received_at is not None:
        received_at = int(received_at)

    common_action = _first(raw, ACTION_FIELDS)
    items: list[dict[str, Any]] = []
    for raw_item in _raw_items(raw):
        code = _first(raw_item, CODE_FIELDS) or _first(raw, CODE_FIELDS)
        if isinstance(code, dict):
            code = _first(code, CODE_FIELDS) or code.get("code")
        if code in (None, ""):
            raise CorrectionValidationError("更正事项须有证书编号")
        code = str(code).strip()
        revoked = normalize_action(raw_item, common_action if _first(raw_item, ACTION_FIELDS) is None else None)
        span = _target_dates(raw_item, raw)
        item = {
            "order_no": order_no,
            "code": code,
            "revoked": revoked,
            "action": "revoke" if revoked else "restore",
            "signed_on": signed_day.isoformat(),
            "signed_sort": signed_timestamp,
            "received_at": received_at,
            **span,
        }
        items.append(item)

    return {
        "order_no": order_no,
        "signed_on": signed_day.isoformat(),
        "signed_sort": signed_timestamp,
        "received_at": received_at,
        "items": items,
    }


def parse_orders(value: Any) -> list[dict[str, Any]]:
    if value in (None, ""):
        return []
    if isinstance(value, dict):
        if isinstance(value.get("correction_orders"), list):
            value = value["correction_orders"]
        elif isinstance(value.get("corrections"), list):
            value = value["corrections"]
        else:
            value = [value]
    if not isinstance(value, list):
        raise CorrectionValidationError("更正单集合须为对象或数组")
    return [parse_order(item) for item in value]


def coerce_orders(value: Any) -> list[dict[str, Any]]:
    try:
        return parse_orders(value)
    except CorrectionValidationError:
        return []


def correction_applies(item: dict[str, Any], day: date | str) -> bool:
    target = parse_day(day) if not isinstance(day, date) else day
    if item.get("dates"):
        if target.isoformat() in set(item["dates"]):
            return True
        # 显式日期集合通常不再叠加区间；若同时给了区间，下面继续判断。
    start = _optional_day(item.get("start_on"))
    end = _optional_day(item.get("end_on"))
    if start is not None and target < start:
        return False
    if end is not None and target > end:
        return False
    if start is None and end is None and item.get("dates"):
        return target.isoformat() in set(item["dates"])
    if start is None and end is None and not item.get("dates"):
        return True
    return True


def _selection_key(item: dict[str, Any]) -> tuple[str, int, int, str, str]:
    return (
        str(item.get("signed_on") or ""),
        int(item.get("signed_sort") or 0),
        int(item.get("received_at") or 0),
        str(item.get("order_no") or ""),
        str(item.get("code") or ""),
    )


def latest_correction(
    code: str,
    day: date | str,
    orders: Any,
    *,
    as_of: int | None = None,
) -> dict[str, Any] | None:
    target = parse_day(day) if not isinstance(day, date) else day
    chosen: dict[str, Any] | None = None
    for order in coerce_orders(orders):
        order_received = order.get("received_at")
        for item in order.get("items", []):
            if str(item.get("code")) != code:
                continue
            received = item.get("received_at", order_received)
            if as_of is not None and received is not None and int(received) > as_of:
                continue
            if not correction_applies(item, target):
                continue
            candidate = {**item, "received_at": received}
            if chosen is None or _selection_key(candidate) > _selection_key(chosen):
                chosen = candidate
    return chosen


def source_for_correction(item: dict[str, Any]) -> dict[str, Any]:
    action = "撤销" if item.get("revoked") else "恢复效力"
    label = f"更正单 {item.get('order_no')}（{item.get('signed_on')} 签署，{action}）"
    return MaterialSource(
        kind="correction", label=label, order_no=item.get("order_no"),
        signed_on=item.get("signed_on"), action="revoke" if item.get("revoked") else "restore",
    ).as_dict()


def base_material_source(certificate: Any) -> dict[str, Any]:
    code = _cert_attr(certificate, "code")
    revoked = _cert_attr(certificate, "revoked", False)
    label = "原始材料（证书卷宗/开查快照）" + (f" {code}" if code else "")
    if revoked:
        label += "（原卷登记撤销）"
    return MaterialSource(kind="certificate", label=label).as_dict()


def absent_source(code: str | None = None) -> dict[str, Any]:
    label = "无登记材料" + (f" {code}" if code else "")
    return MaterialSource(kind="absent", label=label).as_dict()


def _cert_attr(certificate: Any, name: str, default: Any = None) -> Any:
    if certificate is None:
        return default
    if isinstance(certificate, dict):
        return certificate.get(name, default)
    return getattr(certificate, name, default)


def resolve_material(
    certificate: Any,
    code: str,
    review_date: date | str,
    orders: Any = None,
    *,
    as_of: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """返回某日结论及其采信材料。"""
    if orders is None:
        orders = kwargs.get("corrections") or kwargs.get("correction_orders") or kwargs.get("orders")
    if as_of is None:
        as_of = kwargs.get("known_before") or kwargs.get("handover_at")
    if certificate is None:
        return {
            "verdict": "未登记",
            "revoked": None,
            "source": absent_source(code),
        }
    chosen = latest_correction(code, review_date, orders, as_of=as_of)
    if chosen is not None:
        revoked = bool(chosen["revoked"])
        source = source_for_correction(chosen)
    else:
        revoked = bool(_cert_attr(certificate, "revoked", False))
        source = base_material_source(certificate)

    day = parse_day(review_date) if not isinstance(review_date, date) else review_date
    expires_on = _cert_attr(certificate, "expires_on")
    if isinstance(expires_on, str):
        expires_on = parse_day(expires_on)
    if revoked:
        verdict = "已撤销"
    elif expires_on is not None and day >= expires_on:
        verdict = "已到期"
    else:
        verdict = "有效"
    return {"verdict": verdict, "revoked": revoked, "source": source}


# 兼容可能的命名习惯。
parse_correction_order = parse_order
parse_correction_orders = parse_orders
parse_corrections = parse_orders
coerce_corrections = coerce_orders
apply_correction = resolve_material
resolve_verdict = resolve_material
material_at = resolve_material
