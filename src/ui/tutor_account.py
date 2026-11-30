"""👤 家教辅导 · 用户账号与学习档案

默认为「通用模式」(无需登录)。
登录后对该账号的 搜索/浏览/试卷/错题 做个性化记录、分析与回溯:
  users       账号 + 学生信息 (年龄/年级/学段/学习情况/地域/教材)
  activity    搜索 & 浏览记录
  quizzes     每次在线答题成绩
  wrongs      错题本
  exams       归集的试卷
管理员可增删改用户; 登录用户可改自己密码与资料。
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

try:
    from ui.exam_ai import call_deepseek
except Exception:  # pragma: no cover
    call_deepseek = None

_DB_DIR = os.path.join(os.path.expanduser("~"), ".tutor_helper")
_DB_PATH = os.path.join(_DB_DIR, "accounts.db")
_LOCK = threading.Lock()
_CURRENT = {"user": None}

DEFAULT_ADMIN = ("admin", "admin123")


# ─────────────────────────────────────────────
# 数据库
# ─────────────────────────────────────────────
def _conn():
    os.makedirs(_DB_DIR, exist_ok=True)
    c = sqlite3.connect(_DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def _init_db():
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT DEFAULT 'student',
            name TEXT DEFAULT '',
            age TEXT DEFAULT '',
            stage TEXT DEFAULT '小学',
            grade TEXT DEFAULT '',
            subject TEXT DEFAULT '',
            learning_status TEXT DEFAULT '',
            region TEXT DEFAULT '上海',
            textbook TEXT DEFAULT '部编版',
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS activity(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            kind TEXT, content TEXT, ts TEXT);
        CREATE TABLE IF NOT EXISTS quizzes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            subject TEXT, total INTEGER, correct INTEGER, score INTEGER, ts TEXT);
        CREATE TABLE IF NOT EXISTS wrongs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            question TEXT, student_ans TEXT, correct_ans TEXT, ts TEXT);
        CREATE TABLE IF NOT EXISTS exams(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            title TEXT, content TEXT, ts TEXT);
        """)


_init_db()


def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()


def _new_salt() -> str:
    return secrets.token_hex(16)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _seed_admin():
    """首次运行: 若一个用户都没有, 建立默认管理员"""
    with _conn() as c:
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
        salt = _new_salt()
        c.execute("INSERT INTO users(username,password_hash,salt,role,name,created_at) "
                  "VALUES(?,?,?,?,?,?)",
                  (DEFAULT_ADMIN[0], _hash(DEFAULT_ADMIN[1], salt), salt,
                   "admin", "管理员", _now()))


_seed_admin()


# ─────────────────────────────────────────────
# 会话
# ─────────────────────────────────────────────
def get_current_user():
    return dict(_CURRENT["user"]) if _CURRENT["user"] else None


def is_admin() -> bool:
    u = get_current_user()
    return bool(u and u.get("role") == "admin")


def account_label() -> str:
    u = get_current_user()
    if not u:
        return "👤 登录"
    return f"👤 {u.get('name') or u.get('username')} ▾"


def login(username: str, password: str):
    with _conn() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (username.strip(),)).fetchone()
    if not row:
        return False, "用户不存在"
    if _hash(password, row["salt"]) != row["password_hash"]:
        return False, "密码错误"
    _CURRENT["user"] = dict(row)
    return True, "ok"


def logout():
    _CURRENT["user"] = None


# ─────────────────────────────────────────────
# 用户 CRUD
# ─────────────────────────────────────────────
def list_users():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM users ORDER BY id")]


