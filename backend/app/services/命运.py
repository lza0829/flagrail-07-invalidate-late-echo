from datetime import datetime, timezone

from app.db import 开写, 连接
from fastapi import HTTPException

失效态 = ("已失效", "已回滚")


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 回滚票(体: dict) -> dict:
    conn = 连接()
    try:
        开写(conn)
        票号 = 体["票号"]
        ticket = conn.execute("SELECT * FROM 下发票 WHERE 票号=?", (票号,)).fetchone()
        if not ticket:
            raise HTTPException(400, f"下发票不存在:{票号}")
        if ticket["状态"] == "已回滚":
            return {"票号": 票号, "状态": "已回滚", "幂等": True}
        if ticket["状态"] == "已失效":
            raise HTTPException(409, f"票已失效，回滚不覆盖失效命运:{票号}")
        conn.execute(
            "UPDATE 下发票 SET 状态='已回滚' WHERE 票号=?", (票号,)
        )
        conn.execute(
            "UPDATE 开关版本 SET 状态='已回滚', 纪元=纪元+1 WHERE 版本键=?",
            (ticket["版本键"],),
        )
        conn.execute(
            "INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明) VALUES (?,?,?,?,?)",
            ("下发票", 票号, "回滚", 此刻(), 体.get("说明", "灰度回滚")),
        )
        conn.execute(
            "INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明) VALUES (?,?,?,?,?)",
            ("开关版本", ticket["版本键"], "回滚", 此刻(), 体.get("说明", "随票回滚")),
        )
        conn.commit()
        return {"票号": 票号, "状态": "已回滚", "幂等": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 失效版本(体: dict) -> dict:
    """版本失效。失效命运、票态、纪元推进同事务写。

    失效后：
      * 版本态 = 已失效，纪元 +1（gate 读到纪元错配，二次拒绝）；
      * 该版本所有「已下发/回滚中」票置「已失效」，逐票落命运条；
      * 后续迟到回声只能落旁证或拒收，绝不复活正式可放量。
    """
    conn = 连接()
    try:
        开写(conn)
        版本键 = 体["版本键"]
        ver = conn.execute("SELECT * FROM 开关版本 WHERE 版本键=?", (版本键,)).fetchone()
        if not ver:
            raise HTTPException(400, f"版本不存在:{版本键}")
        if ver["状态"] == "已失效":
            # 幂等：不重复推进纪元，不重复写命运。
            return {"版本键": 版本键, "状态": "已失效", "幂等": True, "波及票": 0}
        票们 = [
            r
            for r in conn.execute(
                "SELECT 票号, 状态 FROM 下发票 WHERE 版本键=? AND 状态 IN ('已下发','回滚中')",
                (版本键,),
            )
        ]
        conn.execute(
            "UPDATE 开关版本 SET 状态='已失效', 纪元=纪元+1 WHERE 版本键=?", (版本键,)
        )
        conn.execute(
            "UPDATE 下发票 SET 状态='已失效' WHERE 版本键=? AND 状态 IN ('已下发','回滚中')",
            (版本键,),
        )
        conn.execute(
            "INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明) VALUES (?,?,?,?,?)",
            ("开关版本", 版本键, "失效", 此刻(), 体.get("说明", "版本失效")),
        )
        for r in 票们:
            conn.execute(
                "INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明) VALUES (?,?,?,?,?)",
                ("下发票", r["票号"], "失效", 此刻(), f"随版本失效（原态 {r['状态']}）"),
            )
        conn.commit()
        return {"版本键": 版本键, "状态": "已失效", "幂等": False, "波及票": len(票们)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
