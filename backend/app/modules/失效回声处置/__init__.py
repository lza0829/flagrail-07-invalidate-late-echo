"""失效回声处置。

口径：**以拒收回声为准**——版本失效后迟到的回声一律不进正式确认集。
回声若可回读（回读成功）则落一行「旁证」留痕，正式确认计数、票态、版本失效态、
valid 均不变，放量门继续拒。旁证行以票号为键可翻查，命运账同步记一条
「旁证」命运，说明里带旁证号与旁证行号，便于从命运账翻回旁证行。

硬约束：
  * 失效命运 / 回读写入 / 票态同票——三者按票号绑定，同事务写。
  * 与新版入轨并发——版本纪元（纪元）只增；旧票的旁证不得挂到新版。
  * 并发抢写锁一律失败闭（HTTP 503），绝不无锁降级。
"""

from datetime import datetime, timezone

from fastapi import HTTPException

from app.db import 压写锁秒, 开写, 连接

失效态 = ("已失效", "已回滚")
放量正式态 = ("已下发", "回滚中")


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- 内部工具


def _票(conn, 票号: str):
    return conn.execute("SELECT * FROM 下发票 WHERE 票号=?", (票号,)).fetchone()


def _版本(conn, 版本键: str):
    return conn.execute("SELECT * FROM 开关版本 WHERE 版本键=?", (版本键,)).fetchone()


def _正式确认数(conn, 票号: str, 版本键: str) -> int:
    """正式确认集：回读证里结果=确认、且所见版本 = 票面版本的那些。

    旁证表（回声旁证）永不计入此处——这是放量门读正式确认集的口径。
    纪元的一致性由放量门自己的纪元核对兜底，不靠这里过滤。
    """
    row = conn.execute(
        """SELECT COUNT(*) AS c FROM 回读证
           WHERE 票号=? AND 结果='确认' AND 所见版本键=?""",
        (票号, 版本键),
    ).fetchone()
    return int(row["c"])


def _旁证数(conn, 票号: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM 回声旁证 WHERE 票号=?", (票号,)
    ).fetchone()
    return int(row["c"])


def _钉旁证行号(conn, 旁证号: str) -> int:
    """给旁证行打一个稳定的行号（= 编号），并与边缘键册对齐。

    边缘键册 = 该票所有旁证边缘键去重后按回读先后拼接，用于边缘名册门槛
    核对「同一边缘不得靠迟回声反复刷旁证」。
    """
    row = conn.execute("SELECT * FROM 回声旁证 WHERE 旁证号=?", (旁证号,)).fetchone()
    if not row:
        raise HTTPException(500, f"旁证行丢失:{旁证号}")
    行号 = int(row["编号"])
    边缘们 = [
        r["边缘键"]
        for r in conn.execute(
            "SELECT 边缘键 FROM 回声旁证 WHERE 票号=? ORDER BY 编号", (row["票号"],)
        )
    ]
    # 去重但保序：同一边缘反复迟推只记一次，不让旁证册虚胖。
    边缘键册 = ",".join(dict.fromkeys(边缘们))
    conn.execute(
        "UPDATE 回声旁证 SET 旁证行号=? WHERE 旁证号=?", (行号, 旁证号)
    )
    conn.execute(
        "UPDATE 回声旁证 SET 边缘键册=? WHERE 票号=?", (边缘键册, row["票号"])
    )
    return 行号


def _判读(conn, 票, 所见版本键: str) -> tuple[str, str]:
    """判这次回读的三态：成功 / 偏差 / 失败。

    成功 = 边缘读到票面版本。
    偏差 = 边缘读到一个具体版本，但与票面不符（回读本身成功，只是所见不对）。
    失败 = 没带所见版本 / 版本已不存在，回读无从成立。
    """
    版本键 = 票["版本键"]
    if not 所见版本键:
        return "失败", "回声未带所见版本"
    ver = _版本(conn, 版本键)
    if not ver:
        return "失败", "版本已不存在，回读失败"
    if 所见版本键 != 版本键:
        return "偏差", "所见版本与票面不符"
    return "成功", ""