def create_user(username: str, password: str, **fields):
    username = (username or "").strip()
    if not username:
        return False, "用户名不能为空"
    if len(password or "") < 4:
        return False, "密码至少 4 位"
    salt = _new_salt()
    cols = ["username", "password_hash", "salt", "role", "name", "age", "stage",
            "grade", "subject", "learning_status", "region", "textbook", "created_at"]
    vals = [username, _hash(password, salt), salt,
            fields.get("role", "student"), fields.get("name", ""), fields.get("age", ""),
            fields.get("stage", "小学"), fields.get("grade", ""), fields.get("subject", ""),
            fields.get("learning_status", ""), fields.get("region", "上海"),
            fields.get("textbook", "部编版"), _now()]
    try:
        with _conn() as c:
            c.execute(f"INSERT INTO users({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
    except sqlite3.IntegrityError:
        return False, "用户名已存在"
    return True, "ok"


def update_user(uid: int, **fields):
    allow = ("name", "age", "stage", "grade", "subject",
             "learning_status", "region", "textbook", "role")
    sets, vals = [], []
    for k in allow:
        if k in fields:
            sets.append(f"{k}=?")
            vals.append(fields[k])
    if not sets:
        return False, "无修改"
    vals.append(uid)
    with _conn() as c:
        c.execute(f"UPDATE users SET {','.join(sets)} WHERE id=?", vals)
    if _CURRENT["user"] and _CURRENT["user"]["id"] == uid:
        with _conn() as c:
            row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if row:
            _CURRENT["user"] = dict(row)
    return True, "ok"


def delete_user(uid: int):
    cur = get_current_user()
    if cur and cur["id"] == uid:
        return False, "不能删除当前登录账号"
    with _conn() as c:
        row = c.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        if row and row["username"] == DEFAULT_ADMIN[0]:
            return False, "默认管理员不可删除"
        c.execute("DELETE FROM users WHERE id=?", (uid,))
        for t in ("activity", "quizzes", "wrongs", "exams"):
            c.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    return True, "ok"


def reset_password(uid: int, new_password: str):
    if len(new_password or "") < 4:
        return False, "密码至少 4 位"
    salt = _new_salt()
    with _conn() as c:
        c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?",
                  (_hash(new_password, salt), salt, uid))
    return True, "ok"


def change_password(old: str, new: str):
    u = get_current_user()
    if not u:
        return False, "未登录"
    ok, msg = login(u["username"], old)
    if not ok:
        return False, "原密码不正确"
    return reset_password(u["id"], new)


# ─────────────────────────────────────────────
# 记录 (未登录时静默忽略)
# ─────────────────────────────────────────────
def _uid():
    u = get_current_user()
    return u["id"] if u else None


def record_search(keyword: str, n_results: int = 0):
    uid = _uid()
    if not uid:
        return
    with _LOCK, _conn() as c:
        c.execute("INSERT INTO activity(user_id,kind,content,ts) VALUES(?,?,?,?)",
                  (uid, "搜索", f"{keyword} ({n_results}条)", _now()))


def record_view(title: str, link: str = ""):
    uid = _uid()
    if not uid:
        return
    with _LOCK, _conn() as c:
        c.execute("INSERT INTO activity(user_id,kind,content,ts) VALUES(?,?,?,?)",
                  (uid, "浏览", f"{title} {link}".strip(), _now()))


def record_quiz(subject: str, total: int, correct: int, wrong_rows=None):
    """wrong_rows: [(题目, 孩子答案, 正确答案), ...]"""
    uid = _uid()
    if not uid:
        return
    with _LOCK, _conn() as c:
        c.execute("INSERT INTO quizzes(user_id,subject,total,correct,score,ts) VALUES(?,?,?,?,?,?)",
                  (uid, subject, total, correct, correct * 5, _now()))
        for q, stu, ans in (wrong_rows or []):
            c.execute("INSERT INTO wrongs(user_id,question,student_ans,correct_ans,ts) VALUES(?,?,?,?,?)",
                      (uid, q, stu, ans, _now()))


def record_exam(title: str, content: str):
    uid = _uid()
    if not uid:
        return
    with _LOCK, _conn() as c:
        c.execute("INSERT INTO exams(user_id,title,content,ts) VALUES(?,?,?,?)",
                  (uid, title, content, _now()))


def get_activity(limit: int = 50):
    uid = _uid()
    if not uid:
        return []
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM activity WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


def clear_wrongs():
    """清空当前账号错题本, 返回删除条数"""
    uid = _uid()
    if not uid:
        return 0
    with _LOCK, _conn() as c:
        n = c.execute("SELECT COUNT(*) FROM wrongs WHERE user_id=?", (uid,)).fetchone()[0]
        c.execute("DELETE FROM wrongs WHERE user_id=?", (uid,))
    return n


def get_wrongs(limit: int = 100):
    uid = _uid()
    if not uid:
        return []
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM wrongs WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


