import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

数据目录 = Path(os.environ.get("数据目录", Path(__file__).resolve().parent.parent / "data"))
夹具目录 = Path(os.environ.get("夹具目录", Path(__file__).resolve().parent.parent.parent / "fixtures"))
库路径 = 数据目录 / "灰度轨.db"
默认写锁秒 = float(os.environ.get("写锁秒", "5.0"))

_本线 = threading.local()


def 连接(写锁秒: float | None = None) -> sqlite3.Connection:
    数据目录.mkdir(parents=True, exist_ok=True)
    if 写锁秒 is None:
        写锁秒 = getattr(_本线, "写锁秒", 默认写锁秒)
    c = sqlite3.connect(库路径, timeout=写锁秒)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


@contextmanager
def 压写锁秒(秒):
    """把当前线程的写锁等待压到 秒，退出即还原。

    压测/夹具用它把并发互斥压成失败闭。用上下文管理器而非裸设，
    避免覆盖值跨请求泄漏。
    """
    旧 = getattr(_本线, "写锁秒", None)
    _本线.写锁秒 = float(秒)
    try:
        yield
    finally:
        if 旧 is None:
            _本线.__dict__.pop("写锁秒", None)
        else:
            _本线.写锁秒 = 旧


def 开写(conn: sqlite3.Connection) -> None:
    """以写锁开事务。抢不到锁一律失败闭，绝不静默降级成无锁写。"""
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        消息 = str(e).lower()
        if "locked" in 消息 or "busy" in 消息:
            raise HTTPException(503, "写闸忙：并发互斥失败闭")
        raise
