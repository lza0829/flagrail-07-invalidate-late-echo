import json
from datetime import datetime, timezone

from app.db import 开写, 连接
from app.modules.失效回声处置 import 收回声


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 记回读(体: dict) -> dict:
    """正式回读统一入口。

    票仍有效 → 记正式确认（回读证）。票/版本已失效的迟到回声 → 由
    「失效回声处置」裁定为旁证或拒收，正式确认计数不增。
    """
    return 收回声(体)


def 装回读夹具(体: dict) -> dict:
    批次 = 体.get("批次编号") or f"回读-{此刻()}"
    结果 = []
    for item in 体.get("回读") or []:
        结果.append(记回读(item))
    conn = 连接()
    try:
        开写(conn)
        报告 = {"类型": "回读", "结果": 结果}
        conn.execute(
            "INSERT OR REPLACE INTO 装载批次(编号, 时刻, 报告) VALUES (?,?,?)",
            (批次, 此刻(), json.dumps(报告, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()
    return {"批次编号": 批次, "报告": 报告}