def get_quizzes(limit: int = 50):
    uid = _uid()
    if not uid:
        return []
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM quizzes WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


def get_exams(limit: int = 50):
    uid = _uid()
    if not uid:
        return []
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM exams WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


# ─────────────────────────────────────────────
# UI: 登录
# ─────────────────────────────────────────────
def _center(win, w, h):
    win.update_idletasks()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 40)}")


def _btn(parent, text, bg, fg, cmd, font=("Microsoft YaHei", 18, "bold"), padx=14, pady=4):
    b = tk.Button(parent, text=text, font=font, bg=bg, fg=fg, relief="flat",
                  padx=padx, pady=pady, cursor="hand2", command=cmd,
                  activebackground=bg, activeforeground=fg)
    return b


def open_login_dialog(master, on_change=None):
    bg, white, text_c = "#FFF8F0", "#FFFFFF", "#2C3E50"
    win = tk.Toplevel(master)
    win.title("👤 登录家教辅导")
    win.configure(bg=bg)
    _center(win, 520, 400)
    tk.Label(win, text="👤 登录家教辅导", bg=bg, fg="#FF6B9D",
             font=("Microsoft YaHei", 26, "bold")).pack(pady=(24, 4))
    tk.Label(win, text="不登录 = 通用模式 (记录不保存)", bg=bg, fg="#7F8C8D",
             font=("Microsoft YaHei", 16)).pack(pady=(0, 14))

    form = tk.Frame(win, bg=bg); form.pack()
    tk.Label(form, text="用户名:", bg=bg, fg=text_c,
             font=("Microsoft YaHei", 18)).grid(row=0, column=0, sticky="e", pady=6)
    u_var = tk.StringVar()
    tk.Entry(form, textvariable=u_var, font=("Microsoft YaHei", 20), width=18).grid(
        row=0, column=1, pady=6)
    tk.Label(form, text="密　码:", bg=bg, fg=text_c,
             font=("Microsoft YaHei", 18)).grid(row=1, column=0, sticky="e", pady=6)
    p_var = tk.StringVar()
    p_entry = tk.Entry(form, textvariable=p_var, show="●", font=("Microsoft YaHei", 20), width=18)
    p_entry.grid(row=1, column=1, pady=6)

    hint = tk.Label(win, text="管理员默认账号 admin / admin123 (首次登录后请改密码)",
                    bg=bg, fg="#9B7ED8", font=("Microsoft YaHei", 14))
    hint.pack(pady=(8, 2))
    err = tk.Label(win, text="", bg=bg, fg="#C62828", font=("Microsoft YaHei", 16, "bold"))
    err.pack()

    def _do_login(*_):
        ok, msg = login(u_var.get(), p_var.get())
        if not ok:
            err.config(text=f"❌ {msg}")
            return
        win.destroy()
        if on_change:
            on_change()
        cur = get_current_user()
        messagebox.showinfo("欢迎", f"欢迎回来，{cur.get('name') or cur['username']}！\n学习记录将自动保存到你的账号。")

    _btn(win, "登 录", "#A8D8EA", "white", _do_login).pack(pady=10)
    return win
    p_entry.bind("<Return>", _do_login)
    u_var.set("admin")
    p_entry.focus_set()


