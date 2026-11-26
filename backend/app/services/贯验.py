from datetime import datetime, timezone

from app.db import 连接


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 跑贯验() -> dict:
    """轨贯验：入轨 ↔ 下发 ↔ 回读 ↔ 命运 ↔ 旁证 ↔ 放量门 六方互证。

    新增的失效回声口径：
      * 旁证行必须挂在同票同版本同纪元，不得挂到新版；
      * 旁证不得进正式确认集；
      * 已失效/已回滚票的放量门最近判定必须是「拒绝」；
      * 每个旁证行号必须能在命运账按票号翻到。
    """
    conn = 连接()
    try:
        版本数 = conn.execute("SELECT COUNT(*) FROM 开关版本").fetchone()[0]
        下发数 = conn.execute("SELECT COUNT(*) FROM 下发票").fetchone()[0]
        回读数 = conn.execute("SELECT COUNT(*) FROM 回读证").fetchone()[0]
        命运数 = conn.execute("SELECT COUNT(*) FROM 命运账").fetchone()[0]
        旁证数 = conn.execute("SELECT COUNT(*) FROM 回声旁证").fetchone()[0]

        问题 = []
        # 已下发票必须有版本
        for r in conn.execute("SELECT 票号, 版本键 FROM 下发票 WHERE 状态='已下发'"):
            if not conn.execute(
                "SELECT 1 FROM 开关版本 WHERE 版本键=?", (r["版本键"],)
            ).fetchone():
                问题.append(f"悬空下发:{r['票号']}")
        # 确认回读必须对应已下发/已回滚票
        for r in conn.execute("SELECT 证号, 票号, 所见版本键, 结果 FROM 回读证 WHERE 结果='确认'"):
            t = conn.execute("SELECT * FROM 下发票 WHERE 票号=?", (r["票号"],)).fetchone()
            if not t:
                问题.append(f"悬空回读:{r['证号']}")
            elif t["版本键"] != r["所见版本键"] and t["状态"] == "已下发":
                问题.append(f"回读版本拧花:{r['证号']}")
        # 已回滚/已失效票应有命运条
        for 态, 命 in (("已回滚", "回滚"), ("已失效", "失效")):
            for r in conn.execute("SELECT 票号 FROM 下发票 WHERE 状态=?", (态,)):
                if not conn.execute(
                    "SELECT 1 FROM 命运账 WHERE 对象类型='下发票' AND 对象键=? AND 命运=?",
                    (r["票号"], 命),
                ).fetchone():
                    问题.append(f"{命}无命运:{r['票号']}")

        # —— 失效回声处置口径 ——
        for p in conn.execute("SELECT * FROM 回声旁证"):
            t = conn.execute("SELECT * FROM 下发票 WHERE 票号=?", (p["票号"],)).fetchone()
            if not t:
                问题.append(f"悬空旁证:{p['旁证号']}")
                continue
            if t["版本键"] != p["版本键"]:
                问题.append(f"旁证挂错版本:{p['旁证号']}（票 {t['版本键']} / 旁证 {p['版本键']}）")
            if int(t["纪元"]) != int(p["纪元"]):
                问题.append(f"旁证纪元错配:{p['旁证号']}")
            if p["旁证行号"] is None or int(p["旁证行号"]) <= 0:
                问题.append(f"旁证行号未钉:{p['旁证号']}")
            if not conn.execute(
                "SELECT 1 FROM 命运账 WHERE 对象类型='回声旁证' AND 对象键=?",
                (p["旁证号"],),
            ).fetchone():
                问题.append(f"旁证无命运:{p['旁证号']}")
        # 旁证与正式确认不得共用证号空间：旁证号前缀「旁-」，回读证前缀「证-」
        for p in conn.execute("SELECT 旁证号 FROM 回声旁证"):
            if conn.execute(
                "SELECT 1 FROM 回读证 WHERE 证号=?", (p["旁证号"],)
            ).fetchone():
                问题.append(f"旁证混入正式确认:{p['旁证号']}")
        # 已失效/已回滚票的最近放量门判定必须为拒绝
        for 态 in ("已失效", "已回滚"):
            for t in conn.execute("SELECT 票号 FROM 下发票 WHERE 状态=?", (态,)):
                g = conn.execute(
                    "SELECT 判定 FROM 放量门 WHERE 票号=? ORDER BY 编号 DESC LIMIT 1",
                    (t["票号"],),
                ).fetchone()
                if g and g["判定"] != "拒绝":
                    问题.append(f"{态}票放量门放行:{t['票号']}")

        通过 = 1 if not 问题 else 0
        说明 = "齐" if 通过 else "; ".join(问题)
        conn.execute(
            """INSERT INTO 轨贯验(时刻, 版本数, 下发数, 回读数, 命运数, 是否通过, 说明)
               VALUES (?,?,?,?,?,?,?)""",
            (此刻(), 版本数, 下发数, 回读数, 命运数, 通过, 说明),
        )
        conn.commit()
        return {
            "是否通过": bool(通过),
            "版本数": 版本数,
            "下发数": 下发数,
            "回读数": 回读数,
            "命运数": 命运数,
            "旁证数": 旁证数,
            "说明": 说明,
        }
    finally:
        conn.close()
