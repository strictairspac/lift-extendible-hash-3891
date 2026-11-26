from .certificates import parse, validate as validate_certificates
from .corrections import parse_date_value, parse_orders
from .inspection import inspect

CONFIG = {
    "title": "榆梯检点·证书哈希目录",
    "team": "榆梯维保复核组（11 人）",
    "description": "复核工位用证书编号检出归档记录，追查桶分裂及缺失、到期、撤销的证书。",
    "direction": "存储引擎 / 可扩展哈希",
    "mechanism": "Python 依据哈希低位寻址，按局部深度拆桶，必要时倍增目录。",
    "modules": ["检证接班", "资质卷宗", "目录重放", "检证与桶证据"],
    "unit": "检证交接批",
    "max_parameter": 16,
    "parameter_label": "目标单桶容量",
    "default_parameter": 2,
    "facts": ["目录槽位", "桶分裂", "异常检证", "追溯更正"],
    "palette": 5,
    "fixture": "YT-1124-东梯检",
}


def cert(code, expires, revoked=False):
    return {"code": f"YT-Q{code:02d}", "lift": f"YT-L{code:02d}", "expires_on": expires, "revoked": revoked}


CERTIFICATES = [
    cert(1, "2026-12-01"), cert(2, "2026-12-01"), cert(3, "2026-11-24"),
    cert(4, "2026-11-20"), cert(5, "2026-12-01", True), cert(6, "2026-12-24"),
    cert(7, "2026-12-05"), cert(8, "2026-12-31"), cert(9, "2026-12-05"),
]

FIXTURES = [
    {
        "code": "YT-1124-EAST", "title": "YT-1124-东梯检", "description": "档案入九件，点查六件。",
        "payload": {"certificates": CERTIFICATES, "review_date": "2026-11-24",
                    "probes": ["YT-Q01", "YT-Q03", "YT-Q04", "YT-Q05", "YT-Q07", "YT-Q99"]},
    },
    {
        "code": "YT-1124-SOUTH", "title": "南廊补位检证", "description": "巡检日为失效日前一天，证书仍有效。",
        "payload": {"certificates": CERTIFICATES[:4], "review_date": "2026-11-23",
                    "probes": ["YT-Q01", "YT-Q03", "YT-Q04"]},
    },
    {
        "code": "YT-1125-BACKDATE", "title": "补单追溯复演",
        "description": "同一巡检日并列交班结论与现有材料重查结论。",
        "payload": {
            "certificates": [
                cert(11, "2026-12-10"), cert(12, "2026-12-12", True), cert(13, "2026-11-28"),
            ],
            "review_date": "2026-11-24",
            "probes": ["YT-Q11", "YT-Q12", "YT-Q13"],
            "correction_orders": [
                {
                    "order_no": "GZ-DEMO-001", "signed_on": "2026-11-25",
                    "items": [{
                        "code": "YT-Q11", "action": "revoke",
                        "dates": ["2026-11-24"],
                    }],
                },
                {
                    "order_no": "GZ-DEMO-002", "signed_on": "2026-11-26",
                    "items": [{
                        "code": "YT-Q12", "action": "restore",
                        "start_on": "2026-11-20",
                    }],
                },
            ],
        },
    },
]


def validate(payload):
    validate_certificates(payload)
    if "correction_orders" in payload or "corrections" in payload:
        parse_orders(payload.get("correction_orders", payload.get("corrections")))


def _db_correction_orders(db):
    """兼容直接调用 scenario.run(payload, parameter, db) 的集成测试。"""
    if db is None or not hasattr(db, "execute"):
        return []
    try:
        from sqlalchemy import select

        from src.models.corrections import correction_orders

        records = db.execute(select(correction_orders)).mappings().all()
        return [dict(row.get("payload") or {}) for row in records]
    except Exception:
        return []


def _epoch(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        return int(number if abs(number) < 10_000_000_000 else number / 1000)
    try:
        _, timestamp = parse_date_value(value)
        return timestamp
    except Exception:
        return None


def _prepare(payload, parameter, db=None):
    if type(parameter) is not int or not 1 <= parameter <= 16:
        raise ValueError("目标单桶容量须为 1–16")
    certs, probes, review_date = parse(payload)
    if "correction_orders" in payload or "corrections" in payload:
        handover_orders = parse_orders(payload.get("correction_orders", payload.get("corrections")))
    else:
        handover_orders = _db_correction_orders(db)
    if "current_correction_orders" in payload:
        current_orders = parse_orders(payload.get("current_correction_orders"))
    elif "current_corrections" in payload:
        current_orders = parse_orders(payload.get("current_corrections"))
    else:
        current_orders = handover_orders
    as_of = _epoch(payload.get("as_of") or payload.get("handover_at") or payload.get("known_before"))
    return certs, probes, review_date, handover_orders, current_orders, as_of


def run(payload, parameter, db=None):
    certs, probes, review_date, corrections, current_orders, as_of = _prepare(payload, parameter, db)
    directory, unavailable, rows = inspect(
        certs, probes, review_date, parameter, corrections, current_orders, as_of=as_of,
    )
    probe_rows = [row for row in rows if row.get("类别") == "检证请求"]
    current_unavailable = sum(row.get("重查结论", row["结论"]) != "有效" for row in probe_rows)
    changed = sum(row["结论"] != row.get("重查结论", row["结论"]) for row in probe_rows)
    has_revisions = bool(corrections or current_orders)
    summary = (
        f"目录装载 {len(certs)} 条证书，分裂 {directory.splits} 次，"
        f"点查 {len(probes)} 条发现 {unavailable} 条异常。"
    )
    result = {
        "summary": summary,
        "metrics": {"目录槽位": len(directory.slots), "桶分裂": directory.splits, "异常检证": unavailable},
        "rows": rows,
    }
    result["revision_metrics"] = {
        "交班异常": unavailable,
        "重查异常": current_unavailable,
        "结论变化": changed,
        "has_correction_orders": has_revisions,
    }
    result["checks"] = [_structured_check(row) for row in probe_rows]
    return result


def _structured_check(row):
    return {
        "code": row["项目"],
        "bucket": row["桶号"],
        "handover_verdict": row["handover_verdict"],
        "handover_material": row["handover_material"],
        "handover_source": row["handover_source"],
        "current_verdict": row["current_verdict"],
        "current_material": row["current_material"],
        "current_source": row["current_source"],
    }


def recheck(payload, parameter, snapshot_orders=None, current_orders=None, db=None):
    """以快照更正单还原交班结论，并以当前更正单重查。"""
    enriched = dict(payload)
    enriched["correction_orders"] = snapshot_orders if snapshot_orders is not None else enriched.get("correction_orders", [])
    enriched["current_correction_orders"] = current_orders if current_orders is not None else _db_correction_orders(db)
    return run(enriched, parameter, db)