# ─────────────────────────────────────────────
# UI: 账号中心 / 个人资料 / 学习报告 / 管理员
# ─────────────────────────────────────────────
def open_account_center(master, refresh_cb=None):
    u = get_current_user()
    if not u:
        open_login_dialog(master, refresh_cb)
        return

    bg, text_c = "#FFF8F0", "#2C3E50"
    win = tk.Toplevel(master)
    win.title("👤 我的账号")
    win.configure(bg=bg)
    _center(win, 560, 480)

    who = u.get("name") or u["username"]
    tk.Label(win, text=f"👤 {who}", bg=bg, fg="#FF6B9D",
             font=("Microsoft YaHei", 26, "bold")).pack(pady=(18, 2))
    info = (f"{u.get('stage','')}{u.get('grade','')} · {u.get('region','')} · "
            f"{u.get('textbook','')} · {u.get('subject','') or '全科'}")
    tk.Label(win, text=info, bg=bg, fg="#7F8C8D",
             font=("Microsoft YaHei", 16)).pack(pady=(0, 10))

    def _wrap(fn):
        def _inner():
            win.destroy()
            fn(master, refresh_cb)
        return _inner

    _btn(win, "📊 学习报告 (搜索/错题/试卷/薄弱点)", "#C8F0DB", "#3DBA78",
         _wrap(open_learning_report)).pack(fill=tk.X, padx=60, pady=5)
    _btn(win, "✏️ 修改资料与密码", "#E0D4F5", "#9B7ED8",
         _wrap(lambda m, cb: open_profile_dialog(m, cb, u["id"]))).pack(fill=tk.X, padx=60, pady=5)
    if u.get("role") == "admin":
        _btn(win, "👥 用户管理 (增/删/改)", "#FFE492", "#8B6914",
             _wrap(open_admin_dialog)).pack(fill=tk.X, padx=60, pady=5)

    def _logout():
        logout()
        win.destroy()
        if refresh_cb:
            refresh_cb()
        messagebox.showinfo("已退出", "已回到通用模式，不再记录学习数据。")

    _btn(win, "🚪 退出登录", "#FFFFFF", "#7F8C8D", _logout).pack(fill=tk.X, padx=60, pady=(18, 5))
    return win


_PROFILE_FIELDS = [
    ("name", "学生姓名"), ("age", "年龄"), ("stage", "学段"), ("grade", "年级"),
    ("subject", "关注学科"), ("learning_status", "学习情况"),
    ("region", "地域"), ("textbook", "教材版本"),
]


