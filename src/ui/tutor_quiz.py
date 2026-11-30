"""📝 通用 AI 在线答题 (语文 / 数学 / 英语 / 科学等全部学科)

流程: 选择 年级/学科/知识点/题型/题数 → AI 出题 → 在线作答 → 一键批改
      → 自动记入账号的考试记录与错题本 → 可让 AI 分析错题。
"""
from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter import font as tkfont

try:
    from ui.exam_ai import call_deepseek
except Exception:  # pragma: no cover
    call_deepseek = None

try:
    from ui.tutor_english_lab import _build_questions_for_word, _resolve_choice_answer, _norm_text
except Exception:  # pragma: no cover
    _build_questions_for_word = None
    _resolve_choice_answer = None
    _norm_text = None

try:
    from ui import tutor_account as _acct
except Exception:  # pragma: no cover
    _acct = None

BG = "#FFF8F0"
WHITE = "#FFFFFF"
TEXT = "#2C3E50"
PINK = "#FF6B9D"
MINT = "#3DBA78"
SKY = "#4A90C2"

GRADES = ["一年级", "二年级", "三年级", "四年级", "五年级", "六年级",
          "初一", "初二", "初三", "高一", "高二", "高三"]
SUBJECTS = ["语文", "数学", "英语", "物理", "化学", "生物", "科学", "历史", "地理", "道法"]
QTYPES = ["选择题", "填空题", "混合"]

_TYPE_DESC = {
    "选择题": "全部为单选题, 每题 3-4 个选项 (A/B/C/D)",
    "填空题": "全部为填空题, 题干用 ____ 表示空格",
    "混合": "选择题和填空题各占一半",
}


def _btn(parent, text, bg, fg, cmd, font=("Microsoft YaHei", 16, "bold"), padx=12, pady=3):
    return tk.Button(parent, text=text, font=font, bg=bg, fg=fg, relief="flat",
                     padx=padx, pady=pady, cursor="hand2", command=cmd,
                     activebackground=bg, activeforeground=fg)


def _center(win, w, h):
    win.update_idletasks()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 30)}")


# ─────────────────────────────────────────────
# 出题设置
# ─────────────────────────────────────────────
def open_quiz_setup(master, subject: str = "", topic: str = "", grade: str = ""):
    win = tk.Toplevel(master)
    win.title("📝 在线答题 — 出题设置")
    win.configure(bg=BG)
    _center(win, 640, 470)

    tk.Label(win, text="📝 AI 出题 · 在线答题", bg=BG, fg=PINK,
             font=("Microsoft YaHei", 24, "bold")).pack(pady=(18, 4))
    tk.Label(win, text="设置后点「开始答题」, AI 会按年级和知识点出题",
             bg=BG, fg="#7F8C8D", font=("Microsoft YaHei", 14)).pack(pady=(0, 12))

    form = tk.Frame(win, bg=BG); form.pack()
    g_var = tk.StringVar(value=grade or "四年级")
    s_var = tk.StringVar(value=subject or "语文")
    t_var = tk.StringVar(value=topic or "")
    ty_var = tk.StringVar(value="选择题")
    n_var = tk.StringVar(value="10")

    rows = [
        ("年级:", ttk.Combobox(form, textvariable=g_var, values=GRADES, width=14,
                              state="readonly", font=("Microsoft YaHei", 15))),
        ("学科:", ttk.Combobox(form, textvariable=s_var, values=SUBJECTS, width=14,
                              state="readonly", font=("Microsoft YaHei", 15))),
        ("知识点:", tk.Entry(form, textvariable=t_var, width=24, font=("Microsoft YaHei", 15))),
        ("题型:", ttk.Combobox(form, textvariable=ty_var, values=QTYPES, width=14,
                              state="readonly", font=("Microsoft YaHei", 15))),
        ("题数:", ttk.Combobox(form, textvariable=n_var, values=["5", "8", "10", "15", "20"],
                              width=14, state="readonly", font=("Microsoft YaHei", 15))),
    ]
    for i, (label, w) in enumerate(rows):
        tk.Label(form, text=label, bg=BG, fg=TEXT,
                 font=("Microsoft YaHei", 16)).grid(row=i, column=0, sticky="e", pady=6, padx=6)
        w.grid(row=i, column=1, sticky="w", pady=6)

    def _start():
        try:
            n = int(n_var.get())
        except Exception:
            n = 10
        top = win.master
        win.destroy()
        start_quiz(top, g_var.get(), s_var.get(), t_var.get().strip(), ty_var.get(), n)

    _btn(win, "▶ 开始答题", "#A8D8EA", "white", _start).pack(pady=18)
    tk.Label(win, text="提示: 未登录也可以答题, 登录后会自动记录成绩与错题",
             bg=BG, fg="#9B7ED8", font=("Microsoft YaHei", 13)).pack()


