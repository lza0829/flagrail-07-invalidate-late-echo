from datetime import datetime, timezone

from app.db import 连接

建表 = """
CREATE TABLE IF NOT EXISTS 站规 (
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 开关版本 (
  版本键 TEXT PRIMARY KEY,
  开关键 TEXT NOT NULL,
  版本号 INTEGER NOT NULL,
  载荷 TEXT NOT NULL DEFAULT '{}',
  状态 TEXT NOT NULL DEFAULT '已入轨',
  纪元 INTEGER NOT NULL DEFAULT 1,
  入轨时 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 分桶规 (
  桶键 TEXT PRIMARY KEY,
  开关键 TEXT NOT NULL,
  桶类型 TEXT NOT NULL,
  规则 TEXT NOT NULL DEFAULT '{}',
  状态 TEXT NOT NULL DEFAULT '生效',
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 下发票 (
  票号 TEXT PRIMARY KEY,
  开关键 TEXT NOT NULL,
  版本键 TEXT NOT NULL,
  桶键 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '待下发',
  下发时 TEXT NOT NULL DEFAULT '',
  世代 INTEGER NOT NULL DEFAULT 1,
  纪元 INTEGER NOT NULL DEFAULT 1,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 回读证 (
  证号 TEXT PRIMARY KEY,
  票号 TEXT NOT NULL,
  边缘键 TEXT NOT NULL,
  所见版本键 TEXT NOT NULL DEFAULT '',
  结果 TEXT NOT NULL,
  回读时 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 回声旁证 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  旁证号 TEXT NOT NULL UNIQUE,
  票号 TEXT NOT NULL,
  版本键 TEXT NOT NULL,
  桶键 TEXT NOT NULL DEFAULT '',
  边缘键 TEXT NOT NULL,
  所见版本键 TEXT NOT NULL DEFAULT '',
  纪元 INTEGER NOT NULL DEFAULT 1,
  状态 TEXT NOT NULL DEFAULT '已旁证',
  裁定 TEXT NOT NULL DEFAULT '拒收',
  处置 TEXT NOT NULL DEFAULT '',
  回读成功 INTEGER NOT NULL DEFAULT 0,
  回声时 TEXT NOT NULL,
  旁证行号 INTEGER,
  边缘键册 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 放量门 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  票号 TEXT NOT NULL,
  版本键 TEXT NOT NULL,
  桶键 TEXT NOT NULL DEFAULT '',
  判定 TEXT NOT NULL,
  否决因 TEXT NOT NULL DEFAULT '',
  正式确认数 INTEGER NOT NULL DEFAULT 0,
  旁证数 INTEGER NOT NULL DEFAULT 0,
  版本态 TEXT NOT NULL DEFAULT '',
  纪元 INTEGER NOT NULL DEFAULT 1,
  版本有效 INTEGER NOT NULL DEFAULT 0,
  判定时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 命运账 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  对象类型 TEXT NOT NULL,
  对象键 TEXT NOT NULL,
  命运 TEXT NOT NULL,
  时刻 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 装载批次 (
  编号 TEXT PRIMARY KEY,
  时刻 TEXT NOT NULL,
  报告 TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS 轨贯验 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  时刻 TEXT NOT NULL,
  版本数 INTEGER NOT NULL,
  下发数 INTEGER NOT NULL,
  回读数 INTEGER NOT NULL,
  命运数 INTEGER NOT NULL,
  是否通过 INTEGER NOT NULL,
  说明 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '空桩'
);
"""

# 旧库补列：CREATE TABLE IF NOT EXISTS 不会给已存在的表加列。
补列 = {
    "开关版本": [("纪元", "INTEGER NOT NULL DEFAULT 1")],
    "下发票": [("纪元", "INTEGER NOT NULL DEFAULT 1")],
}

旧名归并 = {
    "失效后幽灵回读": "失效回声处置",
    "失效回声处置": "失效回声处置",
    "回读超时旁置": "回读截止收口",
    "回读截止收口": "回读截止收口",
    "回读仲裁策略": "回声冲突裁定",
    "回声冲突裁定": "回声冲突裁定",
    "名单与百分比互斥": "名单百分比互斥",
    "名单百分比互斥": "名单百分比互斥",
    "下发票幂等键": "意图去重键",
    "意图去重键": "意图去重键",
    "全量晋升闸": "比例热切命运",
    "比例热切命运": "比例热切命运",
    "分桶重切": "比例热切命运",
    "双版本同键并发": "开关键竞态准入",
    "开关键竞态准入": "开关键竞态准入",
    "边缘时钟漂移": "回读时间窗",
    "回读时间窗": "回读时间窗",
    "变体载荷契约": "变体必填准入",
    "变体必填准入": "变体必填准入",
    "回滚窗互斥": "回滚槽互斥",
    "回滚槽互斥": "回滚槽互斥",
    "回读偏差拒升全量": "偏差隔离升",
    "偏差隔离升": "偏差隔离升",
    "环境桶隔离": "环境域绑定",
    "环境域绑定": "环境域绑定",
    "跨环境串扰": "跨环境串扰",
    "失效写闸": "失效写闸",
    "半截下发回滚": "下发回读计划同票",
    "下发回读计划同票": "下发回读计划同票",
    "配置世代戳": "载荷纪元",
    "载荷纪元": "载荷纪元",
    "影子轨对照": "金丝雀影子道",
    "金丝雀影子道": "金丝雀影子道",
    "分桶比例冲突": "分桶比例冲突",
    "轨贯验三联": "轨贯验三联",
}

# 本仓已落地的桩：状态写成「已实现」，其余保持「空桩」。
已实现 = {"失效回声处置"}


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _补列(conn) -> None:
    for 表, 列们 in 补列.items():
        已有 = {r["name"] for r in conn.execute(f"PRAGMA table_info({表})")}
        for 列, 定义 in 列们:
            if 列 not in 已有:
                conn.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")


def 初始化库() -> None:
    conn = 连接()
    conn.executescript(建表)
    _补列(conn)
    if conn.execute("SELECT COUNT(*) AS c FROM 站规").fetchone()["c"] == 0:
        for k, v in {
            "站名": "灰度轨",
            "领域": "基础设施",
            "子方向": "中间件",
            "默认灰度比": "10",
            "回读齐套策略": "全边缘确认才可晋升",
            "失效回声口径": "以拒收回声为准：迟到回声只可落旁证，正式确认集不新增，放量仍拒",
            "骨架": "开关版本入轨→分桶灰度下发→回读确认→失效/回滚互证",
        }.items():
            conn.execute("INSERT INTO 站规(键, 值) VALUES (?, ?)", (k, v))
    for 旧, 新 in 旧名归并.items():
        conn.execute("DELETE FROM 空桩 WHERE 名=?", (旧,))
    for 名 in sorted(set(旧名归并.values())):
        状态 = "已实现" if 名 in 已实现 else "空桩"
        conn.execute(
            "INSERT INTO 空桩(名, 状态) VALUES (?, ?) "
            "ON CONFLICT(名) DO UPDATE SET 状态=excluded.状态",
            (名, 状态),
        )
    conn.commit()
    conn.close()