# ---------------------------------------------------------------- 主入口


def 收回声(体: dict) -> dict:
    """收一条迟到回声并裁定。

    结果永远是三者之一：
      * 回读成功且票仍已下发、版本有效——记正式回读证（确认）；
      * 回读失败（未带所见版本 / 版本已不存在）——拒收，两个确认集都不落；
      * 回读成功但所见不是票面版本——记一条「偏差」回读证，同样不进正式确认集；
      * 回读成功但票/版本已失效——落旁证，正式确认计数不增。

    回读成功与否、正式确认是否增加，两个布尔分开返回，互不混淆。

    体：票号、边缘键、所见版本键、说明；可选 证号、写锁秒（压并发用）。
    """
    if 体.get("写锁秒") is not None:
        with 压写锁秒(体["写锁秒"]):
            return _收回声(体)
    return _收回声(体)


def _收回声(体: dict) -> dict:
    conn = 连接()
    try:
        开写(conn)
        票号 = 体["票号"]
        边缘键 = 体["边缘键"]
        票 = _票(conn, 票号)
        if not 票:
            raise HTTPException(400, f"下发票不存在:{票号}")
        版本键 = 票["版本键"]
        版本 = _版本(conn, 版本键)
        # 不替调用方补所见版本：没报所见 = 无从核证，按回读失败处理（失败闭）。
        所见版本键 = (体.get("所见版本键") or "").strip()
        纪元 = int(票["纪元"])
        回读态, 说明 = _判读(conn, 票, 所见版本键)

        # 失败：两个确认集都不落，只留命运便于追。回读成功与否由此可辨。
        if 回读态 == "失败":
            conn.execute(
                """INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明)
                   VALUES ('下发票', ?, '回声拒收', ?, ?)""",
                (票号, 此刻(), f"{说明}（边缘 {边缘键}）"),
            )
            conn.commit()
            return {
                "口径": "拒收",
                "回读成功": False,
                "正式确认": False,
                "正式确认数": _正式确认数(conn, 票号, 版本键),
                "旁证数": _旁证数(conn, 票号),
                "票态": 票["状态"],
                "版本态": 版本["状态"] if 版本 else "",
                "纪元": 纪元,
                "说明": 说明,
            }

        # 偏差：回读成功但所见不是票面版本。留一条正式回读证备查，不进任何确认集。
        if 回读态 == "偏差":
            证号 = 体.get("证号") or f"证-{票号}-{边缘键}"
            conn.execute(
                """INSERT INTO 回读证(证号, 票号, 边缘键, 所见版本键, 结果, 回读时, 说明)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(证号) DO UPDATE SET
                     所见版本键=excluded.所见版本键, 结果=excluded.结果,
                     回读时=excluded.回读时, 说明=excluded.说明""",
                (证号, 票号, 边缘键, 所见版本键, "偏差", 此刻(), 体.get("说明", "")),
            )
            conn.commit()
            return {
                "口径": "偏差",
                "证号": 证号,
                "回读成功": True,
                "正式确认": False,
                "正式确认数": _正式确认数(conn, 票号, 版本键),
                "旁证数": _旁证数(conn, 票号),
                "票态": 票["状态"],
                "版本态": 版本["状态"] if 版本 else "",
                "纪元": 纪元,
                "说明": 说明,
            }

        # 回读成功。票仍有效且版本仍在放量态 → 正式确认。
        if 票["状态"] in 放量正式态 and 版本 and 版本["状态"] not in 失效态:
            证号 = 体.get("证号") or f"证-{票号}-{边缘键}"
            conn.execute(
                """INSERT INTO 回读证(证号, 票号, 边缘键, 所见版本键, 结果, 回读时, 说明)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(证号) DO UPDATE SET
                     所见版本键=excluded.所见版本键, 结果=excluded.结果,
                     回读时=excluded.回读时, 说明=excluded.说明""",
                (证号, 票号, 边缘键, 所见版本键, "确认", 此刻(), 体.get("说明", "")),
            )
            conn.commit()
            return {
                "口径": "正式确认",
                "证号": 证号,
                "回读成功": True,
                "正式确认": True,
                "正式确认数": _正式确认数(conn, 票号, 版本键),
                "旁证数": _旁证数(conn, 票号),
                "票态": 票["状态"],
                "版本态": 版本["状态"],
                "纪元": 纪元,
                "说明": "",
            }

        # 回读成功，但票/版本已失效 → 迟到回声。只落旁证，正式确认不增。
        旁证号 = 体.get("旁证号") or f"旁-{票号}-{边缘键}"
        版本态 = 版本["状态"] if 版本 else ""
        处置 = (
            f"票据已{票['状态']}"
            if 票["状态"] in 失效态
            else f"版本{版本态}，放量已收口"
        )
        conn.execute(
            """INSERT INTO 回声旁证(
                  旁证号, 票号, 版本键, 桶键, 边缘键, 所见版本键, 纪元,
                  状态, 裁定, 处置, 回读成功, 回声时, 说明)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(旁证号) DO UPDATE SET
                 所见版本键=excluded.所见版本键, 状态=excluded.状态,
                 裁定=excluded.裁定, 处置=excluded.处置,
                 回读成功=excluded.回读成功, 回声时=excluded.回声时,
                 说明=excluded.说明""",
            (
                旁证号, 票号, 版本键, 票["桶键"], 边缘键, 所见版本键, 纪元,
                "已旁证", "拒收", 处置, 1, 此刻(), 体.get("说明", ""),
            ),
        )
        行号 = _钉旁证行号(conn, 旁证号)
        conn.execute(
            """INSERT INTO 命运账(对象类型, 对象键, 命运, 时刻, 说明)
               VALUES ('回声旁证', ?, '旁证', ?, ?)""",
            (
                旁证号,
                此刻(),
                f"票 {票号} · 旁证行#{行号} · 边缘 {边缘键} · {处置} · 正式确认不增",
            ),
        )
        conn.commit()
        return {
            "口径": "旁证",
            "旁证号": 旁证号,
            "旁证行号": 行号,
            "回读成功": True,
            "正式确认": False,
            "正式确认数": _正式确认数(conn, 票号, 版本键),
            "旁证数": _旁证数(conn, 票号),
            # 票态与版本态同事务读回；版本已失效/回滚，版本有效恒为否。
            "票态": _票(conn, 票号)["状态"],
            "版本态": (_版本(conn, 版本键) or {"状态": 版本态})["状态"],
            "版本有效": False,
            "纪元": 纪元,
            "说明": 处置,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- 翻查


def 翻票(票号: str) -> dict:
    """按票号翻：正式回读、旁证行、命运条、放量门最近判定。"""
    conn = 连接()
    try:
        票 = _票(conn, 票号)
        if not 票:
            raise HTTPException(404, f"下发票不存在:{票号}")
        版本 = _版本(conn, 票["版本键"])
        正式 = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM 回读证 WHERE 票号=? ORDER BY 回读时", (票号,)
            )
        ]
        旁证 = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM 回声旁证 WHERE 票号=? ORDER BY 编号", (票号,)
            )
        ]
        命运 = [
            dict(r)
            for r in conn.execute(
                """SELECT * FROM 命运账
                   WHERE (对象类型='下发票' AND 对象键=?)
                      OR (对象类型='回声旁证' AND 对象键 IN
                          (SELECT 旁证号 FROM 回声旁证 WHERE 票号=?))
                   ORDER BY 编号""",
                (票号, 票号),
            )
        ]
        门 = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM 放量门 WHERE 票号=? ORDER BY 编号 DESC LIMIT 5", (票号,)
            )
        ]
        return {
            "票": dict(票),
            "版本态": 版本["状态"] if 版本 else "",
            "正式确认数": _正式确认数(conn, 票号, 票["版本键"]),
            "旁证数": _旁证数(conn, 票号),
            "正式回读": 正式,
            "旁证": 旁证,
            "命运": 命运,
            "放量门": 门,
        }
    finally:
        conn.close()