# ─────────────────────────────────────────────
# 答题窗口
# ─────────────────────────────────────────────
def start_quiz(master, grade: str, subject: str, topic: str, qtype: str, n: int):
    if call_deepseek is None or _build_questions_for_word is None:
        messagebox.showwarning("不可用", "AI 或题目解析模块未加载")
        return

    win = tk.Toplevel(master)
    win.title(f"📝 在线答题 — {grade}{subject}")
    win.configure(bg=BG)
    _center(win, 1000, 860)

    font_size = [17]  # 题目字号 (默认比正文大 3 号)

    header = tk.Frame(win, bg=BG); header.pack(fill=tk.X, padx=12, pady=(10, 2))
    title_lbl = tk.Label(header, text=f"📝 {grade} · {subject} · {topic or '本年级核心'} · 在线答题",
                         bg=BG, fg=PINK, font=("Microsoft YaHei", 18, "bold"))
    title_lbl.pack(side=tk.LEFT)

    # 字体调节
    ctrl = tk.Frame(header, bg=BG); ctrl.pack(side=tk.RIGHT)
    tk.Label(ctrl, text="🔤", bg=BG, font=("Microsoft YaHei", 15)).pack(side=tk.LEFT)
    size_lbl = tk.Label(ctrl, text=f"{font_size[0]}", bg=BG, fg="#8B6914",
                        font=("Microsoft YaHei", 15, "bold"), width=3)
    size_lbl.pack(side=tk.LEFT)

    def _apply(base):
        def _walk(w):
            for ch in w.winfo_children():
                d = getattr(ch, "_fdelta", None)
                if d is not None:
                    try:
                        ff = tkfont.Font(font=ch.cget("font"))
                        ch.configure(font=(ff.actual("family"), max(8, base + d), ff.actual("weight")))
                    except Exception:
                        pass
                _walk(ch)
        _walk(win)

    def _bump(delta):
        font_size[0] = max(10, min(34, font_size[0] + delta))
        size_lbl.config(text=str(font_size[0]))
        _apply(font_size[0])

    _btn(ctrl, "A-", "#FFFFFF", "#7F8C8D", lambda: _bump(-2), font=("Microsoft YaHei", 14, "bold"),
         padx=6, pady=0).pack(side=tk.LEFT, padx=2)
    _btn(ctrl, "A+", "#FFFFFF", "#7F8C8D", lambda: _bump(2), font=("Microsoft YaHei", 14, "bold"),
         padx=6, pady=0).pack(side=tk.LEFT)

    hint = tk.Label(win, text="选择题点选项, 填空题直接输入 → 做完点「完成并批改」",
                    bg=BG, fg="#7F8C8D", font=("Microsoft YaHei", 14))
    hint.pack()

    # 滚动区域
    body = tk.Frame(win, bg=BG); body.pack(fill=tk.BOTH, expand=True, padx=10)
    canvas = tk.Canvas(body, bg=WHITE, highlightthickness=0)
    vsb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
    holder = tk.Frame(canvas, bg=WHITE)
    holder.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=holder, anchor="nw", width=930)
    canvas.configure(yscrollcommand=vsb.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 60), "units"))
    win.bind("<Destroy>", lambda e: (canvas.unbind_all("<MouseWheel>")
                                     if str(e.widget) == str(win) else None))

    loading = tk.Label(holder, text="🤖 AI 正在出题, 请稍候...", bg=WHITE, fg=SKY,
                       font=("Microsoft YaHei", 18, "bold"))
    loading._fdelta = 0
    loading.pack(pady=40)

    summary = tk.Label(win, text="", bg=BG, fg=MINT, font=("Microsoft YaHei", 16, "bold"))
    summary._fdelta = 0
    summary.pack(pady=(4, 0))

    ai_box = tk.Text(win, height=8, wrap="word", bg=WHITE, fg=TEXT,
                     font=("Microsoft YaHei", font_size[0] - 2), relief="flat")
    ai_box._fdelta = -2

    btn_row = tk.Frame(win, bg=BG); btn_row.pack(fill=tk.X, pady=6)

    state = {"rows": [], "answered": False}

    def _render(questions):
        for w in holder.winfo_children():
            w.destroy()
        state["rows"] = []
        if not questions:
            tk.Label(holder, text="❌ 出题解析失败, 请重试 (可能 AI 返回格式异常)",
                     bg=WHITE, fg="#C62828", font=("Microsoft YaHei", 17, "bold")).pack(pady=30)
            return
        for i, q in enumerate(questions, 1):
            card = tk.Frame(holder, bg=WHITE); card.pack(fill=tk.X, padx=14, pady=7)
            ql = tk.Label(card, text=f"{i}. {q['question']}", bg=WHITE, fg=TEXT,
                          font=("Microsoft YaHei", font_size[0], "bold"),
                          wraplength=880, justify="left", anchor="w")
            ql._fdelta = 0
            ql.pack(anchor="w", fill=tk.X)
            var = tk.StringVar(value="")
            if q["options"]:
                for j, o in enumerate(q["options"]):
                    L = "ABCD"[j] if j < 4 else str(j + 1)
                    rb = tk.Radiobutton(card, text=f"{L}. {o}", value=L, variable=var,
                                        bg=WHITE, fg=TEXT, anchor="w", justify="left",
                                        wraplength=840, font=("Microsoft YaHei", font_size[0] - 2),
                                        activebackground=WHITE, selectcolor=WHITE)
                    rb._fdelta = -2
                    rb.pack(anchor="w", padx=(26, 0))
            else:
                en = tk.Entry(card, textvariable=var, width=40,
                              font=("Microsoft YaHei", font_size[0] - 2))
                en._fdelta = -2
                en.pack(anchor="w", padx=(26, 0), pady=3)
            fb = tk.Label(card, text="", bg=WHITE, fg=MINT,
                          font=("Microsoft YaHei", font_size[0] - 2, "bold"), justify="left")
            fb._fdelta = -2
            fb.pack(anchor="w", padx=(26, 0))
            state["rows"].append((q, var, fb))
        _apply(font_size[0])

    _res = {}

    def _worker():
        prompt = f"""请为 {grade} {subject} 出 {n} 道{qtype}题。知识点/主题: {topic or '该年级核心考点'}
难度匹配{grade}, 符合上海教材与考试风格。
题型要求: {_TYPE_DESC.get(qtype, '')}

输出格式 (严格遵守):
1. 第1题题干...
A. 选项1   B. 选项2   C. 选项3
2. 第2题题干...
A. ...   B. ...   C. ...

---
答案区
1. B — 一句话解析
2. 填入内容 — 一句话解析

⚠️ 硬性要求:
- 题目区绝对不能出现答案
- 每题必须带题号 "1." "2."
- 选择题选项用 "A." "B." "C." 标注
- 填空题用 ____ 表示空
- 答案区逐条给出 题号 + 答案 + 一句解析"""
        try:
            text = call_deepseek(
                system_prompt=f"你是上海资深{subject}老师, 出题精准, 答案准确, 格式严格。",
                user_prompt=prompt, temperature=0.6, max_tokens=2600)
        except Exception as e:
            text = f"ERROR:{e}"
        if not text or text.startswith("ERROR:"):
            _res["qs"] = []
            return
        if "---" in text:
            q_part, a_part = text.split("---", 1)
        else:
            q_part, a_part = text, ""
        _res["qs"] = _build_questions_for_word(q_part.strip(), a_part.strip())

    def _poll():
        if "qs" in _res:
            _render(_res["qs"])
        else:
            win.after(200, _poll)

    threading.Thread(target=_worker, daemon=True).start()
    win.after(200, _poll)

    def _submit():
        if state["answered"]:
            return
        correct, judged, wrong, wrong_rows = 0, 0, [], []
        for i, (q, var, fb) in enumerate(state["rows"], 1):
            stu = (var.get() or "").strip()
            ans = q.get("answer") or ""
            if not ans:
                fb.config(text="（该题未取到标准答案, 未判分）", fg="#9E9E9E")
                continue
            if q["options"]:
                L, txt = _resolve_choice_answer(ans, q["options"])
                if not L:
                    fb.config(text=f"（答案「{ans}」无法对应选项, 未判分）", fg="#9E9E9E")
                    continue
                ok = (stu[:1].upper() == L)
                show = f"{L}. {txt}"
            else:
                ok = _norm_text(stu) == _norm_text(ans)
                show = re.split(r"[—–]", ans)[0].strip() or ans
            judged += 1
            if ok:
                correct += 1
                fb.config(text="✅ 正确", fg=MINT)
            else:
                fb.config(text=f"❌ 正确答案: {show}", fg="#C62828")
                wrong.append(f"{i}. 题目: {q['question']} | 孩子答: {stu or '(未作答)'} | 正确答案: {ans}")
                wrong_rows.append((f"{i}. {q['question']}", stu or "(未作答)", show))
        state["answered"] = True
        rate = int(correct * 100 / max(judged, 1))
        score = correct * 5
        star = "⭐⭐⭐" if rate >= 80 else "⭐⭐" if rate >= 60 else "⭐"
        summary.config(text=f"得分 {score}/{judged * 5} · 答对 {correct}/{judged} · 正确率 {rate}% · {star}",
                       fg=MINT if rate >= 60 else "#C62828")
        try:
            if _acct:
                _acct.record_quiz(subject, judged, correct, wrong_rows)
        except Exception:
            pass
        submit_btn.config(state="disabled", text="✅ 已完成批改")
        if wrong:
            ai_btn.config(state="normal")
            state["wrong"] = wrong

    def _ai_analyze():
        wrong = state.get("wrong") or []
        if not wrong or call_deepseek is None:
            return
        ai_box.pack(fill=tk.X, padx=14, pady=(0, 4))
        ai_box.delete("1.0", "end")
        ai_box.insert("1.0", "🤖 AI 正在分析错题...")
        ai_btn.config(state="disabled", text="分析中...")
        grade_hint = grade or "本年级"
        _ares = {}

        def _do():
            try:
                _ares["txt"] = call_deepseek(
                    system_prompt=f"你是上海资深{subject}老师, 擅长根据错题分析薄弱点并给出提升建议。",
                    user_prompt=f"""学生年级: {grade_hint}  学科: {subject}  知识点: {topic or '本年级核心'}

错题:
{chr(10).join(wrong)}

请输出:
1. ❌ 逐题错因 (概念不清 / 粗心 / 方法不当 / 词汇不熟)
2. 🎯 薄弱知识点 (按严重程度排序)
3. 📌 正确思路要点
4. ✍️ 3 条针对性练习建议""",
                    temperature=0.4, max_tokens=1500)
            except Exception as e:
                _ares["txt"] = f"❌ AI 分析失败: {e}"

        def _apoll():
            if "txt" in _ares:
                ai_box.delete("1.0", "end")
                ai_box.insert("1.0", _ares["txt"] or "❌ AI 分析失败")
                ai_btn.config(state="normal", text="🤖 AI 错题分析")
            else:
                win.after(200, _apoll)

        threading.Thread(target=_do, daemon=True).start()
        win.after(200, _apoll)

    submit_btn = _btn(btn_row, "✅ 完成并批改", "#C8F0DB", MINT, _submit,
                      font=("Microsoft YaHei", 17, "bold"), padx=16, pady=5)
    submit_btn.pack(side=tk.LEFT, padx=14)
    ai_btn = _btn(btn_row, "🤖 AI 错题分析", "#E0D4F5", "#9B7ED8", _ai_analyze,
                  font=("Microsoft YaHei", 17, "bold"), padx=16, pady=5)
    ai_btn.config(state="disabled")
    ai_btn.pack(side=tk.LEFT)
    _btn(btn_row, "关闭", WHITE, "#7F8C8D", win.destroy,
         font=("Microsoft YaHei", 16)).pack(side=tk.RIGHT, padx=16)