def open_profile_dialog(master, refresh_cb=None, uid=None):
    u = get_current_user()
    if not u:
        return
    bg, text_c = "#FFF8F0", "#2C3E50"
    win = tk.Toplevel(master)
    win.title("✏️ 资料与密码")
    win.configure(bg=bg)
    _center(win, 700, 640)

    tk.Label(win, text="✏️ 修改学生资料", bg=bg, fg="#9B7ED8",
             font=("Microsoft YaHei", 22, "bold")).pack(pady=(14, 6))
    form = tk.Frame(win, bg=bg); form.pack(padx=30)
    vars_ = {}
    for i, (k, label) in enumerate(_PROFILE_FIELDS):
        tk.Label(form, text=f"{label}:", bg=bg, fg=text_c,
                 font=("Microsoft YaHei", 17)).grid(row=i // 2, column=(i % 2) * 2,
                                                    sticky="e", padx=6, pady=5)
        v = tk.StringVar(value=str(u.get(k) or ""))
        if k in ("stage", "textbook", "region", "grade"):
            vals = {"stage": ["小学", "初中", "高中"],
                    "textbook": ["部编版", "人教版", "沪教版", "北师大版", "苏教版", "外研版"],
                    "region": ["上海", "北京", "江苏", "浙江", "广东", "其他"],
                    "grade": ["一年级", "二年级", "三年级", "四年级", "五年级", "六年级",
                              "初一", "初二", "初三", "高一", "高二", "高三"]}[k]
            ttk.Combobox(form, textvariable=v, values=vals, width=16,
                         font=("Microsoft YaHei", 16)).grid(
                row=i // 2, column=(i % 2) * 2 + 1, pady=5, padx=(0, 18))
        else:
            tk.Entry(form, textvariable=v, width=18, font=("Microsoft YaHei", 16)).grid(
                row=i // 2, column=(i % 2) * 2 + 1, pady=5, padx=(0, 18))
        vars_[k] = v

    tk.Label(win, text="🔑 修改密码 (不改请留空)", bg=bg, fg="#9B7ED8",
             font=("Microsoft YaHei", 20, "bold")).pack(pady=(14, 4))
    pform = tk.Frame(win, bg=bg); pform.pack()
    tk.Label(pform, text="原密码:", bg=bg, fg=text_c, font=("Microsoft YaHei", 17)).grid(row=0, column=0, padx=4, pady=4)
    old_v = tk.StringVar(); tk.Entry(pform, textvariable=old_v, show="●", width=14,
                                    font=("Microsoft YaHei", 16)).grid(row=0, column=1, padx=4)
    tk.Label(pform, text="新密码:", bg=bg, fg=text_c, font=("Microsoft YaHei", 17)).grid(row=0, column=2, padx=4)
    new_v = tk.StringVar(); tk.Entry(pform, textvariable=new_v, show="●", width=14,
                                    font=("Microsoft YaHei", 16)).grid(row=0, column=3, padx=4)

    def _save():
        update_user(u["id"], **{k: v.get().strip() for k, v in vars_.items()})
        if new_v.get().strip():
            ok, msg = change_password(old_v.get(), new_v.get().strip())
            if not ok:
                messagebox.showerror("改密失败", msg)
                return
        win.destroy()
        if refresh_cb:
            refresh_cb()
        messagebox.showinfo("已保存", "资料已更新")

    _btn(win, "💾 保存", "#C8F0DB", "#3DBA78", _save).pack(pady=14)
    return win


def open_admin_dialog(master, refresh_cb=None):
    if not is_admin():
        messagebox.showwarning("无权限", "仅管理员可管理用户")
        return
    bg, text_c = "#FFF8F0", "#2C3E50"
    win = tk.Toplevel(master)
    win.title("👥 用户管理")
    win.configure(bg=bg)
    _center(win, 1150, 720)

    tk.Label(win, text="👥 用户管理 (增 / 删 / 改 / 重置密码)", bg=bg, fg="#8B6914",
             font=("Microsoft YaHei", 22, "bold")).pack(pady=10)

    left = tk.Frame(win, bg=bg); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=12)
    right = tk.Frame(win, bg=bg); right.pack(side=tk.RIGHT, fill=tk.Y, padx=12, pady=6)

    style = ttk.Style()
    style.configure("TutorUser.Treeview", font=("Microsoft YaHei", 15), rowheight=32)
    cols = ("username", "name", "role", "grade", "region", "textbook")
    tv = ttk.Treeview(left, columns=cols, show="headings", style="TutorUser.Treeview", height=18)
    for c, t, w in zip(cols, ("用户名", "姓名", "角色", "年级", "地域", "教材"),
                       (140, 120, 90, 110, 90, 120)):
        tv.heading(c, text=t); tv.column(c, width=w, anchor="w")
    tv.pack(fill=tk.BOTH, expand=True)

    users = {u["id"]: u for u in list_users()}
    for u in users.values():
        tv.insert("", "end", iid=str(u["id"]),
                  values=(u["username"], u["name"], u["role"], u["grade"],
                          u["region"], u["textbook"]))

    # 右侧表单
    fvars = {}
    labels = [("username", "用户名"), ("password", "密码(新增/重置)"), ("name", "姓名"),
              ("age", "年龄"), ("stage", "学段"), ("grade", "年级"), ("subject", "关注学科"),
              ("learning_status", "学习情况"), ("region", "地域"), ("textbook", "教材"),
              ("role", "角色(student/admin)")]
    for i, (k, t) in enumerate(labels):
        tk.Label(right, text=t, bg=bg, fg=text_c, font=("Microsoft YaHei", 15)).grid(
            row=i, column=0, sticky="e", padx=4, pady=3)
        v = tk.StringVar()
        tk.Entry(right, textvariable=v, width=20, font=("Microsoft YaHei", 15),
                 show="●" if k == "password" else "").grid(row=i, column=1, padx=4, pady=3)
        fvars[k] = v

    cur = {"id": None}

    def _load(_e=None):
        sel = tv.selection()
        if not sel:
            return
        u = users[int(sel[0])]
        cur["id"] = u["id"]
        for k, v in fvars.items():
            if k == "password":
                v.set("")
            else:
                v.set(str(u.get(k) or ""))

    tv.bind("<<TreeviewSelect>>", _load)

    def _new():
        cur["id"] = None
        tv.selection_remove(*tv.selection())
        for k, v in fvars.items():
            v.set("")
        fvars["stage"].set("小学"); fvars["region"].set("上海")
        fvars["textbook"].set("部编版"); fvars["role"].set("student")

    def _save():
        fields = {k: fvars[k].get().strip() for k in fvars if k not in ("username", "password")}
        if cur["id"] is None:
            ok, msg = create_user(fvars["username"].get().strip(),
                                  fvars["password"].get().strip() or "123456", **fields)
            if not ok:
                messagebox.showerror("新增失败", msg); return
        else:
            update_user(cur["id"], **fields)
            if fvars["password"].get().strip():
                reset_password(cur["id"], fvars["password"].get().strip())
        win.destroy()
        open_admin_dialog(master, refresh_cb)

    def _delete():
        if cur["id"] is None:
            return
        u = users[cur["id"]]
        if not messagebox.askyesno("确认", f"删除用户「{u['username']}」及其全部学习记录?"):
            return
        ok, msg = delete_user(cur["id"])
        if not ok:
            messagebox.showerror("删除失败", msg); return
        win.destroy()
        open_admin_dialog(master, refresh_cb)

    _btn(right, "➕ 新增用户", "#C8F0DB", "#3DBA78", _new).grid(row=len(labels), column=0, pady=(10, 3))
    _btn(right, "💾 保存/修改", "#A8D8EA", "white", _save).grid(row=len(labels), column=1, pady=(10, 3))
    _btn(right, "🗑️ 删除用户", "#FFD6E8", "#FF6B9D", _delete).grid(row=len(labels) + 1, column=1, pady=3)
    return win


def open_learning_report(master, refresh_cb=None):
    u = get_current_user()
    if not u:
        messagebox.showinfo("提示", "请先登录")
        return
    bg, text_c, white = "#FFF8F0", "#2C3E50", "#FFFFFF"
    win = tk.Toplevel(master)
    win.title(f"📊 学习报告 — {u.get('name') or u['username']}")
    win.configure(bg=bg)
    _center(win, 1180, 800)

    tk.Label(win, text=f"📊 {u.get('name') or u['username']} 的学习档案", bg=bg, fg="#3DBA78",
             font=("Microsoft YaHei", 22, "bold")).pack(pady=8)

    style = ttk.Style()
    style.configure("TutorRep.TNotebook.Tab", font=("Microsoft YaHei", 16, "bold"), padding=[16, 6])
    nb = ttk.Notebook(win, style="TutorRep.TNotebook")
    nb.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)

    def _text_tab(title):
        f = tk.Frame(nb, bg=white); nb.add(f, text=title)
        t = tk.Text(f, font=("Microsoft YaHei", 16), bg=white, fg=text_c,
                    wrap="word", padx=10, pady=8, relief="flat")
        sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        return t

    # 搜索/浏览
    t_act = _text_tab("🔍 搜索/浏览")
    acts = get_activity(60)
    if acts:
        for a in acts:
            t_act.insert("end", f"[{a['ts']}] {a['kind']} · {a['content']}\n")
    else:
        t_act.insert("end", "暂无记录。登录后使用 🔎 信息搜索 会自动记录。")

    # 错题本
    t_wrong = _text_tab("❌ 错题本")
    wrongs = get_wrongs(80)
    if wrongs:
        for w in wrongs:
            t_wrong.insert("end", f"[{w['ts']}]\n  题目: {w['question']}\n"
                                  f"  孩子答: {w['student_ans']}   ✅ 正确: {w['correct_ans']}\n\n")
    else:
        t_wrong.insert("end", "暂无错题。做「在线答题」答错的题会自动进入错题本。")

    # 考试记录
    t_quiz = _text_tab("📝 考试记录")
    quizzes = get_quizzes(60)
    if quizzes:
        total_all = sum(q["total"] for q in quizzes)
        corr_all = sum(q["correct"] for q in quizzes)
        t_quiz.insert("end", f"累计 {len(quizzes)} 次练习 · 平均正确率 "
                             f"{int(corr_all * 100 / max(total_all, 1))}%\n" + "=" * 40 + "\n")
        for q in quizzes:
            t_quiz.insert("end", f"[{q['ts']}] {q['subject']} · {q['correct']}/{q['total']} · "
                                 f"{int(q['correct'] * 100 / max(q['total'], 1))}%\n")
    else:
        t_quiz.insert("end", "暂无考试记录。")

    # 试卷归集
    t_exam = _text_tab("📚 试卷归集")
    exams = get_exams(30)
    if exams:
        for e in exams:
            t_exam.insert("end", f"[{e['ts']}] {e['title']}\n{'-' * 40}\n{e['content'][:1500]}\n\n")
    else:
        t_exam.insert("end", "暂无归集的试卷。")

    # 薄弱点分析
    t_weak = _text_tab("🎯 薄弱点分析")
    total_all = sum(q["total"] for q in quizzes)
    corr_all = sum(q["correct"] for q in quizzes)
    if quizzes:
        t_weak.insert("end", f"📈 总体: {len(quizzes)} 次练习, 答对 {corr_all}/{total_all} "
                             f"({int(corr_all * 100 / max(total_all, 1))}%)\n")
        by_subj = {}
        for q in quizzes:
            s = q["subject"] or "其他"
            by_subj.setdefault(s, [0, 0])
            by_subj[s][0] += q["correct"]; by_subj[s][1] += q["total"]
        for s, (c, tt) in sorted(by_subj.items(), key=lambda kv: kv[1][0] / max(kv[1][1], 1)):
            t_weak.insert("end", f"  · {s}: {c}/{tt} ({int(c * 100 / max(tt, 1))}%)\n")
        t_weak.insert("end", f"\n❌ 最近错题 {min(len(wrongs), 15)} 条:\n")
        for w in wrongs[:15]:
            t_weak.insert("end", f"  · {w['question'][:70]}  (正确: {w['correct_ans']})\n")
    else:
        t_weak.insert("end", "暂无数据，先做几次在线答题吧。")
    t_weak.insert("end", "\n\n🤖 点下方按钮让 AI 生成个性化薄弱点分析与提升方案。")

    bar = tk.Frame(win, bg=bg); bar.pack(fill=tk.X, pady=6)

    def _ai_analyze():
        if call_deepseek is None:
            messagebox.showwarning("AI 不可用", "未找到 AI 模块")
            return
        if not quizzes and not wrongs:
            messagebox.showinfo("提示", "数据不足，先做几套题")
            return
        t_weak.delete("1.0", "end")
        t_weak.insert("1.0", "🤖 AI 正在分析学习数据...")
        nb.select(len(nb.tabs()) - 1)
        prof = (f"学生: {u.get('name') or u['username']}, {u.get('stage','')}{u.get('grade','')}, "
                f"地域 {u.get('region','')}, 教材 {u.get('textbook','')}, "
                f"学习情况: {u.get('learning_status','') or '未知'}")
        wrong_txt = "\n".join(f"- {w['question']} | 答: {w['student_ans']} | 正确: {w['correct_ans']}"
                              for w in wrongs[:30]) or "无"
        quiz_txt = "\n".join(f"- {q['ts']} {q['subject']} {q['correct']}/{q['total']}"
                             for q in quizzes[:20]) or "无"

        def _do():
            txt = call_deepseek(
                system_prompt="你是上海资深教研老师, 擅长根据错题诊断薄弱点并给出可执行提升方案。",
                user_prompt=f"""{prof}

练习记录:
{quiz_txt}

错题:
{wrong_txt}

请输出:
1. 🎯 薄弱知识点 (按严重程度排序, 说明依据)
2. 📉 错误类型分析 (概念/粗心/方法/词汇等, 占比判断)
3. 🗓️ 两周提升计划 (每天 15 分钟, 具体做什么)
4. 📌 给家长的建议 (2-3 条)
语言亲切具体, 不要空话。""",
                temperature=0.4, max_tokens=1600)

            def _back():
                t_weak.delete("1.0", "end")
                t_weak.insert("1.0", txt or "❌ AI 分析失败")
            win.after(0, _back)

        threading.Thread(target=_do, daemon=True).start()

    _btn(bar, "🤖 AI 薄弱点分析", "#E0D4F5", "#9B7ED8", _ai_analyze).pack(side=tk.LEFT, padx=16, pady=4)

    def _clear_wrongs():
        if not messagebox.askyesno("确认", "清空本账号的全部错题记录?\n(考试记录与试卷归集不受影响)"):
            return
        n = clear_wrongs()
        t_wrong.delete("1.0", "end")
        t_wrong.insert("1.0", f"已清空 {n} 条错题记录。")
        messagebox.showinfo("完成", f"已清空 {n} 条错题记录")

    _btn(bar, "🧹 清空错题本", "#FFD6E8", "#FF6B9D", _clear_wrongs).pack(side=tk.LEFT, padx=(0, 4), pady=4)
    _btn(bar, "关闭", "#FFFFFF", "#7F8C8D", win.destroy).pack(side=tk.RIGHT, padx=16, pady=4)
    return win