def 列旁证(票号: str = "") -> list:
    conn = 连接()
    try:
        if 票号:
            行 = conn.execute(
                "SELECT * FROM 回声旁证 WHERE 票号=? ORDER BY 编号 DESC", (票号,)
            )
        else:
            行 = conn.execute("SELECT * FROM 回声旁证 ORDER BY 编号 DESC LIMIT 200")
        return [dict(r) for r in 行]
    finally:
        conn.close()


# ---------------------------------------------------------------- 放量门


def 过放量门(体: dict) -> dict:
    """放量门：只读正式确认集，旁证一律跳过。

    拒绝条件任一即拒：
      * 版本不在有效放量态（已失效 / 已回滚 / 已入轨未下发）；
      * 票不在放量态（已失效 / 已回滚 / 待下发）；
      * 票纪元与版本纪元不一致（旧票不得挂新版）；
      * 正式确认数不足（旁证数不计入，写清原因便于核证）。
    """
    conn = 连接()
    try:
        开写(conn)
        票号 = 体["票号"]
        票 = _票(conn, 票号)
        if not 票:
            raise HTTPException(400, f"下发票不存在:{票号}")
        版本 = _版本(conn, 票["版本键"])
        版本态 = 版本["状态"] if 版本 else ""
        票纪元 = int(票["纪元"])
        版本纪元 = int(版本["纪元"]) if 版本 else 0
        版本有效 = 1 if (版本 and 版本["状态"] not in 失效态 and 版本纪元 == 票纪元) else 0
        正式确认数 = _正式确认数(conn, 票号, 票["版本键"])
        旁证数 = _旁证数(conn, 票号)
        门槛 = int(体.get("门槛", 1))

        否决 = []
        if not 版本:
            否决.append("版本不存在")
        elif 版本["状态"] in 失效态:
            否决.append(f"版本{版本['状态']}")
        elif 版本纪元 != 票纪元:
            否决.append(f"纪元错配（票{票纪元}/版本{版本纪元}）")
        if 票["状态"] in 失效态:
            否决.append(f"票{票['状态']}")
        elif 票["状态"] not in 放量正式态:
            否决.append(f"票态不可放量:{票['状态']}")
        if 正式确认数 < 门槛:
            否决.append(f"正式确认不足（{正式确认数}/{门槛}，旁证{旁证数}不计）")

        判定 = "放行" if not 否决 else "拒绝"
        否决因 = "；".join(否决)
        conn.execute(
            """INSERT INTO 放量门(
                  票号, 版本键, 桶键, 判定, 否决因, 正式确认数, 旁证数,
                  版本态, 纪元, 版本有效, 判定时)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                票号, 票["版本键"], 票["桶键"], 判定, 否决因, 正式确认数, 旁证数,
                版本态, 票纪元, 版本有效, 此刻(),
            ),
        )
        conn.commit()
        return {
            "票号": 票号,
            "判定": 判定,
            "否决因": 否决因,
            "正式确认数": 正式确认数,
            "旁证数": 旁证数,
            "版本态": 版本态,
            "纪元": 票纪元,
            "版本有效": bool(版本有效),
            "门槛": 门槛,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 列放量门(票号: str = "") -> list:
    conn = 连接()
    try:
        if 票号:
            行 = conn.execute(
                "SELECT * FROM 放量门 WHERE 票号=? ORDER BY 编号 DESC LIMIT 100", (票号,)
            )
        else:
            行 = conn.execute("SELECT * FROM 放量门 ORDER BY 编号 DESC LIMIT 100")
        return [dict(r) for r in 行]
    finally:
        conn.close()
