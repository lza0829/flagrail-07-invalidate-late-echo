"""失效回声处置 · 自动化核证。

跑法（后端目录）：
  PYTHONPATH=. 数据目录=/tmp/x 夹具目录=../fixtures python -m pytest tests -q

覆盖：
  * 确认后失效再回声：正式确认数不增、旁证增、版本态失效、valid=否、放量拒；
  * 回读三态可区分：失败两侧都不落；偏差只落回读证；成功才可能进正式确认/旁证；
  * 新版入轨后旧旁证不挂新版（纪元错配）；
  * 失效与回声并发：抢锁失败闭 503，不留半截；
  * 同一边缘反复迟推只留一行、边缘键册去重保序；偏差不进正式确认集；失效幂等；
  * 回声压测连续两次迟到推送：正式确认计数不回升，放量门保持拒绝；
  * 命运账可按票号翻旁证行号/边缘键；旁证不进正式确认集。
"""

import os
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def 客(tmp_path):
    目录 = tmp_path / "data"
    目录.mkdir()
    os.environ["数据目录"] = str(目录)
    os.environ["夹具目录"] = str(
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "fixtures"))
    )
    from app import db

    db.数据目录 = 目录
    db.库路径 = 目录 / "灰度轨.db"
    from app.main import app

    with TestClient(app) as c:
        yield c


def _铺(c, 票="票-t", 版本="v@3"):
    c.post("/api/入轨", json={"版本": [{"开关键": "k", "版本号": 3, "版本键": 版本, "载荷": {"a": 1}}]})
    c.post("/api/分桶", json={"桶键": "b10", "开关键": "k", "桶类型": "百分比", "规则": {"percent": 10}})
    c.post("/api/下发", json={"票号": 票, "版本键": 版本, "桶键": "b10"})


def _确认(c, 票="票-t", 边缘="e1", 版本="v@3"):
    return c.post("/api/回读", json={"票号": 票, "边缘键": 边缘, "所见版本键": 版本}).json()


def _旁证(c, 票="票-t", 边缘="e1", 版本="v@3", **kw):
    return c.post("/api/回声", json={"票号": 票, "边缘键": 边缘, "所见版本键": 版本, **kw}).json()


# ------------------------------------------------------------ 夹具1


def test_确认后失效再回声_正式确认不增且放量仍拒(客):
    _铺(客)
    _确认(客, 边缘="e1")
    n0 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()["正式确认数"]
    assert n0 == 1

    客.post("/api/失效", json={"版本键": "v@3"})
    翻 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()
    assert 翻["票"]["状态"] == "已失效"
    assert 翻["版本态"] == "已失效"

    r = _旁证(客, 边缘="e1")
    assert r["口径"] == "旁证" and r["回读成功"] is True and r["正式确认"] is False
    assert r["正式确认数"] == n0, "迟到回声不得让正式确认回升"
    assert r["旁证数"] == 1

    翻 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()
    assert 翻["正式确认数"] == n0
    assert 翻["旁证数"] == 1

    g = 客.post("/api/放量门", json={"票号": "票-t", "门槛": 1}).json()
    assert g["判定"] == "拒绝"
    assert g["版本有效"] is False
    assert g["正式确认数"] == n0 and g["旁证数"] == 1


# ------------------------------------------------------------ 夹具1 变体：回读失败


def test_回读失败与回读成功可区分(客):
    _铺(客)
    _确认(客)
    客.post("/api/失效", json={"版本键": "v@3"})
    前 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()

    # 所见版本与票面不符 → 回读成功但判「偏差」→ 不进正式确认，也不落旁证
    r = _旁证(客, 边缘="e9", 版本="v@9")
    assert r["口径"] == "偏差"
    assert r["回读成功"] is True and r["正式确认"] is False
    assert r["正式确认数"] == 前["正式确认数"] and r["旁证数"] == 前["旁证数"]

    后 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()
    assert 后["正式确认数"] == 前["正式确认数"]
    assert 后["旁证数"] == 前["旁证数"] == 0

    # 未带所见版本 → 回读失败 → 连回读证都不落
    票前 = len(客.get("/api/回读证").json())
    r0 = 客.post("/api/回声", json={"票号": "票-t", "边缘键": "e0", "所见版本键": ""}).json()
    assert r0["口径"] == "拒收" and r0["回读成功"] is False
    assert len(客.get("/api/回读证").json()) == 票前

    # 同一边缘、所见正确 → 回读成功 → 落旁证
    r2 = _旁证(客, 边缘="e9", 版本="v@3")
    assert r2["回读成功"] is True and r2["正式确认数"] == 前["正式确认数"]
    assert r2["旁证数"] == 1


