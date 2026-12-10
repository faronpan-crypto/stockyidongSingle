# -*- coding: utf-8 -*-
"""妖股画像：评分 / 龙头角色 / 游资偏好 / 入选逻辑 / 本地历史存档。

表 yaogu_history 每次扫描或监测把妖股落库，下次打开弹窗先展示上次结果。
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from data.db import DB_PATH

HOTMONEY_RULES = (
    # (条件说明, 匹配函数, 结论)
    ("高位连板", lambda r: r.get("boards", 0) >= 4,
     "赵老哥 / 小鳄鱼 / 孙哥(古北路)：高位接力与加速板"),
    ("三板梯队", lambda r: 2 <= r.get("boards", 0) <= 3,
     "章盟主 / 作手新一：三板以内打板接力"),
    ("首板低价", lambda r: r.get("boards", 0) <= 1 and (r.get("cap") or 0) < 120,
     "佛山无影脚 / 成都系：首板低吸与快速封板"),
    ("量化活跃", lambda r: (r.get("mentions") or 0) >= 6,
     "拉萨天团(量化) / 机构席位：高频与量化打板"),
    ("大市值", lambda r: (r.get("cap") or 0) >= 300,
     "机构席位 / 北向资金：波段与趋势资金"),
    ("情绪冰点", lambda r: "冰点" in str(r.get("mood_txt", "")),
     "炒股养家 / 涅槃重升：冰点试错与情绪修复"),
    ("题材龙头", lambda r: r.get("industry") not in ("", "—", None),
     "温州帮 / 苏州帮：题材联动与板块合力"),
)


def ensure_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS yaogu_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT, code TEXT, name TEXT,
        boards INTEGER, score REAL, role TEXT, strength TEXT,
        hotmoney TEXT, logic TEXT, features TEXT,
        industry TEXT, calendar TEXT, tags TEXT, updated TEXT,
        UNIQUE(date, code))""")


def calendar_note(code, name=""):
    try:
        from ui.tab_finance_calendar import calendar_tag
        tag = calendar_tag(code, name)
        return tag or "—"
    except Exception:
        return "—"


def profile(row: dict) -> dict:
    """给单只妖股打分并生成画像。"""
    boards = int(row.get("boards", 0) or 0)
    mentions = int(row.get("mentions", 0) or 0)
    mood = float(row.get("mood", 50) or 50)
    total = float(row.get("total", 50) or 50)
    pct5 = float(row.get("pct5", 0) or 0)
    pos60 = float(row.get("pos60", 50) or 50)
    cap = float(row.get("cap", 0) or 0)
    ind = str(row.get("industry", "") or "—")

    score = 32 + min(38, boards * 7.5) + min(14, mentions * 1.8)
    score += (mood - 50) * 0.22 + max(-5, min(8, pct5 * 0.25))
    score += max(-4, min(4, (55 - pos60) * 0.08))
    score += (total - 50) * 0.18
    score = round(max(0.0, min(96.0, score)), 1)

    if boards >= 4:
        role = "龙头（高标）"
    elif boards == 3:
        role = "龙头候选"
    elif boards == 2:
        role = "中军/二板"
    elif cap >= 300 and boards <= 1:
        role = "板块中军"
    elif pct5 >= 10:
        role = "补涨/加速"
    elif mentions <= 1:
        role = "独立个股"
    else:
        role = "跟风"

    strength = ("强" if score >= 72 else "中强" if score >= 58
                else "中性" if score >= 45 else "偏弱")

    hots = [desc for _n, fn, desc in HOTMONEY_RULES if fn(row)]
    hotmoney = "；".join(hots[:2]) or "暂未识别（需结合龙虎榜）"

    reasons = []
    if boards >= 2:
        reasons.append(f"连续 {boards} 板，属于情绪高位接力")
    elif boards == 1:
        reasons.append("首板启动，需看次日溢价与承接")
    if mentions >= 5:
        reasons.append(f"资讯提及 {mentions} 次，题材关注度高")
    if pct5 >= 20:
        reasons.append(f"5 日涨幅 {pct5:+.0f}%，资金明显加速")
    if pos60 >= 80:
        reasons.append("处 60 日高位，追高风险大")
    elif pos60 <= 35:
        reasons.append("处 60 日低位，空间相对充足")
    if "冰点" in str(row.get("mood_txt", "")):
        reasons.append("情绪冰点期，首板试错成功率更高")
    if not reasons:
        reasons.append("暂无显著驱动，多为消息面脉冲")
    logic = "；".join(reasons)

    feats = []
    feats.append("连板加速" if boards >= 3 else "首板" if boards == 1 else "未涨停")
    feats.append("高位" if pos60 >= 80 else "低位" if pos60 <= 35 else "中位")
    if cap:
        feats.append("大盘股" if cap >= 300 else "小盘股" if cap < 80 else "中盘")
    if pct5 >= 20:
        feats.append("短期急涨")
    features = " / ".join(feats)

    tags = []
    if boards >= 3:
        tags.append("妖股")
    if pos60 >= 80:
        tags.append("高位")
    if ind and ind != "—":
        tags.append(ind)

    return {"score": score, "role": role, "strength": strength,
            "hotmoney": hotmoney, "logic": logic, "features": features,
            "industry": ind, "calendar": calendar_note(
                str(row.get("code", "")), str(row.get("name", ""))),
            "tags": ",".join(tags)}


def save_rows(rows, date=None):
    if not rows:
        return 0
    date = date or dt.date.today().isoformat()
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    n = 0
    try:
        conn = sqlite3.connect(DB_PATH)
        ensure_table(conn)
        for r in rows:
            p = profile(r)
            conn.execute(
                "INSERT OR REPLACE INTO yaogu_history(date,code,name,boards,"
                "score,role,strength,hotmoney,logic,features,industry,"
                "calendar,tags,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (date, str(r.get("code", "")), str(r.get("name", "")),
                 int(r.get("boards", 0) or 0), p["score"], p["role"],
                 p["strength"], p["hotmoney"], p["logic"], p["features"],
                 p["industry"], p["calendar"], p["tags"], now))
            n += 1
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[妖股画像] 保存失败: {e}", flush=True)
    return n


def load_recent(days=7, limit=300):
    """读取最近 N 天妖股历史（按日期倒序、评分倒序）。"""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    try:
        conn = sqlite3.connect(DB_PATH)
        ensure_table(conn)
        rows = conn.execute(
            "SELECT date,code,name,boards,score,role,strength,hotmoney,"
            "logic,features,industry,calendar,tags FROM yaogu_history "
            "WHERE date>=? ORDER BY date DESC, score DESC LIMIT ?",
            (since, limit)).fetchall()
        conn.close()
        return [{"date": r[0], "code": r[1], "name": r[2], "boards": r[3],
                 "score": r[4], "role": r[5], "strength": r[6],
                 "hotmoney": r[7], "logic": r[8], "features": r[9],
                 "industry": r[10], "calendar": r[11], "tags": r[12]}
                for r in rows]
    except Exception as e:
        print(f"[妖股画像] 读取失败: {e}", flush=True)
        return []


def rows_for(code, days=7):
    return [r for r in load_recent(days, 500)
            if str(r.get("code")) == str(code)]


def to_json(rows):
    try:
        return json.dumps(rows, ensure_ascii=False, default=str)
    except Exception:
        return "[]"
