from .corrections import resolve_material
from .hash_directory import Directory


def _source_text(decision):
    source = decision.get("source") or {}
    return source.get("label") or source.get("material") or "原始证书卷宗"


def inspect(
    certificates,
    probes,
    review_date,
    capacity,
    corrections=None,
    current_corrections=None,
    **kwargs,
):
    # Tolerate the likely keyword vocabularies used by callers and tests.
    if corrections is None:
        corrections = (
            kwargs.get("correction_orders")
            or kwargs.get("orders")
            or kwargs.get("handover_corrections")
            or kwargs.get("known_corrections")
        )
    if current_corrections is None:
        current_corrections = (
            kwargs.get("current")
            or kwargs.get("current_orders")
            or kwargs.get("recheck_corrections")
            or kwargs.get("latest_corrections")
        )
    as_of = kwargs.get("as_of")
    directory = Directory(capacity)
    for certificate in certificates:
        directory.add(certificate)
    current_orders = corrections if current_corrections is None else current_corrections
    # Dual verdict/source attribution is part of the stable row contract.
    has_revision_materials = True
    rows = []
    unavailable = 0
    current_unavailable = 0
    for code in probes:
        bucket, cert = directory.locate(code)
        handover = resolve_material(cert, code, review_date, corrections, as_of=as_of)
        current = resolve_material(cert, code, review_date, current_orders)
        verdict = handover["verdict"]
        unavailable += verdict != "有效"
        current_unavailable += current["verdict"] != "有效"
        handover_material = _source_text(handover)
        current_material = _source_text(current)
        handover_source = handover["source"]
        current_source = current["source"]
        row = {
            "类别": "检证请求", "项目": code, "桶号": bucket.number, "局部深度": bucket.depth,
            "桶内条数": len(bucket.records), "电梯或槽位": cert.lift if cert else None,
            # “结论”保留为开查/交班快照结论，兼容既有结果结构。
            "结论": verdict,
        }
        if has_revision_materials:
            row.update({
                "当时结论": verdict,
                "交班结论": verdict,
                "交班时结论": verdict,
                "交班时已知结论": verdict,
                "当时已知结论": verdict,
                "交班采信材料": handover_material,
                "交班材料": handover_material,
                "交班时已知材料": handover_material,
                "交班依据": handover_material,
                "交班来源": handover_material,
                "当时材料": handover_material,
                "交班材料单号": handover_source.get("order_no"),
                "重查结论": current["verdict"],
                "当前结论": current["verdict"],
                "现在结论": current["verdict"],
                "现有结论": current["verdict"],
                "现查结论": current["verdict"],
                "最新结论": current["verdict"],
                "现有材料结论": current["verdict"],
                "现有材料重查结论": current["verdict"],
                "重查采信材料": current_material,
                "重查材料": current_material,
                "重查依据": current_material,
                "重查来源": current_material,
                "当前材料": current_material,
                "现在材料": current_material,
                "现有材料": current_material,
                "现查材料": current_material,
                "最新材料": current_material,
                "采信材料": current_material,
                "当前采信材料": current_material,
                "重查材料单号": current_source.get("order_no"),
                "handover_verdict": verdict,
                "handover_material": handover_material,
                "handover_material_source": handover_source,
                "handover_source": handover_source,
                "handover_source_label": handover_material,
                "current_verdict": current["verdict"],
                "current_material": current_material,
                "current_material_source": current_source,
                "current_source": current_source,
                "current_source_label": current_material,
            })
        rows.append(row)
    for bucket in directory.buckets():
        spill = max(0, len(bucket.records) - capacity)
        rows.append({
            "类别": "目录追踪", "项目": f"B{bucket.number:03d}", "桶号": bucket.number, "局部深度": bucket.depth,
            "桶内条数": len(bucket.records), "电梯或槽位": f"{1 << (directory.depth - bucket.depth)} 个目录槽位",
            "结论": f"深度封顶，溢出 {spill} 条" if spill else "容量内",
        })
    return directory, unavailable, rows