# ------------------------------------------------------------ 夹具2


def test_新版入轨后旧旁证不挂新版(客):
    _铺(客, 票="票-old", 版本="v@3")
    _确认(客, 票="票-old")
    客.post("/api/失效", json={"版本键": "v@3"})

    客.post("/api/入轨", json={"版本": [{"开关键": "k", "版本号": 4, "版本键": "v@4", "载荷": {"a": 2}}]})
    客.post("/api/下发", json={"票号": "票-new", "版本键": "v@4", "桶键": "b10"})

    r = _旁证(客, 票="票-old", 版本="v@3")
    assert r["口径"] == "旁证"

    旧 = 客.get("/api/票翻查", params={"票号": "票-old"}).json()
    new = 客.get("/api/票翻查", params={"票号": "票-new"}).json()
    assert 旧["旁证数"] == 1
    assert new["旁证数"] == 0, "旧旁证不得挂到新版票"
    assert all(p["版本键"] == "v@3" for p in 旧["旁证"])
    assert all(p["版本键"] == "v@4" for p in new["旁证"])

    # 新版本纪元高于旧票纪元；旧票 gate 因纪元/失效双拒
    g_old = 客.post("/api/放量门", json={"票号": "票-old", "门槛": 0}).json()
    g_new = 客.post("/api/放量门", json={"票号": "票-new", "门槛": 0}).json()
    assert g_old["判定"] == "拒绝" and g_old["版本有效"] is False
    assert g_new["判定"] == "放行"


def test_旧票旁证不得篡改纪元(客):
    _铺(客, 票="票-old", 版本="v@3")
    客.post("/api/失效", json={"版本键": "v@3"})
    客.post("/api/入轨", json={"版本": [{"开关键": "k", "版本号": 4, "版本键": "v@4", "载荷": {}}]})
    _旁证(客, 票="票-old", 版本="v@3")
    p = 客.get("/api/票翻查", params={"票号": "票-old"}).json()["旁证"][0]
    assert p["版本键"] == "v@3"
    assert p["纪元"] == 1


# ------------------------------------------------------------ 夹具3：并发


def test_失效与回声并发不得复活旧票_抢锁失败闭(客):
    _铺(客)
    _确认(客)
    客.post("/api/失效", json={"版本键": "v@3"})
    基线 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()

    # 另开一条连接持写锁，模拟并发失效/入轨持锁
    from app import db

    占 = sqlite3.connect(db.库路径, timeout=0.5)
    try:
        占.execute("BEGIN IMMEDIATE")
        r = 客.post("/api/回声", json={
            "票号": "票-t", "边缘键": "e1", "所见版本键": "v@3", "写锁秒": 0.05,
        })
        assert r.status_code == 503, "抢不到写锁必须失败闭"
    finally:
        占.rollback()
        占.close()

    后 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()
    assert 后["票"]["状态"] == "已失效"
    assert 后["正式确认数"] == 基线["正式确认数"]
    assert 后["旁证数"] == 基线["旁证数"], "失败闭不得留半截旁证"

    g = 客.post("/api/放量门", json={"票号": "票-t", "门槛": 1}).json()
    assert g["判定"] == "拒绝"


def test_失效后下发不得复活(客):
    _铺(客)
    客.post("/api/失效", json={"版本键": "v@3"})
    r = 客.post("/api/下发", json={"票号": "票-复活", "版本键": "v@3", "桶键": "b10"})
    assert r.status_code in (400, 409)


def test_同一边缘反复迟推只留一行且册去重(客):
    _铺(客)
    _确认(客)
    客.post("/api/失效", json={"版本键": "v@3"})
    for _ in range(3):
        r = _旁证(客, 边缘="e1")
        assert r["口径"] == "旁证"
    行们 = 客.get("/api/回声旁证", params={"票号": "票-t"}).json()
    assert len(行们) == 1, "同一票同一边缘反复迟推不得刷出多行"
    assert 行们[0]["边缘键册"] == "e1"


def test_边缘键册按票去重保序(客):
    _铺(客)
    客.post("/api/失效", json={"版本键": "v@3"})
    for e in ["e1", "e2", "e1", "e3"]:
        _旁证(客, 边缘=e)
    行们 = 客.get("/api/回声旁证", params={"票号": "票-t"}).json()
    assert len(行们) == 3
    assert all(x["边缘键册"] == "e1,e2,e3" for x in 行们)


def test_所见不符记偏差且不进正式确认集(客):
    _铺(客)
    r = 客.post("/api/回读", json={
        "票号": "票-t", "边缘键": "e1", "所见版本键": "v@X",
    }).json()
    assert r["口径"] == "偏差" and r["回读成功"] is True and r["正式确认"] is False
    assert r["正式确认数"] == 0
    证 = 客.get("/api/回读证").json()
    assert len(证) == 1 and 证[0]["结果"] == "偏差"
    g = 客.post("/api/放量门", json={"票号": "票-t", "门槛": 1}).json()
    assert g["判定"] == "拒绝"


def test_失效幂等不重复推进也不重复写命运(客):
    _铺(客)
    _确认(客)
    一 = 客.post("/api/失效", json={"版本键": "v@3"}).json()
    n命 = len(客.get("/api/命运账").json())
    二 = 客.post("/api/失效", json={"版本键": "v@3"}).json()
    assert 一["幂等"] is False and 二["幂等"] is True
    assert len(客.get("/api/命运账").json()) == n命


# ------------------------------------------------------------ 命运账翻查


def test_命运账可按票号翻旁证行号与边缘键(客):
    _铺(客)
    _确认(客, 边缘="e1")
    客.post("/api/失效", json={"版本键": "v@3"})
    r = _旁证(客, 边缘="e2")
    assert isinstance(r["旁证行号"], int) and r["旁证行号"] > 0

    翻 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()
    旁证命 = [d for d in 翻["命运"] if d["对象类型"] == "回声旁证"]
    assert len(旁证命) == 1
    行号 = r["旁证行号"]
    assert f"旁证行#{行号}" in 旁证命[0]["说明"]
    assert "e2" in 旁证命[0]["说明"]
    行 = 客.get("/api/回声旁证", params={"票号": "票-t"}).json()[0]
    assert 行["编号"] == 行号
    assert 行["边缘键"] == "e2"
    assert "e2" in 行["边缘键册"]


def test_旁证不进正式确认集(客):
    _铺(客)
    _确认(客, 边缘="e1")
    客.post("/api/失效", json={"版本键": "v@3"})
    _旁证(客, 边缘="e2")
    _旁证(客, 边缘="e3")
    正 = 客.get("/api/回读证").json()
    assert {x["边缘键"] for x in 正} == {"e1"}, "正式回读只应含失效前的确认"
    旁 = 客.get("/api/回声旁证").json()
    assert {x["边缘键"] for x in 旁} == {"e2", "e3"}
    g = 客.post("/api/放量门", json={"票号": "票-t", "门槛": 2}).json()
    assert g["判定"] == "拒绝" and g["正式确认数"] == 1 and g["旁证数"] == 2


# ------------------------------------------------------------ 压测脚本


def test_回声压测连续两次迟到推送不回升(客):
    _铺(客)
    _确认(客, 边缘="e1")
    _确认(客, 边缘="e2")
    客.post("/api/失效", json={"版本键": "v@3"})
    基线 = 客.get("/api/票翻查", params={"票号": "票-t"}).json()["正式确认数"]

    for i in range(2):
        r = _旁证(客, 边缘=f"e{i + 1}")
        assert r["正式确认数"] == 基线
        g = 客.post("/api/放量门", json={"票号": "票-t", "门槛": 2}).json()
        assert g["判定"] == "拒绝"
        assert g["正式确认数"] == 基线

    assert 客.get("/api/票翻查", params={"票号": "票-t"}).json()["正式确认数"] == 基线


# ------------------------------------------------------------ 贯验协同


def test_贯验覆盖旁证与放量门(客):
    _铺(客)
    _确认(客, 边缘="e1")
    客.post("/api/失效", json={"版本键": "v@3"})
    _旁证(客, 边缘="e2")
    客.post("/api/放量门", json={"票号": "票-t", "门槛": 1})
    g = 客.post("/api/贯验").json()
    assert g["是否通过"] is True, g["说明"]
    assert g["旁证数"] == 1


def test_贯验能抓出放量门误放行(客):
    _铺(客)
    _确认(客, 边缘="e1")
    客.post("/api/放量门", json={"票号": "票-t", "门槛": 1})
    客.post("/api/失效", json={"版本键": "v@3"})
    # 人为塞一条已失效票的「放行」判定，贯验必须抓到
    from app import db

    conn = sqlite3.connect(db.库路径)
    conn.execute(
        "INSERT INTO 放量门(票号,版本键,判定,版本有效,判定时) VALUES ('票-t','v@3','放行',1,'now')"
    )
    conn.commit()
    conn.close()
    g = 客.post("/api/贯验").json()
    assert g["是否通过"] is False
    assert "放量门放行" in g["说明"]
