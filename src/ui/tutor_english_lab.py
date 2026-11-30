# -*- coding: utf-8 -*-
"""🔤 英语实验室 — 单词 / 语法 / 词汇 / AI 讲解 / 出题
独立模块, 供 tutor_helper.py 引入

注意: 本模块对 tutor_helper 的所有引用 (PALETTE, call_deepseek, ENGLISH_KNOWLEDGE)
都通过 _get_tutor_helpers() 延迟获取, 避免循环依赖
"""
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import subprocess
import random
import json
import os
import re
import threading
from datetime import datetime


def _get_tutor_helpers():
    """延迟从 tutor_helper 获取依赖 — 避免循环导入"""
    from ui.tutor_helper import PALETTE, _reg_font, call_deepseek, HAS_AI, ENGLISH_KNOWLEDGE
    return PALETTE, _reg_font, call_deepseek, HAS_AI, ENGLISH_KNOWLEDGE


# 模块级代理变量 (首次使用时延迟初始化)
_PALETTE = None
_REG_FONT = None
_CALL_DEEPSEEK = None
_HAS_AI = None
_ENGLISH_KNOWLEDGE = None


def _ensure_helpers():
    global _PALETTE, _REG_FONT, _CALL_DEEPSEEK, _HAS_AI, _ENGLISH_KNOWLEDGE
    if _PALETTE is None:
        _PALETTE, _REG_FONT, _CALL_DEEPSEEK, _HAS_AI, _ENGLISH_KNOWLEDGE = _get_tutor_helpers()


# 便捷代理: 后续代码直接用 PALETTE / _reg_font / HAS_AI / call_deepseek / ENGLISH_KNOWLEDGE
# 通过 __getattr__ 风格的代理对象
class _Proxy:
    def __init__(self, name):
        self._name = name
    def __call__(self, *a, **kw):
        _ensure_helpers()
        v = globals()[f"_{self._name}"]
        return v(*a, **kw)
    def __getitem__(self, k):
        _ensure_helpers()
        v = globals()[f"_{self._name}"]
        return v[k]
    def __eq__(self, other):
        _ensure_helpers()
        return globals()[f"_{self._name}"] == other
    def __ne__(self, other):
        return not self.__eq__(other)
    def __bool__(self):
        _ensure_helpers()
        return bool(globals()[f"_{self._name}"])

# 暴露代理对象, 让原有代码几乎不变
PALETTE = _Proxy("PALETTE")
_reg_font = _Proxy("REG_FONT")
call_deepseek = _Proxy("CALL_DEEPSEEK")
HAS_AI = _Proxy("HAS_AI")


# ─────────────────────────────────────────────
# 🔊 macOS 原生 TTS 朗读 (say 命令)
# ─────────────────────────────────────────────
def speak(text, voice="Daniel", rate=200):
    """异步朗读, 不阻塞 UI"""
    if not text or not text.strip():
        return
    def _do():
        try:
            subprocess.run(
                ["say", "-v", voice, "-r", str(rate), text.strip()],
                timeout=8,
                capture_output=True,
            )
        except Exception:
            pass
    threading.Thread(target=_do, daemon=True).start()


# ─────────────────────────────────────────────
# 📚 小学英语核心词库 (3-6年级 · 牛津上海版)
# 格式: { grade: { theme: [ {word, ipa, cn, example} ] } }
# ─────────────────────────────────────────────
_GRADE_BANK = {
    "三年级": {
        "🎒 文具": [
            {"word": "pen", "ipa": "/pen/", "cn": "钢笔", "example": "This is my pen."},
            {"word": "pencil", "ipa": "/ˈpensl/", "cn": "铅笔", "example": "I have a new pencil."},
            {"word": "ruler", "ipa": "/ˈruːlə(r)/", "cn": "尺子", "example": "Use your ruler to draw lines."},
            {"word": "eraser", "ipa": "/ɪˈreɪzə(r)/", "cn": "橡皮", "example": "Can I borrow your eraser?"},
            {"word": "bag", "ipa": "/bæɡ/", "cn": "书包", "example": "My bag is red."},
            {"word": "pencil-case", "ipa": "/ˈpensl keɪs/", "cn": "文具盒", "example": "Put your pencils in the pencil-case."},
            {"word": "book", "ipa": "/bʊk/", "cn": "书", "example": "I'm reading a book."},
            {"word": "pencil sharpener", "ipa": "/ˈʃɑːpnə(r)/", "cn": "卷笔刀", "example": "My pencil is blunt, I need a sharpener."},
        ],
        "🏠 家庭": [
            {"word": "father / dad", "ipa": "/ˈfɑːðə(r)/", "cn": "爸爸", "example": "My father is a doctor."},
            {"word": "mother / mum", "ipa": "/ˈmʌðə(r)/", "cn": "妈妈", "example": "My mother likes cooking."},
            {"word": "brother", "ipa": "/ˈbrʌðə(r)/", "cn": "兄弟", "example": "I have a little brother."},
            {"word": "sister", "ipa": "/ˈsɪstə(r)/", "cn": "姐妹", "example": "My sister is five years old."},
            {"word": "grandpa", "ipa": "/ˈɡrænpɑː/", "cn": "爷爷/外公", "example": "Grandpa tells me stories."},
            {"word": "grandma", "ipa": "/ˈɡrænmɑː/", "cn": "奶奶/外婆", "example": "Grandma makes delicious cakes."},
        ],
        "🐾 动物": [
            {"word": "cat", "ipa": "/kæt/", "cn": "猫", "example": "The cat is sleeping on the sofa."},
            {"word": "dog", "ipa": "/dɒɡ/", "cn": "狗", "example": "My dog can run fast."},
            {"word": "panda", "ipa": "/ˈpændə/", "cn": "熊猫", "example": "Pandas live in China."},
            {"word": "elephant", "ipa": "/ˈelɪfənt/", "cn": "大象", "example": "Elephants have long noses."},
            {"word": "monkey", "ipa": "/ˈmʌŋki/", "cn": "猴子", "example": "Monkeys like bananas."},
            {"word": "rabbit", "ipa": "/ˈræbɪt/", "cn": "兔子", "example": "The rabbit has long ears."},
        ],
        "🍎 食物": [
            {"word": "apple", "ipa": "/ˈæpl/", "cn": "苹果", "example": "An apple a day keeps the doctor away."},
            {"word": "banana", "ipa": "/bəˈnɑːnə/", "cn": "香蕉", "example": "Monkeys love bananas."},
            {"word": "milk", "ipa": "/mɪlk/", "cn": "牛奶", "example": "I drink milk every morning."},
            {"word": "bread", "ipa": "/bred/", "cn": "面包", "example": "I have bread for breakfast."},
            {"word": "water", "ipa": "/ˈwɔːtə(r)/", "cn": "水", "example": "Drink more water!"},
            {"word": "rice", "ipa": "/raɪs/", "cn": "米饭", "example": "We eat rice every day."},
        ],
        "🎨 颜色": [
            {"word": "red", "ipa": "/red/", "cn": "红色", "example": "I like the red dress."},
            {"word": "blue", "ipa": "/bluː/", "cn": "蓝色", "example": "The sky is blue."},
            {"word": "green", "ipa": "/ɡriːn/", "cn": "绿色", "example": "Grass is green in spring."},
            {"word": "yellow", "ipa": "/ˈjeləʊ/", "cn": "黄色", "example": "Bananas are yellow."},
            {"word": "black", "ipa": "/blæk/", "cn": "黑色", "example": "My hair is black."},
            {"word": "white", "ipa": "/waɪt/", "cn": "白色", "example": "Snow is white."},
            {"word": "pink", "ipa": "/pɪŋk/", "cn": "粉色", "example": "Pink is my favorite color."},
            {"word": "purple", "ipa": "/ˈpɜːpl/", "cn": "紫色", "example": "Grape juice is purple."},
        ],
        "🔢 数字 (1-20)": [
            {"word": "one", "ipa": "/wʌn/", "cn": "一", "example": "I have one pen."},
            {"word": "two", "ipa": "/tuː/", "cn": "二", "example": "There are two apples."},
            {"word": "three", "ipa": "/θriː/", "cn": "三", "example": "Three little pigs."},
            {"word": "four", "ipa": "/fɔː(r)/", "cn": "四", "example": "Four seasons in a year."},
            {"word": "five", "ipa": "/faɪv/", "cn": "五", "example": "Five fingers on a hand."},
            {"word": "ten", "ipa": "/ten/", "cn": "十", "example": "Ten little fingers."},
            {"word": "twenty", "ipa": "/ˈtwenti/", "cn": "二十", "example": "I'm twenty years old."},
        ],
    },
    "四年级": {
        "🏠 房间与家具": [
            {"word": "bedroom", "ipa": "/ˈbedruːm/", "cn": "卧室", "example": "My bedroom is small but clean."},
            {"word": "kitchen", "ipa": "/ˈkɪtʃɪn/", "cn": "厨房", "example": "Mum is cooking in the kitchen."},
            {"word": "bathroom", "ipa": "/ˈbɑːθruːm/", "cn": "浴室", "example": "Wash your hands in the bathroom."},
            {"word": "living room", "ipa": "/ˈlɪvɪŋ ruːm/", "cn": "客厅", "example": "We watch TV in the living room."},
            {"word": "sofa", "ipa": "/ˈsəʊfə/", "cn": "沙发", "example": "Dad is sleeping on the sofa."},
            {"word": "fridge", "ipa": "/frɪdʒ/", "cn": "冰箱", "example": "Put the milk in the fridge."},
            {"word": "lamp", "ipa": "/læmp/", "cn": "台灯", "example": "Turn on the lamp, it's dark."},
        ],
        "🏃 运动与爱好": [
            {"word": "swim", "ipa": "/swɪm/", "cn": "游泳", "example": "I can swim very well."},
            {"word": "run", "ipa": "/rʌn/", "cn": "跑", "example": "I run every morning."},
            {"word": "play football", "ipa": "/ˈfʊtbɔːl/", "cn": "踢足球", "example": "Let's play football after school."},
            {"word": "play basketball", "ipa": "/ˈbɑːskɪtbɔːl/", "cn": "打篮球", "example": "He plays basketball very well."},
            {"word": "skip rope", "ipa": "/skɪp rəʊp/", "cn": "跳绳", "example": "I skip rope every day."},
            {"word": "hobby", "ipa": "/ˈhɒbi/", "cn": "爱好", "example": "My hobby is reading books."},
            {"word": "collect stamps", "ipa": "/kəˈlekt stæmps/", "cn": "集邮", "example": "My grandpa likes collecting stamps."},
        ],
        "🕐 时间与日常": [
            {"word": "Monday", "ipa": "/ˈmʌndeɪ/", "cn": "星期一", "example": "I go to school on Monday."},
            {"word": "get up", "ipa": "/ɡet ʌp/", "cn": "起床", "example": "I get up at 7:00."},
            {"word": "go to bed", "ipa": "/ɡəʊ tuː bed/", "cn": "上床睡觉", "example": "I go to bed at 9:30."},
            {"word": "have breakfast", "ipa": "/hæv ˈbrekfəst/", "cn": "吃早餐", "example": "We have breakfast at home."},
            {"word": "have lunch", "ipa": "/hæv lʌntʃ/", "cn": "吃午餐", "example": "I have lunch at school."},
        ],
        "🚗 交通": [
            {"word": "bus", "ipa": "/bʌs/", "cn": "公共汽车", "example": "I go to school by bus."},
            {"word": "car", "ipa": "/kɑː(r)/", "cn": "汽车", "example": "Dad's car is black."},
            {"word": "bike", "ipa": "/baɪk/", "cn": "自行车", "example": "I can ride a bike."},
            {"word": "train", "ipa": "/treɪn/", "cn": "火车", "example": "We will go to Beijing by train."},
            {"word": "plane", "ipa": "/pleɪn/", "cn": "飞机", "example": "The plane flies very high."},
            {"word": "subway", "ipa": "/ˈsʌbweɪ/", "cn": "地铁", "example": "Take the subway to Pudong."},
        ],
        "🌍 方位介词": [
            {"word": "in", "ipa": "/ɪn/", "cn": "在...里面", "example": "The book is in the bag."},
            {"word": "on", "ipa": "/ɒn/", "cn": "在...上面", "example": "The pen is on the desk."},
            {"word": "under", "ipa": "/ˈʌndə(r)/", "cn": "在...下面", "example": "The cat is under the chair."},
            {"word": "beside", "ipa": "/bɪˈsaɪd/", "cn": "在...旁边", "example": "Tom sits beside me."},
            {"word": "between", "ipa": "/bɪˈtwiːn/", "cn": "在...之间", "example": "Shanghai is between two rivers."},
            {"word": "behind", "ipa": "/bɪˈhaɪnd/", "cn": "在...后面", "example": "The teacher is behind me."},
        ],
    },
    "五年级": {
        "👔 服装": [
            {"word": "shirt", "ipa": "/ʃɜːt/", "cn": "衬衫", "example": "He wears a white shirt."},
            {"word": "T-shirt", "ipa": "/ˈtiː ʃɜːt/", "cn": "T恤", "example": "I like this red T-shirt."},
            {"word": "coat", "ipa": "/kəʊt/", "cn": "外套", "example": "Put on your coat, it's cold."},
            {"word": "jacket", "ipa": "/ˈdʒækɪt/", "cn": "夹克", "example": "My jacket is blue."},
            {"word": "dress", "ipa": "/dres/", "cn": "连衣裙", "example": "She wears a pink dress."},
            {"word": "jeans", "ipa": "/dʒiːnz/", "cn": "牛仔裤", "example": "I have two pairs of jeans."},
            {"word": "shoes", "ipa": "/ʃuːz/", "cn": "鞋子", "example": "These shoes are new."},
        ],
        "🎂 食物拓展": [
            {"word": "hamburger", "ipa": "/ˈhæmbɜːɡə(r)/", "cn": "汉堡包", "example": "I like hamburgers."},
            {"word": "sandwich", "ipa": "/ˈsænwɪtʃ/", "cn": "三明治", "example": "I had a sandwich for lunch."},
            {"word": "pizza", "ipa": "/ˈpiːtsə/", "cn": "披萨", "example": "Let's order a pizza."},
            {"word": "dumplings", "ipa": "/ˈdʌmplɪŋz/", "cn": "饺子", "example": "We eat dumplings at New Year."},
            {"word": "ice cream", "ipa": "/aɪs kriːm/", "cn": "冰淇淋", "example": "Ice cream is my favorite."},
            {"word": "chocolate", "ipa": "/ˈtʃɒklət/", "cn": "巧克力", "example": "Don't eat too much chocolate."},
        ],
        "🦸 职业": [
            {"word": "doctor", "ipa": "/ˈdɒktə(r)/", "cn": "医生", "example": "My father is a doctor."},
            {"word": "nurse", "ipa": "/nɜːs/", "cn": "护士", "example": "The nurse is very kind."},
            {"word": "teacher", "ipa": "/ˈtiːtʃə(r)/", "cn": "老师", "example": "My teacher is Mr. Li."},
            {"word": "driver", "ipa": "/ˈdraɪvə(r)/", "cn": "司机", "example": "The bus driver is friendly."},
            {"word": "farmer", "ipa": "/ˈfɑːmə(r)/", "cn": "农民", "example": "Farmers work hard every day."},
            {"word": "policeman", "ipa": "/pəˈliːsmən/", "cn": "警察", "example": "Policemen help people."},
            {"word": "pilot", "ipa": "/ˈpaɪlət/", "cn": "飞行员", "example": "I want to be a pilot."},
        ],
        "🌤️ 天气": [
            {"word": "sunny", "ipa": "/ˈsʌni/", "cn": "晴朗的", "example": "It's a sunny day today."},
            {"word": "rainy", "ipa": "/ˈreɪni/", "cn": "下雨的", "example": "Take your umbrella, it's rainy."},
            {"word": "cloudy", "ipa": "/ˈklaʊdi/", "cn": "多云的", "example": "The sky is cloudy."},
            {"word": "windy", "ipa": "/ˈwɪndi/", "cn": "有风的", "example": "It's very windy outside."},
            {"word": "snowy", "ipa": "/ˈsnəʊi/", "cn": "下雪的", "example": "Winter is snowy in the north."},
            {"word": "weather report", "ipa": "/ˈweðə(r) rɪˈpɔːt/", "cn": "天气预报", "example": "Watch the weather report."},
        ],
        "🚑 健康": [
            {"word": "ill / sick", "ipa": "/ɪl/", "cn": "生病的", "example": "I'm ill today, I can't go to school."},
            {"word": "fever", "ipa": "/ˈfiːvə(r)/", "cn": "发烧", "example": "I have a fever."},
            {"word": "cough", "ipa": "/kɒf/", "cn": "咳嗽", "example": "I have a bad cough."},
            {"word": "headache", "ipa": "/ˈhedeɪk/", "cn": "头痛", "example": "I have a headache."},
            {"word": "hospital", "ipa": "/ˈhɒspɪtl/", "cn": "医院", "example": "Let's go to the hospital."},
            {"word": "medicine", "ipa": "/ˈmedsn/", "cn": "药", "example": "Take some medicine and rest."},
        ],
    },
}

# ─────────────────────────────────────────────
# 按学期(上/下)重组词库: 与上海牛津教材学期进度大致对应
# ─────────────────────────────────────────────
_SEMESTER_THEMES = {
    "三年级上": ["🎒 文具", "🏠 家庭", "🎨 颜色", "🔢 数字 (1-20)"],
    "三年级下": ["🐾 动物", "🍎 食物"],
    "四年级上": ["🏠 房间与家具", "🕐 时间与日常", "🌍 方位介词"],
    "四年级下": ["🏃 运动与爱好", "🚗 交通"],
    "五年级上": ["👔 服装", "🦸 职业", "🌤️ 天气"],
    "五年级下": ["🎂 食物拓展", "🚑 健康"],
}

WORD_BANK = {
    _sem: {_t: _GRADE_BANK[_sem[:-1]][_t]
           for _t in _themes if _t in _GRADE_BANK.get(_sem[:-1], {})}
    for _sem, _themes in _SEMESTER_THEMES.items()
}

# ─────────────────────────────────────────────
# 📐 小学核心语法点 (结构化 · 含例子)
# ─────────────────────────────────────────────
GRAMMAR_BANK = [
    {
        "id": "g_present_simple",
        "grade": "四年级",
        "title": "一般现在时",
        "emoji": "⏰",
        "rule": "主语 + 动词原形 / 动词-s(es)",
        "when": "表示经常发生的动作、习惯、爱好或客观真理",
        "signal": "every day, usually, always, often, sometimes, never",
        "examples": [
            "I go to school every day. (主语 I → 动词原形)",
            "She goes to school every day. (主语 She 三单 → 动词+es)",
            "Tom likes playing football. (Tom 三单 → like→likes)",
            "The sun rises in the east. (客观真理永远用一般现在时)",
        ],
        "tips": [
            "🔑 三单规则: 一般+s / s/x/ch/sh/o结尾+es / 辅音+y→ies / have→has / go→goes",
            "🔑 否定句: don't/doesn't + 动词原形 (不管原动词是啥!)",
            "🔑 疑问句: Do/Does + 主语 + 动词原形?",
            "⚠️ 错误高频: He like apples → ❌ 应该是 likes",
        ],
    },
    {
        "id": "g_there_be",
        "grade": "四年级",
        "title": "There be 句型",
        "emoji": "🏠",
        "rule": "There is + 单数/不可数 / There are + 复数 + 地点",
        "when": "表示某地有某物 (存在)",
        "signal": "表示某地存在，翻译为 '有'",
        "examples": [
            "There is a book on the desk. (单数 → is)",
            "There are two books on the desk. (复数 → are)",
            "There is some milk in the glass. (不可数 milk → is)",
            "There is a pen and two books. (就近原则! a pen 最近 → is)",
        ],
        "tips": [
            "🔑 就近原则: 看 be 动词后面第一个名词!",
            "🔑 There be ≠ have! 不能说 There have... ❌",
            "🔑 否定: There isn't / There aren't",
            "🔑 疑问: Is there...? / Are there...?",
            "⚠️ 易错: There have a pen → ❌ 用 There is",
        ],
    },
    {
        "id": "g_present_continuous",
        "grade": "五年级",
        "title": "现在进行时",
        "emoji": "🔄",
        "rule": "am/is/are + 动词-ing",
        "when": "表示此刻正在做的事情",
        "signal": "Look!, Listen!, Now, at the moment",
        "examples": [
            "I am reading a book now. (我正在读书)",
            "Look! The children are playing football. (看!孩子们在踢足球)",
            "She is dancing at the moment. (她正在跳舞)",
            "Listen! Someone is knocking at the door. (听!有人在敲门)",
        ],
        "tips": [
            "🔑 ing 变化规则: 一般+ing / e结尾去e+ing / 重读闭音节双写+ing",
            "🔑 不能和一般现在时混淆! 一个是 '正在做' 一个是 '经常做'",
            "⚠️ 错误: I am run → ❌ 应该是 I am running (run 要双写)",
            "⚠️ 错误: He play football now → ❌ 应该是 He is playing",
        ],
    },
    {
        "id": "g_past_simple",
        "grade": "五年级",
        "title": "一般过去时",
        "emoji": "📅",
        "rule": "主语 + 动词过去式",
        "when": "表示过去某个时间发生的动作",
        "signal": "yesterday, last week, last month, last year, ago, in 2023",
        "examples": [
            "I went to Shanghai yesterday. (昨天去了上海)",
            "He played football last Sunday. (上个周日踢了足球)",
            "We visited the museum three days ago. (三天前参观了博物馆)",
            "She didn't go to school because she was ill. (没上学因为生病了)",
        ],
        "tips": [
            "🔑 规则动词: +ed (walked / played)",
            "🔑 不规则动词必背! go→went, do→did, have→had, eat→ate, see→saw",
            "🔑 否定: didn't + 动词原形 (不管过去式是啥!)",
            "🔑 疑问: Did + 主语 + 动词原形?",
            "⚠️ 最常见错误: He go to park yesterday → ❌ went",
        ],
    },
    {
        "id": "g_future",
        "grade": "五年级",
        "title": "一般将来时",
        "emoji": "🚀",
        "rule": "will + 动词原形 / be going to + 动词原形",
        "when": "表示将要发生的动作或打算",
        "signal": "tomorrow, next week, next month, soon",
        "examples": [
            "I will visit my grandma tomorrow. (明天要去看奶奶)",
            "She is going to learn English. (打算学英语)",
            "We will have a sports meeting next Friday. (下周五开运动会)",
            "What are you going to do this weekend? (这周末打算做什么?)",
        ],
        "tips": [
            "🔑 will 表 '将要' (比较随意) / be going to 表 '打算好' (有计划)",
            "🔑 两种写法都可以! 小学阶段基本互换",
            "⚠️ 错误: I will goes → ❌ will 后面永远加原形",
        ],
    },
    {
        "id": "g_can",
        "grade": "四年级",
        "title": "情态动词 can",
        "emoji": "💪",
        "rule": "主语 + can + 动词原形",
        "when": "表示能力、许可或可能性",
        "signal": "翻译为 '能/会/可以'",
        "examples": [
            "I can swim. (我会游泳 — 能力)",
            "Can you help me? (能帮我吗? — 请求许可)",
            "You can go home now. (你现在可以回家了 — 许可)",
            "He can't ride a bike yet. (他还不会骑自行车 — 否定)",
        ],
        "tips": [
            "🔑 can 后面永远加动词原形! 不管主语是啥",
            "🔑 否定: can't (cannot)",
            "🔑 疑问: Can + 主语 + 动词原形?",
            "⚠️ 错误率最高! She can dancing → ❌ dance",
        ],
    },
    {
        "id": "g_correct_comparative",
        "grade": "五年级",
        "title": "形容词比较级 & 最高级",
        "emoji": "📊",
        "rule": "比较级:  adj+er / more+adj  /  最高级:  adj+est / most+adj",
        "when": "比较两者用比较级，三者及以上用最高级",
        "signal": "than (比) / of all (在...中)",
        "examples": [
            "Tom is taller than Jack. (汤姆比杰克高 — 比较级)",
            "This book is more interesting than that one. (这本书更有趣)",
            "Shanghai is the biggest city in China. (上海是中国最大的 — 最高级)",
            "He is the best student in our class. (他是我们班最好的学生)",
        ],
        "tips": [
            "🔑 单音节/短形容词: +er/est (taller / tallest)",
            "🔑 多音节/长形容词: more/most (more beautiful / most beautiful)",
            "🔑 不规则必背: good→better→best, bad→worse→worst, far→farther→farthest",
            "⚠️ 错误: more taller → ❌ 双重比较! 要么 taller 要么 more tall",
            "⚠️ 最高级前面永远加 the: the best, the tallest",
        ],
    },
    {
        "id": "g_articles",
        "grade": "三年级",
        "title": "冠词 a / an / the",
        "emoji": "🔖",
        "rule": "a/an (不定) 表 '一个' / the (定) 表 '特指'",
        "when": "第一次提到用 a/an，再次提到用 the",
        "signal": "a 接辅音音素开头 / an 接元音音素开头",
        "examples": [
            "I have a pen. The pen is red. (第一次 a, 第二次 the)",
            "It is an apple. (元音 /æ/ 开头 → an)",
            "He is an honest man. (h 不发音 → /ɒ/ 元音 → an)",
            "She is a useful book. (u 发 /juː/ 辅音 → a!)",
            "Play football / play the piano. (球类不加 the! 乐器加 the)",
        ],
        "tips": [
            "🔑 关键! 看发音不是看字母!",
            "🔑 a / an 的选择: 看开头的音素是元音还是辅音",
            "🔑 play + 球类运动 → 不加 the; play + 乐器 → 加 the",
            "⚠️ 错误: a apple → ❌ an apple",
            "⚠️ 错误: play the football → ❌ play football",
        ],
    },
    {
        "id": "g_prep_time",
        "grade": "四年级",
        "title": "时间介词 in / on / at",
        "emoji": "⏱️",
        "rule": "时间点用 at / 日期星期用 on / 年月季节用 in",
        "when": "表示时间",
        "signal": "",
        "examples": [
            "at 8:00 / at noon / at night (时间点 → at)",
            "on Monday / on June 1st / on Children's Day (日期/星期 → on)",
            "in 2024 / in May / in summer / in the morning (年/月/季节/早中晚 → in)",
            "in three days (三天后 → in + 时间段)",
        ],
        "tips": [
            "🔑 口诀: 点用 at, 日用 on, 年月季节早中晚用 in",
            "🔑 at the weekend (英式) / on the weekend (美式) 都可以",
            "🔑 this week / last month / next year 前面不加介词!",
            "⚠️ 错误: at Monday → ❌ on Monday",
            "⚠️ 错误: on the morning → ❌ in the morning (固定搭配)",
        ],
    },
    {
        "id": "g_quantifiers",
        "grade": "四年级",
        "title": "How many / How much",
        "emoji": "🔢",
        "rule": "How many + 可数名词复数 / How much + 不可数名词",
        "when": "问数量",
        "signal": "",
        "examples": [
            "How many apples do you have? (apples 可数复数 → many)",
            "How much water do you drink every day? (water 不可数 → much)",
            "How many students are there in your class? (students 可数)",
            "How much money do you have? (money 不可数)",
        ],
        "tips": [
            "🔑 判断可数不可数! 可数能数出个数，不可数不行",
            "🔑 不可数名词: water, milk, bread, rice, money, time, homework",
            "🔑 many/much 主要用于疑问句和否定句，肯定句用 a lot of/lots of",
            "⚠️ 错误: How many water → ❌ How much water",
        ],
    },
    {
        "id": "g_adj_adv",
        "grade": "五年级",
        "title": "形容词 vs 副词",
        "emoji": "📝",
        "rule": "形容词修饰名词 / 副词修饰动词、形容词、其他副词",
        "when": "描述或修饰",
        "signal": "副词通常以 -ly 结尾",
        "examples": [
            "He is a careful boy. (careful 形容词 → 修饰 boy 名词)",
            "He does his homework carefully. (carefully 副词 → 修饰 does 动词)",
            "She runs very fast. (fast 是副词! 没有 fastly!)",
            "This is a very interesting book. (very 副词 → 修饰 interesting 形容词)",
        ],
        "tips": [
            "🔑 形容词 + ly = 副词 (careful → carefully, quick → quickly)",
            "🔑 有些词既是形容词也是副词: fast, hard, early, late",
            "⚠️ 高频错误: He runs fastly → ❌ fast 没有副词形式!",
            "⚠️ 判断方法: 这个词修饰谁? 名词→形容词 / 动词→副词",
        ],
    },
]


# ═══════════════════════════════════════════════
# 🧩 模块 1: 📖 单词词库 Tab
# ═══════════════════════════════════════════════
def build_word_tab(parent):
    """构建单词词库子 Tab"""
    outer = tk.Frame(parent, bg=PALETTE["bg"]); outer.pack(fill=tk.BOTH, expand=True)

    # 顶部: 年级选择 + 搜索
    top_bar = tk.Frame(outer, bg=PALETTE["bg"]); top_bar.pack(fill=tk.X, padx=12, pady=8)
    tk.Label(top_bar, text="📖 年级:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    grade_var = tk.StringVar(value="三年级上")
    grade_cb = ttk.Combobox(top_bar, textvariable=grade_var,
                            values=list(WORD_BANK.keys()), width=10, state="readonly")
    grade_cb.pack(side=tk.LEFT, padx=6)

    tk.Label(top_bar, text="  🔍 搜索:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    search_var = tk.StringVar()
    search_entry = tk.Entry(top_bar, textvariable=search_var, width=16,
                            font=PALETTE["body_font"], relief="flat", bg=PALETTE["white"])
    search_entry.pack(side=tk.LEFT, padx=6)

    # 左右分栏
    main_pane = tk.PanedWindow(outer, orient=tk.HORIZONTAL, sashwidth=6, bg=PALETTE["bg"])
    main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    # 左: 主题列表
    left = tk.Frame(main_pane, bg=PALETTE["bg"], width=180)
    main_pane.add(left, minsize=140)
    tk.Label(left, text="📚 主题", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(pady=6)
    theme_listbox = tk.Listbox(left, font=PALETTE["body_font"], selectmode=tk.SINGLE,
                               bg=PALETTE["white"], relief="flat", highlightthickness=0,
                               activestyle="none", exportselection=False)
    theme_listbox.pack(fill=tk.BOTH, expand=True, padx=4, pady=2)

    # 右: 单词卡片区
    right = tk.Frame(main_pane, bg=PALETTE["bg"])
    main_pane.add(right, minsize=400)

    card_canvas = tk.Canvas(right, bg=PALETTE["bg"], highlightthickness=0)
    card_scroll = ttk.Scrollbar(right, orient="vertical", command=card_canvas.yview)
    card_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    card_scroll.pack(side=tk.RIGHT, fill=tk.Y)
    card_canvas.configure(yscrollcommand=card_scroll.set)
    card_inner = tk.Frame(card_canvas, bg=PALETTE["bg"])
    card_canvas.create_window((0, 0), window=card_inner, anchor="nw")

    def _on_configure(e):
        card_canvas.configure(scrollregion=card_canvas.bbox("all"))
    card_inner.bind("<Configure>", _on_configure)

    def _rebuild_cards(grade, theme_filter=None, keyword=None):
        for w in card_inner.winfo_children():
            w.destroy()
        words = []
        for theme, wlist in WORD_BANK.get(grade, {}).items():
            if theme_filter and theme != theme_filter:
                continue
            for w in wlist:
                if keyword:
                    kw = keyword.lower()
                    if kw not in w["word"].lower() and kw not in w["cn"]:
                        continue
                words.append((theme, w))

        if not words:
            tk.Label(card_inner, text="😔 没有找到匹配的单词",
                     bg=PALETTE["bg"], fg=PALETTE["text_light"],
                     font=PALETTE["body_font"]).pack(pady=40)
            return

        tk.Label(card_inner, text=f"✅ 找到 {len(words)} 个单词 (点击 🔊 朗读)",
                 bg=PALETTE["bg"], fg=PALETTE["mint_dark"],
                 font=PALETTE["small_font"]).pack(anchor="w", pady=(0, 6))

        # 按主题分组
        cur_theme = None
        row_frame = None
        for theme, w in words:
            if theme != cur_theme:
                cur_theme = theme
                tk.Label(card_inner, text=theme, bg=PALETTE["bg"],
                         font=PALETTE["body_bold"], fg=PALETTE["sky_dark"]).pack(anchor="w", pady=(10, 4))
                row_frame = tk.Frame(card_inner, bg=PALETTE["bg"]); row_frame.pack(fill=tk.X)

            # 单词卡片
            card = tk.Frame(row_frame, bg=PALETTE["white"], relief="flat", bd=1,
                            highlightbackground=PALETTE["sky"], highlightthickness=1)
            card.pack(side=tk.LEFT, padx=4, pady=4, ipadx=8, ipady=6)

            tk.Label(card, text=w["word"], bg=PALETTE["white"],
                     font=("Microsoft YaHei", 14, "bold"), fg=PALETTE["sky_dark"]).pack()
            tk.Label(card, text=w["ipa"], bg=PALETTE["white"],
                     font=("Arial", 10), fg=PALETTE["text_light"]).pack()
            tk.Label(card, text=w["cn"], bg=PALETTE["white"],
                     font=("Microsoft YaHei", 11), fg=PALETTE["text"]).pack()

            def _speak_word(word=w["word"]):
                speak(word, voice="Daniel")

            tk.Button(card, text="🔊 朗读", command=_speak_word,
                      font=("Microsoft YaHei", 9), bg=PALETTE["sky"], fg="white",
                      relief="flat", cursor="hand2").pack(pady=2)

            def _speak_example(ex=w["example"]):
                speak(ex, voice="Daniel", rate=160)

            tk.Button(card, text="📖 例句", command=_speak_example,
                      font=("Microsoft YaHei", 9), bg=PALETTE["lavender"], fg=PALETTE["text"],
                      relief="flat", cursor="hand2").pack()

    def _update_themes(*_):
        grade = grade_var.get()
        theme_listbox.delete(0, tk.END)
        for t in WORD_BANK.get(grade, {}).keys():
            theme_listbox.insert(tk.END, t)
        _rebuild_cards(grade)

    def _on_theme_select(e):
        sel = theme_listbox.curselection()
        theme = theme_listbox.get(sel[0]) if sel else None
        _rebuild_cards(grade_var.get(), theme_filter=theme, keyword=search_var.get().strip() or None)

    def _on_search(*_):
        _rebuild_cards(grade_var.get(), keyword=search_var.get().strip() or None)

    grade_var.trace_add("write", _update_themes)
    theme_listbox.bind("<<ListboxSelect>>", _on_theme_select)
    search_var.trace_add("write", _on_search)
    search_entry.bind("<Return>", lambda e: _on_search())

    _update_themes()


# ═══════════════════════════════════════════════
# 🧩 模块 2: 📐 语法专题 Tab
# ═══════════════════════════════════════════════
def build_grammar_tab(parent):
    """构建语法专题子 Tab"""
    outer = tk.Frame(parent, bg=PALETTE["bg"]); outer.pack(fill=tk.BOTH, expand=True)

    # 顶部年级筛选
    top_bar = tk.Frame(outer, bg=PALETTE["bg"]); top_bar.pack(fill=tk.X, padx=12, pady=8)
    tk.Label(top_bar, text="📐 按年级筛选:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    grade_var = tk.StringVar(value="全部")
    grade_cb = ttk.Combobox(top_bar, textvariable=grade_var,
                            values=["全部", "三年级", "四年级", "五年级"], width=10, state="readonly")
    grade_cb.pack(side=tk.LEFT, padx=6)

    # 左右分栏
    main_pane = tk.PanedWindow(outer, orient=tk.HORIZONTAL, sashwidth=6, bg=PALETTE["bg"])
    main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    # 左: 语法点列表
    left = tk.Frame(main_pane, bg=PALETTE["bg"], width=200)
    main_pane.add(left, minsize=160)
    tk.Label(left, text="📋 语法点列表", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(pady=6)

    list_frame = tk.Frame(left, bg=PALETTE["bg"]); list_frame.pack(fill=tk.BOTH, expand=True, padx=4)

    # 右: 详情 + AI 讲解 + AI 出题
    right = tk.Frame(main_pane, bg=PALETTE["bg"])
    main_pane.add(right, minsize=400)

    detail_txt = scrolledtext.ScrolledText(right, font=PALETTE["body_font"],
                                           bg=PALETTE["white"], fg=PALETTE["text"],
                                           relief="flat", bd=0, wrap="word",
                                           padx=14, pady=14, height=18)
    _reg_font(detail_txt, PALETTE["body_font"])
    detail_txt.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

    # AI 按钮
    btn_frame = tk.Frame(right, bg=PALETTE["bg"]); btn_frame.pack(fill=tk.X, pady=4)
    ai_explain_btn = tk.Button(btn_frame, text="🤖 AI 讲解 (大白话)", font=PALETTE["body_bold"],
                               bg=PALETTE["lavender"], fg=PALETTE["lavender_dark"],
                               relief="flat", padx=12, pady=6, cursor="hand2", state="disabled")
    ai_explain_btn.pack(side=tk.LEFT, padx=6)
    ai_quiz_btn = tk.Button(btn_frame, text="🎲 AI 出一道练习", font=PALETTE["body_bold"],
                            bg=PALETTE["mint"], fg=PALETTE["mint_dark"],
                            relief="flat", padx=12, pady=6, cursor="hand2", state="disabled")
    ai_quiz_btn.pack(side=tk.LEFT, padx=6)
    ai_answer_btn = tk.Button(btn_frame, text="💡 看答案", font=PALETTE["body_bold"],
                              bg=PALETTE["sun"], fg="#8B6914",
                              relief="flat", padx=12, pady=6, cursor="hand2", state="disabled")
    ai_answer_btn.pack(side=tk.LEFT, padx=6)

    # AI 出题结果显示
    quiz_frame = tk.LabelFrame(right, text="📝 AI 练习", bg=PALETTE["bg"],
                               font=PALETTE["body_bold"], fg=PALETTE["pink_dark"])
    quiz_frame.pack(fill=tk.X, pady=6)
    quiz_txt = scrolledtext.ScrolledText(quiz_frame, font=PALETTE["body_font"],
                                         bg=PALETTE["white"], fg=PALETTE["text"],
                                         relief="flat", bd=0, wrap="word",
                                         padx=12, pady=10, height=6)
    _reg_font(quiz_txt, PALETTE["body_font"])
    quiz_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    current_grammar = {"data": None, "current_quiz": None, "current_answer": None}

    def _format_grammar(g):
        lines = []
        lines.append(f"{'='*60}")
        lines.append(f"  {g['emoji']} {g['title']}  ({g['grade']})")
        lines.append(f"{'='*60}\n")
        lines.append(f"📌 【规则】")
        lines.append(f"  {g['rule']}\n")
        lines.append(f"🎯 【什么时候用】")
        lines.append(f"  {g['when']}\n")
        if g.get("signal"):
            lines.append(f"⏰ 【标志词】")
            lines.append(f"  {g['signal']}\n")
        lines.append(f"✅ 【例句】")
        for ex in g["examples"]:
            lines.append(f"  • {ex}")
        lines.append("")
        lines.append(f"💡 【要点/坑】")
        for tip in g["tips"]:
            lines.append(f"  {tip}")
        lines.append("")
        return "\n".join(lines)

    def _show_grammar(g):
        current_grammar["data"] = g
        current_grammar["current_quiz"] = None
        current_grammar["current_answer"] = None
        detail_txt.delete("1.0", "end")
        detail_txt.insert("1.0", _format_grammar(g))
        quiz_txt.delete("1.0", "end")
        quiz_txt.insert("1.0", "👉 点击下方 🎲 AI 出一道练习 按钮，AI 会根据这个语法点生成练习题")
        state = "normal" if HAS_AI else "disabled"
        ai_explain_btn.config(state=state)
        ai_quiz_btn.config(state=state)
        ai_answer_btn.config(state="disabled")
        if not HAS_AI:
            quiz_txt.insert("end", "\n\n⚠️ 未检测到 AI 配置, 请在主程序 设置→AI 里配置 deepseek")

    def _rebuild_list(*_):
        for w in list_frame.winfo_children():
            w.destroy()
        grade = grade_var.get()
        items = [g for g in GRAMMAR_BANK if grade == "全部" or g["grade"] == grade]
        for g in items:
            color = PALETTE["pink"] if g["grade"] == "三年级" else (PALETTE["sky"] if g["grade"] == "四年级" else PALETTE["lavender"])
            b = tk.Button(list_frame, text=f"{g['emoji']} {g['title']}",
                          command=lambda gr=g: _select_grammar(gr),
                          font=PALETTE["body_font"], bg=color, fg=PALETTE["text"],
                          relief="flat", anchor="w", padx=8, pady=6,
                          cursor="hand2")
            b.pack(fill=tk.X, pady=3)

    def _select_grammar(g):
        # 视觉选中效果
        for w in list_frame.winfo_children():
            try:
                w.config(relief="flat")
            except Exception:
                pass
        _show_grammar(g)

    def _ai_explain():
        g = current_grammar["data"]
        if not g or not HAS_AI:
            return
        ai_explain_btn.config(state="disabled", text="⏳ AI 讲解中...")
        quiz_txt.delete("1.0", "end")
        quiz_txt.insert("1.0", "🤖 正在调用 AI 进行大白话讲解...\n(可能需要 5-15 秒)")

        def _do():
            result = call_deepseek(
                system_prompt="你是一位非常有耐心的小学英语老师, 用小学生听得懂的大白话讲解语法, 多用比喻和例子, 不要用术语。",
                user_prompt=f"""请用小学生能听懂的方式讲解这个英语语法点:

语法名称: {g['title']}
适用年级: {g['grade']}
核心规则: {g['rule']}
什么时候用: {g['when']}
标志词: {g.get('signal', '无')}
例子: {chr(10).join('- ' + e for e in g['examples'])}

请按以下结构讲解 (简短, 适合孩子):
1. 🎯 一句话总结 (打个比方)
2. 📌 核心规则 (再用大白话讲一遍)
3. ✅ 举2-3个简单例子 (用小学常见的词)
4. ⚠️ 最容易错的地方 (用❌和✅对比)
""",
                temperature=0.5,
                max_tokens=1500,
            )
            quiz_txt.delete("1.0", "end")
            if result:
                quiz_txt.insert("1.0", f"🤖 AI 讲解 ({g['title']})\n{'='*50}\n\n{result}")
            else:
                quiz_txt.insert("1.0", "❌ AI 调用失败, 请检查网络或 API Key")
            ai_explain_btn.config(state="normal", text="🤖 AI 讲解 (大白话)")

        threading.Thread(target=_do, daemon=True).start()

    def _ai_quiz():
        g = current_grammar["data"]
        if not g or not HAS_AI:
            return
        ai_quiz_btn.config(state="disabled", text="⏳ AI 出题中...")
        quiz_txt.delete("1.0", "end")
        quiz_txt.insert("1.0", "🎲 正在让 AI 出练习题...\n(可能需要 5-15 秒)")

        def _do():
            result = call_deepseek(
                system_prompt="你是一位上海小学英语老师, 出符合牛津上海版难度的练习题。答案要准确。",
                user_prompt=f"""请根据以下语法点出 3 道练习题, 面向 {g['grade']} 学生, 牛津上海版难度。

语法点: {g['title']}
规则: {g['rule']}
例子: {g['examples']}
常见错误: {g['tips']}

题型: 填空题 + 选择题混合

请严格按这个格式输出 (用 --- 分隔题目和答案):

📝 练习题:
1. [题目1]
   A. ...  B. ...  C. ...  (选择题时)
2. [题目2]
3. [题目3]

---

✅ 答案:
1. [答案1]  💡 [简短解析]
2. [答案2]  💡 [简短解析]
3. [答案3]  💡 [简短解析]
""",
                temperature=0.7,
                max_tokens=2000,
            )
            quiz_txt.delete("1.0", "end")
            if result:
                # 分离题目和答案
                parts = result.split("---")
                if len(parts) >= 2:
                    quiz_txt.insert("1.0", f"📝 AI 练习题 ({g['title']})\n{'='*50}\n\n{parts[0].strip()}\n\n--- 答案请点下面的 🔍 看答案 按钮 ---")
                    current_grammar["current_answer"] = parts[1].strip()
                    current_grammar["current_quiz"] = parts[0].strip()
                    ai_answer_btn.config(state="normal")
                else:
                    quiz_txt.insert("1.0", result)
            else:
                quiz_txt.insert("1.0", "❌ AI 调用失败, 请检查网络或 API Key")
            ai_quiz_btn.config(state="normal", text="🎲 AI 出一道练习")

        threading.Thread(target=_do, daemon=True).start()

    def _show_answer():
        ans = current_grammar.get("current_answer")
        if ans:
            quiz_txt.delete("1.0", "end")
            quiz_txt.insert("1.0", f"📝 题目:\n{current_grammar.get('current_quiz', '')}\n\n{'='*50}\n\n✅ 答案与解析:\n\n{ans}")

    ai_explain_btn.config(command=_ai_explain)
    ai_quiz_btn.config(command=_ai_quiz)
    ai_answer_btn.config(command=_show_answer)
    grade_var.trace_add("write", _rebuild_list)
    _rebuild_list()
    if GRAMMAR_BANK:
        _select_grammar(GRAMMAR_BANK[0])


# ═══════════════════════════════════════════════
# 🧩 模块 3: 🎮 词汇闪卡 Tab
# ═══════════════════════════════════════════════
def build_flashcard_tab(parent):
    """构建词汇闪卡子 Tab"""
    outer = tk.Frame(parent, bg=PALETTE["bg"]); outer.pack(fill=tk.BOTH, expand=True)

    # 控制栏
    ctrl = tk.Frame(outer, bg=PALETTE["bg"]); ctrl.pack(fill=tk.X, padx=12, pady=8)
    tk.Label(ctrl, text="🎮 模式:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    mode_var = tk.StringVar(value="闪卡模式")
    mode_cb = ttk.Combobox(ctrl, textvariable=mode_var, width=12,
                           values=["闪卡模式", "选择题模式"], state="readonly")
    mode_cb.pack(side=tk.LEFT, padx=6)

    tk.Label(ctrl, text="  📚 年级:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    grade_var = tk.StringVar(value="三年级上")
    grade_cb = ttk.Combobox(ctrl, textvariable=grade_var, width=8,
                            values=list(WORD_BANK.keys()), state="readonly")
    grade_cb.pack(side=tk.LEFT, padx=6)

    tk.Label(ctrl, text="  🔢 数量:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    num_var = tk.StringVar(value="10")
    num_cb = ttk.Combobox(ctrl, textvariable=num_var, width=5,
                          values=["5", "10", "15", "20", "30"], state="readonly")
    num_cb.pack(side=tk.LEFT, padx=6)

    start_btn = tk.Button(ctrl, text="▶️ 开始", font=PALETTE["body_bold"],
                          bg=PALETTE["mint"], fg=PALETTE["mint_dark"],
                          relief="flat", padx=16, pady=4, cursor="hand2")
    start_btn.pack(side=tk.LEFT, padx=10)

    def _flash_help():
        messagebox.showinfo("词汇闪卡 · 玩法说明", """🎮 两种模式:

📖 闪卡模式 (认词):
  1. 屏幕出现英文单词 + 音标
  2. 先自己读一遍、想一想中文意思
  3. 点「🔊 朗读单词」听发音
  4. 看下面的中文和例句, 检验自己猜对没有
  5. 点「✅ 认识」或「🤔 不认识」, 自动进入下一个词
  6. 最后统计认识了多少个

🎯 选择题模式 (选义):
  屏幕给出英文单词, 下面 4 个中文选项, 点正确的那个,
  立刻告诉对错, 1.5 秒后自动下一题。

💡 建议: 每次 10 个词, 不认识的词多听两遍发音,
   连续做 3-5 天同一组词, 记忆最牢。""")

    tk.Button(ctrl, text="❓ 玩法", font=PALETTE["small_font"],
              bg=PALETTE["white"], fg=PALETTE["text_light"], relief="flat",
              padx=10, pady=4, cursor="hand2", command=_flash_help
              ).pack(side=tk.LEFT, padx=4)

    # 状态显示
    status_var = tk.StringVar(value="👋 闪卡模式=看词→翻看中文→点认识/不认识; 选择题模式=看英文选中文")
    tk.Label(outer, textvariable=status_var, bg=PALETTE["bg"],
             font=PALETTE["small_font"], fg=PALETTE["text_light"]).pack(pady=4)

    # 主卡片区
    card_area = tk.Frame(outer, bg=PALETTE["bg"]); card_area.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

    # 闪卡
    flash_card = tk.Frame(card_area, bg=PALETTE["white"], relief="flat",
                          highlightbackground=PALETTE["sky"], highlightthickness=3)
    # 选择题
    quiz_area = tk.Frame(card_area, bg=PALETTE["bg"])

    state = {"words": [], "idx": 0, "correct": 0, "total": 0, "quiz_correct": 0, "options": [], "quiz_answer": None}

    def _show_flash():
        flash_card.pack(fill=tk.BOTH, expand=True)
        quiz_area.pack_forget()

        for w in flash_card.winfo_children():
            w.destroy()
        if state["idx"] >= len(state["words"]):
            _show_result()
            return

        w = state["words"][state["idx"]]
        state_var.set(f"📖 闪卡 {state['idx']+1}/{len(state['words'])}")

        tk.Label(flash_card, text=w["word"], bg=PALETTE["white"],
                 font=("Microsoft YaHei", 40, "bold"),
                 fg=PALETTE["sky_dark"]).pack(pady=(30, 10))
        tk.Label(flash_card, text=w["ipa"], bg=PALETTE["white"],
                 font=("Arial", 18), fg=PALETTE["text_light"]).pack(pady=4)
        tk.Label(flash_card, text="先自己读一遍、想一想中文, 再看下面核对",
                 bg=PALETTE["white"],
                 font=PALETTE["small_font"], fg=PALETTE["pink_dark"]).pack(pady=4)

        inner = tk.Frame(flash_card, bg=PALETTE["white"]); inner.pack(pady=20)
        tk.Label(inner, text=w["cn"], bg=PALETTE["white"],
                 font=PALETTE["body_bold"], fg=PALETTE["text"]).pack()
        tk.Label(inner, text=w["example"], bg=PALETTE["white"],
                 font=PALETTE["small_font"], fg=PALETTE["text"]).pack(pady=4)

        btns = tk.Frame(flash_card, bg=PALETTE["white"]); btns.pack(pady=20)
        tk.Button(btns, text="🔊 朗读单词", font=PALETTE["body_bold"],
                  command=lambda: speak(w["word"], "Daniel"),
                  bg=PALETTE["sky"], fg="white", relief="flat", padx=14, pady=6,
                  cursor="hand2").pack(side=tk.LEFT, padx=6)
        tk.Button(btns, text="📖 朗读例句", font=PALETTE["body_bold"],
                  command=lambda: speak(w["example"], "Daniel", 160),
                  bg=PALETTE["lavender"], fg=PALETTE["lavender_dark"], relief="flat", padx=14, pady=6,
                  cursor="hand2").pack(side=tk.LEFT, padx=6)
        def _rate(_known):
            if _known:
                state["correct"] += 1
            _next_flash()

        tk.Button(btns, text="✅ 认识", font=PALETTE["body_bold"],
                  command=lambda: _rate(True),
                  bg=PALETTE["mint"], fg=PALETTE["mint_dark"], relief="flat", padx=16, pady=6,
                  cursor="hand2").pack(side=tk.LEFT, padx=6)
        tk.Button(btns, text="🤔 不认识", font=PALETTE["body_bold"],
                  command=lambda: _rate(False),
                  bg=PALETTE["sun"], fg=PALETTE["text"], relief="flat", padx=16, pady=6,
                  cursor="hand2").pack(side=tk.LEFT, padx=6)

    def _next_flash():
        state["idx"] += 1
        _show_flash()

    def _show_quiz():
        flash_card.pack_forget()
        quiz_area.pack(fill=tk.BOTH, expand=True)
        for w in quiz_area.winfo_children():
            w.destroy()

        if state["idx"] >= state["total"]:
            _show_result()
            return

        # 生成题
        correct_word = state["words"][state["idx"]]
        all_words = []
        for theme, wlist in WORD_BANK.get(grade_var.get(), {}).items():
            all_words.extend(wlist)
        distractors = [w for w in all_words if w["cn"] != correct_word["cn"]]
        random.shuffle(distractors)
        options = [correct_word["cn"]] + [d["cn"] for d in distractors[:3]]
        random.shuffle(options)

        state["quiz_answer"] = correct_word["cn"]
        state["options"] = options

        status_var.set(f"🎯 选择: {state['idx']+1}/{state['total']}   答对: {state['quiz_correct']}")

        tk.Label(quiz_area, text=f"以下哪个是 “{correct_word['word']}” 的意思?",
                 bg=PALETTE["bg"], font=PALETTE["body_bold"],
                 fg=PALETTE["text"]).pack(pady=(20, 30))

        tk.Button(quiz_area, text="🔊 听一下", font=PALETTE["body_bold"],
                  command=lambda: speak(correct_word["word"], "Daniel"),
                  bg=PALETTE["sky"], fg="white", relief="flat", padx=16, pady=6,
                  cursor="hand2").pack(pady=4)

        result_lbl = tk.Label(quiz_area, text="", bg=PALETTE["bg"],
                              font=PALETTE["body_bold"])
        result_lbl.pack(pady=10)

        opts_frame = tk.Frame(quiz_area, bg=PALETTE["bg"]); opts_frame.pack(pady=6)

        def _pick(opt, btn):
            if opt == state["quiz_answer"]:
                state["quiz_correct"] += 1
                btn.config(bg=PALETTE["mint"], fg=PALETTE["mint_dark"])
                result_lbl.config(text=f"✅ 正确! {correct_word['word']} = {correct_word['cn']}",
                                  fg=PALETTE["mint_dark"])
            else:
                btn.config(bg=PALETTE["pink"], fg=PALETTE["pink_dark"])
                result_lbl.config(text=f"❌ 错误! 正确答案: {state['quiz_answer']}",
                                  fg=PALETTE["pink_dark"])
            # 禁用所有按钮
            for b in opts_frame.winfo_children():
                try: b.config(state="disabled")
                except: pass
            # 1秒后下一题
            quiz_area.after(1500, lambda: _next_quiz())

        for i, opt in enumerate(options):
            b = tk.Button(opts_frame, text=f"   {chr(65+i)}. {opt}   ",
                          font=PALETTE["body_font"], bg=PALETTE["white"], fg=PALETTE["text"],
                          relief="flat", highlightbackground=PALETTE["sky"],
                          highlightthickness=2, padx=18, pady=8, cursor="hand2")
            b.pack(pady=6, padx=6, fill=tk.X)
            b.config(command=lambda o=opt, bb=b: _pick(o, bb))

    def _next_quiz():
        state["idx"] += 1
        _show_quiz()

    def _show_result():
        for w in card_area.winfo_children():
            w.destroy()
        status_var.set("🎉 完成!")
        mode = mode_var.get()
        correct = state["correct"] if mode == "闪卡模式" else state["quiz_correct"]
        total = state["total"]

        tk.Label(card_area, text="🎉 练习完成!", bg=PALETTE["bg"],
                 font=("Microsoft YaHei", 32, "bold"),
                 fg=PALETTE["mint_dark"]).pack(pady=30)
        tk.Label(card_area, text=f"答对 {correct}/{total} 题", bg=PALETTE["bg"],
                 font=PALETTE["body_bold"], fg=PALETTE["text"]).pack(pady=6)
        if total > 0:
            pct = correct / total * 100
            msg = "🌟 太棒了!" if pct >= 90 else ("👍 不错!" if pct >= 70 else "💪 继续加油!")
            tk.Label(card_area, text=msg, bg=PALETTE["bg"],
                     font=PALETTE["body_bold"], fg=PALETTE["pink_dark"]).pack(pady=6)

        tk.Button(card_area, text="🔁 再来一轮", font=PALETTE["body_bold"],
                  command=lambda: _start(),
                  bg=PALETTE["mint"], fg=PALETTE["mint_dark"],
                  relief="flat", padx=16, pady=8, cursor="hand2").pack(pady=20)

    def _start():
        grade = grade_var.get()
        num = int(num_var.get())
        # 收集所有单词
        all_words = []
        for theme, wlist in WORD_BANK.get(grade, {}).items():
            all_words.extend(wlist)
        random.shuffle(all_words)
        state["words"] = all_words[:num]
        state["idx"] = 0
        state["correct"] = 0
        state["quiz_correct"] = 0
        state["total"] = len(state["words"])
        if not state["words"]:
            messagebox.showwarning("提示", f"{grade} 没有单词数据")
            return
        if mode_var.get() == "闪卡模式":
            _show_flash()
        else:
            _show_quiz()

    start_btn.config(command=_start)


# ═══════════════════════════════════════════════
# 🧩 模块 4: ✍️ AI 综合练习 Tab
# ═══════════════════════════════════════════════
def _lazy_import_extras():
    """延迟导入 exam_word / exam_ai 额外函数 — 避免循环依赖"""
    from ui.exam_ai import call_deepseek_vision
    try:
        from ui.exam_word import generate_exam_word, open_word_for_print, generate_analysis_report
        HAS_EXAM_WORD = True
    except ImportError:
        HAS_EXAM_WORD = False
    return call_deepseek_vision, HAS_EXAM_WORD


# ─────────────────────────────────────────────
# 📄 AI 题目 → Word 试卷 (结构化)
# ─────────────────────────────────────────────
def _parse_questions_to_structured(raw_text: str) -> list:
    """把 AI 返回的题目文本解析成结构化 list
    返回: [ {"num": 1, "question": "...", "options": [...], "type": "choice|fill|trans"} ]
    """
    import re
    items = []
    lines = raw_text.strip().splitlines()
    cur = None
    for line in lines:
        s = line.strip()
        # 匹配 "1. " "1) " "1、" "1."
        m = re.match(r"^\s*(\d+)[\.）、\)]\s*(.+)", s)
        if m:
            if cur:
                items.append(cur)
            cur = {"num": int(m.group(1)), "question": m.group(2), "options": [], "type": "fill"}
        elif cur:
            # 选项 A. B. C. D.
            om = re.match(r"^\s*([A-D])[\.、\):：]\s*(.+)", s, re.I)
            if om:
                # 一行里塞了多个选项 (A. in   B. between   C. under) → 拆开
                for _p in re.split(r"\s+(?=[A-D][\.、\):：]\s)", om.group(2)):
                    _p = re.sub(r"^[A-D][\.、\):：]\s*", "", _p.strip())
                    if _p:
                        cur["options"].append(_p)
                cur["type"] = "choice"
            elif s.startswith("---") or not s:
                continue
            else:
                cur["question"] += " " + s
    if cur:
        items.append(cur)
    return items


def _parse_answer_map(ans_text: str) -> dict:
    """解析答案区 → {题号: 答案文本}

    兼容: "1. at" / "1) B — goes (三单)" / "1. A  2. B  3. C" /
          以及带 "答案区/参考答案" 标题、markdown 星号、分隔线的情况
    """
    import re
    ans = {}
    if not ans_text:
        return ans
    for raw in ans_text.splitlines():
        s = raw.strip().strip("*#").strip()
        if not s:
            continue
        # 跳过 "答案区/参考答案/答案解析" 等标题行与分隔线
        if re.match(r"^[\s\*#\-]*((参考)?答案|answer)", s, re.I) or re.fullmatch(r"[-=*_\s]+", s):
            continue
        pairs = re.findall(
            r"(?:^|[\s、,;，；])(\d{1,2})\s*[\.、\):：]\s*(.+?)(?=(?:\s+\d{1,2}\s*[\.、\):：])|$)", s)
        for num, val in pairs:
            val = val.strip(" 　-—*")
            if val:
                ans[int(num)] = val
    return ans


def _norm_text(t: str) -> str:
    import re
    t = (t or "").strip().lower()
    t = re.split(r"[—–\-:：（(]", t)[0]
    return re.sub(r"[^a-z0-9']", "", t)


def _resolve_choice_answer(ans: str, opts: list) -> tuple:
    """标准答案(字母/单词/带解析) → (选项字母, 选项文本); 无法对应返回 ('', 原文)"""
    import re
    a = (ans or "").strip()
    m = re.match(r"^([A-Da-d])\s*(?:[\.、\):：\-—]|$)", a)
    if m:
        L = m.group(1).upper()
        if L in "ABCD"[:len(opts)]:
            rest = re.sub(r"^[A-Da-d]\s*[\.、\):：\-—]?\s*", "", a).strip()
            return L, rest or opts["ABCD".index(L)]
    core = re.split(r"[—–:：（(]", a)[0].strip()
    nc = _norm_text(core)
    if nc:
        for j, o in enumerate(opts):
            if _norm_text(o) == nc:
                return "ABCD"[j], o
        for j, o in enumerate(opts):
            no = _norm_text(o)
            if no and (no in nc or nc in no):
                return "ABCD"[j], o
    return "", core or a


def _build_questions_for_word(raw_text: str, answers_text: str = "") -> tuple:
    """把 AI 题目 + 答案文本转成 questions 格式"""
    import re
    questions = []
    items = _parse_questions_to_structured(raw_text)

    # 只保留有实际题干的行 (防止把 "答案区" 之类标题当题)
    items = [it for it in items if len((it.get("question") or "").strip()) >= 2]

    ans_map = _parse_answer_map(answers_text)
    # 编号对不上时, 按顺序补齐 (如 AI 用了 1./2. 但答案编号跳号)
    nums = [it["num"] for it in items]
    if ans_map and len(ans_map) == len(items) and set(nums) != set(ans_map):
        for it, k in zip(items, sorted(ans_map)):
            ans_map.setdefault(it["num"], ans_map[k])

    for it in items:
        questions.append({
            "num": it["num"], "type": it["type"],
            "question": it["question"].strip(), "options": it["options"],
            "answer": (ans_map.get(it["num"]) or "").strip(), "score": 5,
        })
    return questions


# ─────────────────────────────────────────────
# 🆕 通用: HTML 生成器 (Safari 免费打印)
# ─────────────────────────────────────────────
def _generate_exam_html(grade, subject, topic, questions, answers_text="",
                         include_answer=False, time_limit=30, total_score=None):
    """生成漂亮的 A4 HTML 试卷 — macOS Safari 打开 → Cmd+P 免费打印"""
    total_score = total_score or sum(q.get("score", 5) for q in questions)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    type_label_cn = {"choice": "选择题", "fill": "填空题", "trans": "翻译题"}

    # 题目 HTML
    q_html = ""
    for i, q in enumerate(questions):
        type_cn = type_label_cn.get(q.get("type", "fill"), "题目")
        score = q.get("score", 5)
        q_html += f"""
        <div class="q-item">
            <div class="q-head">
                <span class="q-num">{i+1}.</span>
                <span class="q-type">{type_cn} ({score}分)</span>
            </div>
            <div class="q-text">{q['question']}</div>"""
        if q.get("options"):
            q_html += '<div class="q-options">'
            for j, opt in enumerate(q["options"]):
                q_html += f'<div class="q-opt">{chr(65+j)}. {opt}</div>'
            q_html += '</div>'
        else:
            q_html += f'<div class="q-blank">答: {"____" * 8}</div>'
        q_html += '</div>'

    # 答案页
    ans_html = ""
    if include_answer and answers_text:
        ans_html = f"""
        <div class="page-break"></div>
        <h1 class="ans-title">📖 参考答案 (家长对照)</h1>
        <div class="ans-body">{answers_text.replace(chr(10), '<br>')}</div>"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>{grade} {subject} {topic} 练习卷</title>
<style>
@page {{ size: A4; margin: 2cm; }}
* {{ box-sizing: border-box; }}
body {{
  font-family: "PingFang SC", "微软雅黑", "Microsoft YaHei", sans-serif;
  color: #222; max-width: 21cm; margin: 0 auto; padding: 0.5cm;
  font-size: 13px; line-height: 1.7;
}}
.page-break {{ page-break-before: always; }}
.exam-title {{
  text-align: center; font-size: 24pt; font-weight: bold;
  color: #1a5276; margin-bottom: 6px;
}}
.exam-info {{
  text-align: center; color: #555; font-size: 11pt;
  margin-bottom: 4px;
}}
.divider {{
  border-top: 2px dashed #aaa; margin: 16px 0 14px;
}}
.student-info {{
  display: flex; justify-content: space-between; font-size: 12pt;
  padding: 10px 0; border-bottom: 1px solid #ccc; margin-bottom: 16px;
}}
.student-info span {{ min-width: 25%; }}
.q-item {{ margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px dashed #eee; }}
.q-head {{ display: flex; align-items: baseline; gap: 8px; margin-bottom: 4px; }}
.q-num {{ font-weight: bold; font-size: 13pt; color: #1a5276; }}
.q-type {{
  background: #e8f4f8; color: #1a5276;
  padding: 1px 8px; border-radius: 10px; font-size: 10pt;
}}
.q-text {{ font-size: 12pt; margin: 4px 0; }}
.q-options {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4px 16px; margin: 6px 0 8px 0; padding-left: 8px; }}
.q-opt {{ font-size: 11pt; padding: 2px 0; }}
.q-blank {{ font-size: 12pt; padding: 8px 0; color: #666; }}
.ans-title {{
  text-align: center; font-size: 20pt; color: #1a5276;
  margin-bottom: 16px;
}}
.ans-body {{ font-size: 12pt; line-height: 2; white-space: pre-wrap; }}
@media print {{
  body {{ padding: 0; }}
  .no-print {{ display: none; }}
}}
.print-btn {{
  position: fixed; top: 12px; right: 12px;
  background: #ff6b6b; color: white; padding: 8px 16px;
  border: none; border-radius: 20px; cursor: pointer; font-size: 12pt;
  box-shadow: 0 2px 8px rgba(0,0,0,.2); z-index: 100;
}}
.print-btn:hover {{ background: #ff5252; }}
</style></head>
<body>
<button class="print-btn no-print" onclick="window.print()">🖨️ Cmd+P 打印</button>

<h1 class="exam-title">{grade} {subject} · {topic} 练习卷</h1>
<div class="exam-info">⏰ 考试时间: {time_limit}分钟 &nbsp;&nbsp; 💯 满分: {total_score}分 &nbsp;&nbsp; 📅 {now_str}</div>
<div class="divider"></div>

<div class="student-info">
  <span>姓名: <u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></span>
  <span>班级: <u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></span>
  <span>学号: <u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></span>
  <span>日期: <u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></span>
</div>

{q_html}
{ans_html}
</body></html>
"""


def _open_html_for_print(html_content, out_dir, filename):
    """写 HTML 到磁盘并唤起默认浏览器 (Safari) 免费打印"""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_content)
    subprocess.Popen(["open", path])
    return path


# ─────────────────────────────────────────────
# 🧹 清洗 AI 题目里混入的答案 (关键!)
# ─────────────────────────────────────────────
def _strip_answers_from_questions(text: str) -> str:
    """把 AI 可能混在题目里的答案文字剥掉, 保证学生版试卷干净"""
    if not text:
        return text

    result_lines = []
    for line in text.splitlines():
        s = line.rstrip()

        # 模式1: 行内有 "答案: xxx" "正确答案: xxx" "Answer: xxx"
        #         连同前面的选项字母 (B. / C. 等) 一起切干净
        s = re.sub(
            r"[（(【\[]?\s*"                               # 可选开头括号
            r"(正确?\s*)?"                                # "正确" 可选前缀
            r"(?:答案|Answer|answer)"                    # 关键词
            r"\s*[：:]?\s*"                              # 冒号
            r"[A-D]?\.?\s*"                              # 可能带选项字母 B. 的答案开头
            r"[^\s，。.\n，）)】\]]+",                    # 答案内容
            "", s, flags=re.IGNORECASE)

        # 模式2: "✅ 答案xxx" 标记
        s = re.sub(r"✅\s*", "", s)

        # 模式3: 行尾 "→ xxx" / "➡️ xxx"
        s = re.sub(r"\s+[→➡️]\s+.+$", "", s)

        # 模式4: 行尾独立的 "正确" 残留
        if re.search(r"正确\s*$", s) and "选择题" not in s:
            s = re.sub(r"\s+正确\s*$", "", s)

        # 模式5: 行尾 "答: xxx" (不是纯下划线的答题区)
        if re.search(r"[ \t]+答[：:]\s+[^\s_]", s):
            s = re.sub(r"[ \t]+答[：:]\s+[^\s_][^\n]*$", "", s)

        result_lines.append(s)

    # 清理连续空行
    cleaned, prev_empty = [], False
    for l in result_lines:
        if l.strip():
            cleaned.append(l.rstrip())
            prev_empty = False
        elif not prev_empty:
            cleaned.append("")
            prev_empty = True
    return "\n".join(cleaned).strip() + "\n"


# ─────────────────────────────────────────────
# 📄 Word 生成器 (python-docx, 可选依赖)
# ─────────────────────────────────────────────
def _generate_exam_word(grade, subject, topic, questions, answers_text="",
                        include_answer=False, time_limit=30, total_score=None):
    """生成 Word 试卷 — 如果装了 python-docx"""
    from docx import Document
    from docx.shared import Pt, Cm, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    total_score = total_score or sum(q.get("score", 5) for q in questions)
    type_label_cn = {"choice": "选择题", "fill": "填空题", "trans": "翻译题"}

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21); sec.page_height = Cm(29.7)
    for m in ("left", "right", "top", "bottom"):
        setattr(sec, f"{m}_margin", Cm(2.5))

    def _r(p, t, size=12, bold=False, color=None):
        r = p.add_run(t); r.font.name = "Arial"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        r.font.size = Pt(size); r.font.bold = bold
        if color: r.font.color.rgb = RGBColor(*color)

    # 标题
    tp = doc.add_paragraph(); tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _r(tp, f"{grade} {subject} · {topic} 练习卷", 22, bold=True, color=(26,82,118))
    info = doc.add_paragraph(); info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _r(info, f"⏰ {time_limit}分钟    💯 {total_score}分    📅 {datetime.now().strftime('%Y-%m-%d')}", 11, color=(100,100,100))
    doc.add_paragraph("─"*40)

    # 考生信息
    tbl = doc.add_table(rows=1, cols=4); tbl.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for c, label in zip(tbl.rows[0].cells, ["姓名：____________", "班级：____________", "学号：____________", "日期：____________"]):
        _r(c.paragraphs[0], label, 11)
    doc.add_paragraph()

    # 题目
    for i, q in enumerate(questions):
        type_cn = type_label_cn.get(q.get("type", "fill"), "题目")
        score = q.get("score", 5)
        p = doc.add_paragraph()
        _r(p, f"{i+1}. ({score}分) [{type_cn}] ", 12, bold=True, color=(26,82,118))
        _r(p, q["question"], 12)
        if q.get("options"):
            opt = doc.add_paragraph()
            _r(opt, "   " + "   ".join(f"{chr(65+j)}. {o}" for j, o in enumerate(q["options"])), 11)
        else:
            blank = doc.add_paragraph()
            _r(blank, "   答: " + "____"*8, 11, color=(120,120,120))

    # 答案页
    if include_answer and answers_text:
        doc.add_page_break()
        at = doc.add_paragraph(); at.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _r(at, "📖 参考答案 (家长对照)", 20, bold=True, color=(26,82,118))
        doc.add_paragraph()
        for line in answers_text.splitlines():
            p = doc.add_paragraph()
            _r(p, line, 12)

    return doc


def _has_python_docx():
    try:
        import docx; return True
    except ImportError:
        return False


# ═══════════════════════════════════════════════
# 🧩 模块 4: ✍️ AI 综合练习 Tab — 增强版
#    新增: 生成Word / 拍照OCR / 批改弹窗 / 打印
# ═══════════════════════════════════════════════
def build_ai_practice_tab(parent):
    """构建增强版 AI 综合练习子 Tab"""
    outer = tk.Frame(parent, bg=PALETTE["bg"]); outer.pack(fill=tk.BOTH, expand=True)

    # ── 配置区 ──
    cfg = tk.LabelFrame(outer, text="⚙️ AI 练习配置", bg=PALETTE["bg"],
                        font=PALETTE["body_bold"], fg=PALETTE["sky_dark"])
    cfg.pack(fill=tk.X, padx=12, pady=8)

    row1 = tk.Frame(cfg, bg=PALETTE["bg"]); row1.pack(fill=tk.X, padx=12, pady=6)
    tk.Label(row1, text="📚 年级:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    grade_var = tk.StringVar(value="四年级上")
    ttk.Combobox(row1, textvariable=grade_var, width=8, state="readonly",
                 values=list(WORD_BANK.keys())).pack(side=tk.LEFT, padx=6)
    tk.Label(row1, text="  📝 题型:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    type_var = tk.StringVar(value="综合测试")
    ttk.Combobox(row1, textvariable=type_var, width=12, state="readonly",
                 values=["综合测试", "时态专项", "介词专项", "词汇专项", "翻译专项"]).pack(side=tk.LEFT, padx=6)
    tk.Label(row1, text="  🔢 题数:", bg=PALETTE["bg"], font=PALETTE["body_bold"]).pack(side=tk.LEFT)
    num_var = tk.StringVar(value="5")
    ttk.Combobox(row1, textvariable=num_var, width=5, state="readonly",
                 values=["3", "5", "8", "10"]).pack(side=tk.LEFT, padx=6)

    gen_btn = tk.Button(row1, text="🤖 AI 出题", font=PALETTE["body_bold"],
                        bg=PALETTE["lavender"], fg=PALETTE["lavender_dark"],
                        relief="flat", padx=12, pady=3, cursor="hand2")
    gen_btn.pack(side=tk.LEFT, padx=8)

    online_btn = tk.Button(row1, text="📝 在线答题", font=PALETTE["body_bold"],
                           bg=PALETTE["sun"], fg="#8B6914", relief="flat",
                           padx=12, pady=3, cursor="hand2", state="disabled",
                           activebackground="#F4D03F", activeforeground="#8B6914")
    online_btn.pack(side=tk.LEFT, padx=4)

    word_btn = tk.Button(row1, text="📄学生试卷", font=PALETTE["body_bold"],
                         bg=PALETTE["sky"], fg="white", relief="flat",
                         padx=10, pady=3, cursor="hand2", state="disabled",
                         activebackground="#5DADE2", activeforeground="white")
    word_btn.pack(side=tk.LEFT, padx=4)

    print_btn = tk.Button(row1, text="🖨️家长打印版", font=PALETTE["body_bold"],
                          bg=PALETTE["pink"], fg="white", relief="flat",
                          padx=10, pady=3, cursor="hand2", state="disabled",
                          activebackground="#E74C3C", activeforeground="white")
    print_btn.pack(side=tk.LEFT, padx=4)
    tk.Label(row1, text="(都含 HTML + 可选 Word)", bg=PALETTE["bg"],
             fg=PALETTE["text_light"], font=PALETTE["small_font"]).pack(side=tk.LEFT, padx=4)

    # ── 题目区 ──
    q_frame = tk.LabelFrame(outer, text="📝 AI 生成的题目 (可直接打印给孩子做)", bg=PALETTE["bg"],
                            font=PALETTE["body_bold"], fg=PALETTE["pink_dark"])
    q_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)
    q_txt = scrolledtext.ScrolledText(q_frame, font=PALETTE["body_font"],
                                      bg=PALETTE["white"], fg=PALETTE["text"],
                                      relief="flat", bd=0, wrap="word",
                                      padx=14, pady=14, height=6)
    _reg_font(q_txt, PALETTE["body_font"])
    q_txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    q_txt.insert("1.0", "👉 选好年级/题型/题数 → 点 🤖 AI 出题 → 点 📄 生成Word → 🖨️ 直接打印给孩子做")

    # ── 作答区 ──
    ans_frame = tk.LabelFrame(outer, text="✍️ 孩子的答案", bg=PALETTE["bg"],
                              font=PALETTE["body_bold"], fg=PALETTE["mint_dark"])
    ans_frame.pack(fill=tk.X, padx=12, pady=6)

    # 快捷按钮行
    quick_row = tk.Frame(ans_frame, bg=PALETTE["bg"]); quick_row.pack(fill=tk.X, padx=8, pady=(4, 2))
    photo_btn = tk.Button(quick_row, text="📷 拍照OCR输入", font=PALETTE["body_bold"],
                          bg=PALETTE["sun"], fg="#8B6914", relief="flat",
                          padx=10, pady=2, cursor="hand2")
    photo_btn.pack(side=tk.LEFT, padx=4)
    clear_btn = tk.Button(quick_row, text="🗑️ 清空重填", font=PALETTE["body_bold"],
                          bg=PALETTE["white"], fg=PALETTE["text"], relief="flat",
                          padx=10, pady=2, cursor="hand2")
    clear_btn.pack(side=tk.LEFT, padx=4)
    tk.Label(quick_row, text="💡 提示: 手动输入或拍照上传, AI 自动识别 → 直接点 ✅ AI批改",
             bg=PALETTE["bg"], fg=PALETTE["text_light"],
             font=PALETTE["small_font"]).pack(side=tk.RIGHT, padx=8)

    ans_txt = scrolledtext.ScrolledText(ans_frame, font=PALETTE["body_font"],
                                        bg=PALETTE["white"], fg=PALETTE["text"],
                                        relief="flat", bd=0, wrap="word",
                                        padx=14, pady=10, height=4)
    _reg_font(ans_txt, PALETTE["body_font"])
    ans_txt.pack(fill=tk.X, padx=8, pady=4)

    grade_btn = tk.Button(outer, text="✅ AI 批改 (自动分析 + 可打印报告)",
                          font=("Microsoft YaHei", 14, "bold"),
                          bg=PALETTE["mint_dark"], fg="white",
                          relief="flat", padx=24, pady=8, cursor="hand2")
    grade_btn.pack(pady=6)

    # ── 状态 ──
    state = {"questions": "", "answers": "", "answers_with_ans": ""}

    def _check_ai():
        _ensure_helpers()
        if not _HAS_AI:
            messagebox.showwarning("AI 未配置", "请先配置 deepseek API Key")
            return False
        return True

    # ═══════════════════════════════════════
    # 🤖 AI 出题
    # ═══════════════════════════════════════
    def _gen():
        if not _check_ai():
            return
        grade, tp, n = grade_var.get(), type_var.get(), int(num_var.get())
        gen_btn.config(state="disabled", text="⏳ 出题中...")
        q_txt.delete("1.0", "end"); q_txt.insert("1.0", "🤖 AI 正在出题... (5-15秒)")

        def _do():
            prompt = f"""你是上海小学英语老师 (牛津上海版)。请给 {grade} 学生出 {n} 道英语练习题, 题型: {tp}。

上海英语特色要求:
- 牛津上海版独有句型 (ask sb to do / enjoy doing 等)
- 上海统考高频考点
- 难度匹配 {grade}
- 每题有明确考点

⚠️ 关键要求:
- 题目里绝对不能出现任何答案! 不能写 "答案: B" / "(答案: xxx)" / "→ 选B" 等
- 题目就是纯题目, 选项就是选项
- 答案全部写到最后 --- 分隔线之后

输出格式 (严格遵守):
  纯题目区 (绝对不能有答案):
    1. She ____ to school. (just the question, no answer!)
       A. go   B. goes   C. going

  --- (单独一行, 题目和答案的分隔线)

  答案区 (只在这部分有答案):
    1. B — goes (三单)
    2. played — 过去时
"""
            text = _CALL_DEEPSEEK(
                system_prompt="你是上海小学英语老师, 出题精准, 牛津上海版体系。",
                user_prompt=prompt, temperature=0.7, max_tokens=1800)
            q_txt.delete("1.0", "end")
            if text:
                # 分离题目和答案
                if "---" in text:
                    q_part, a_part = text.split("---", 1)
                else:
                    q_part, a_part = text, ""
                # 🆕 关键! 清洗题目里可能混的答案
                q_part_clean = _strip_answers_from_questions(q_part.strip())
                header = f"📝 {grade} · {tp} · {n}道\n{'='*50}\n\n"
                footer = f"\n\n--- 请在下方答案区输入 (每题编号 + 答案) ---\n   或点 📄 生成 → 🖨️ 打印给孩子做"
                q_txt.insert("1.0", header + q_part_clean + footer)
                state["questions"] = q_part_clean
                state["answers_with_ans"] = (q_part_clean, a_part.strip())
                word_btn.config(state="normal")
                print_btn.config(state="normal")
                online_btn.config(state="normal")
            else:
                q_txt.insert("1.0", "❌ AI 出题失败")
            gen_btn.config(state="normal", text="🤖 AI 出题")

        threading.Thread(target=_do, daemon=True).start()

    # ═══════════════════════════════════════
    # 📄 生成 Word 试卷 + 打印
    # ═══════════════════════════════════════
    def _gen_word_and_print(include_answer=False):
        """📄 生成试卷 → 弹窗让用户选打开 Word / HTML"""
        if not state.get("questions"):
            messagebox.showinfo("提示", "请先让 AI 出题")
            return

        grade, tp = grade_var.get(), type_var.get()
        ans_text = state.get("answers_with_ans", ("",""))[1] if include_answer else ""
        questions = _build_questions_for_word(state["questions"], ans_text)
        questions = [{**q, "question": _strip_answers_from_questions(q["question"])} for q in questions]
        if not questions:
            questions = [{"num": i+1, "type": "fill", "question": "请查看",
                          "options": [], "answer": "", "score": 5} for i in range(5)]

        # 预先准备两种格式
        html_content = _generate_exam_html(
            grade, "英语", tp, questions, ans_text, include_answer=include_answer)
        has_docx = _has_python_docx()
        doc = None
        if has_docx:
            try:
                doc = _generate_exam_word(grade, "英语", tp, questions, ans_text,
                                          include_answer=include_answer)
            except Exception:
                doc = None

        out_dir = os.path.join(os.path.expanduser("~"), "Desktop", "AI英语练习")
        os.makedirs(out_dir, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d_%H%M')
        suffix = "_家长版含答案" if include_answer else "_学生版无答案"
        fname_html = f"{grade}_{tp}{suffix}_{stamp}.html"
        fname_docx = f"{grade}_{tp}{suffix}_{stamp}.docx"
        path_html = os.path.join(out_dir, fname_html)
        path_docx = os.path.join(out_dir, fname_docx)

        # 🆕 弹窗让用户选格式
        label = "📖 学生试卷 (干净无答案)" if not include_answer else "📖 家长打印版 (含答案)"
        win = tk.Toplevel()
        win.title(f"选择格式 — {label}")
        win.configure(bg=PALETTE["bg"])
        win.geometry("420x260")
        win.transient(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)
        win.grab_set()

        tk.Label(win, text=f"{label}", bg=PALETTE["bg"],
                 font=("Microsoft YaHei", 14, "bold"),
                 fg=PALETTE["lavender_dark"]).pack(pady=(16, 4))
        tk.Label(win, text="请选择打开哪种格式 (都可打印)", bg=PALETTE["bg"],
                 font=PALETTE["body_font"], fg=PALETTE["text_light"]).pack(pady=(0, 12))

        def _open_html_only():
            _open_html_for_print(html_content, out_dir, fname_html)
            win.destroy()

        def _open_docx():
            if doc:
                doc.save(path_docx)
                subprocess.Popen(["open", path_docx])
            else:
                messagebox.showwarning("Word 不可用",
                    "本机未装 python-docx\n\n已改为打开 HTML 免费版")
                _open_html_for_print(html_content, out_dir, fname_html)
            win.destroy()

        def _open_both():
            _open_html_for_print(html_content, out_dir, fname_html)
            if doc:
                doc.save(path_docx)
                subprocess.Popen(["open", path_docx])
            win.destroy()

        def _open_folder():
            # 只存不打开，让用户自己选
            _open_html_for_print(html_content, out_dir, fname_html)
            if doc:
                doc.save(path_docx)
            subprocess.Popen(["open", out_dir])
            win.destroy()

        # 按钮
        btns = tk.Frame(win, bg=PALETTE["bg"]); btns.pack(pady=10)

        tk.Button(btns, text="🌐 打开 HTML (Safari 免费打印)",
                  command=_open_html_only,
                  font=PALETTE["body_bold"], bg=PALETTE["sky"], fg="white",
                  relief="flat", padx=16, pady=8, cursor="hand2", width=26).pack(pady=6)

        if doc:
            tk.Button(btns, text="📄 打开 Word (.docx)",
                      command=_open_docx,
                      font=PALETTE["body_bold"], bg="#2B579A", fg="white",
                      relief="flat", padx=16, pady=8, cursor="hand2", width=26).pack(pady=6)
        else:
            tk.Button(btns, text="📄 Word (未装 python-docx)",
                      command=lambda: messagebox.showinfo("提示", "运行: pip install python-docx\n推荐用 HTML 免费版"),
                      font=PALETTE["body_bold"], bg="#bbb", fg="white",
                      relief="flat", padx=16, pady=8, state="disabled", width=26).pack(pady=6)

        tk.Button(btns, text="📚 两个都生成 + 打开文件夹",
                  command=_open_folder,
                  font=PALETTE["body_font"], bg=PALETTE["lavender"], fg=PALETTE["lavender_dark"],
                  relief="flat", padx=16, pady=6, cursor="hand2", width=26).pack(pady=4)

        tk.Button(btns, text="取消", command=win.destroy,
                  font=PALETTE["small_font"], bg=PALETTE["white"], fg=PALETTE["text_light"],
                  relief="flat", padx=10, pady=4, cursor="hand2").pack(pady=6)

        win.bind("<Escape>", lambda e: win.destroy())

    def _gen_word():
        _gen_word_and_print(include_answer=False)  # 学生版, 干净

    def _print_exam():
        _gen_word_and_print(include_answer=True)   # 答案版, 家长打印对照

    def _clear_ans():
        ans_txt.delete("1.0", "end")

    # ═══════════════════════════════════════
    # 📝 在线答题 (题目+选项一起显示 → 完成自动批卷 + AI 分析)
    # ═══════════════════════════════════════
    def _open_online_quiz():
        if not state.get("questions"):
            messagebox.showinfo("提示", "请先点 🤖 AI 出题")
            return
        _q_part, _a_part = state.get("answers_with_ans", (state.get("questions", ""), ""))
        _qs = _build_questions_for_word(_q_part, _a_part)

        def _split_opts(_opts):
            """选项可能被解析成一行 (A. x  B. y  C. z), 这里拆开"""
            _out = []
            for _o in _opts:
                for _p in re.split(r"\s+(?=[A-D][\.、\)]\s)", str(_o)):
                    _p = re.sub(r"^[A-D][\.、\)]\s*", "", _p.strip())
                    if _p:
                        _out.append(_p)
            return _out

        _clean = []
        for _q in _qs:
            _opt = _split_opts(_q.get("options") or [])
            _text = _q.get("question", "")
            # 选项若混在题干同一行, 拆出来
            if not _opt:
                _m = re.search(r"\s(A[\.、\)]\s.+)", _text)
                if _m:
                    _text = _text[:_m.start()].strip()
                    _opt = _split_opts([_m.group(1)])
            _clean.append({"num": _q.get("num"), "question": _text,
                           "options": _opt, "answer": (_q.get("answer") or "").strip()})
        _clean = [_q for _q in _clean if _q["question"]]
        if not _clean:
            messagebox.showinfo("提示", "题目解析失败, 请重新出题")
            return

        def _norm(_t):
            _t = (_t or "").strip().lower()
            _t = re.split(r"[—–\-:：（(]", _t)[0]
            return re.sub(r"[^a-z0-9']", "", _t)

        def _letter(_t):
            _m = re.search(r"^[A-Da-d]\b|^[A-Da-d][\.、\):：\-—]", (_t or "").strip())
            return _m.group(0)[0].upper() if _m else ""

        _win = tk.Toplevel(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)
        _win.title("📝 在线答题 — 做完点「完成并批改」")
        _win.geometry("1000x820")
        _win.configure(bg=PALETTE["bg"])

        # 字号: 题目 25 号 (正文 22 + 3), 可 A-/A+ 调节
        _fs = [25]

        def _apply_fonts(_base):
            from tkinter import font as _tkfont

            def _walk(_w):
                for _ch in _w.winfo_children():
                    _d = getattr(_ch, "_fdelta", None)
                    if _d is not None:
                        try:
                            _ff = _tkfont.Font(font=_ch.cget("font"))
                            _ch.configure(font=(_ff.actual("family"), max(8, _base + _d),
                                                _ff.actual("weight")))
                        except Exception:
                            pass
                    _walk(_ch)

            _walk(_win)

        _head = tk.Frame(_win, bg=PALETTE["bg"]); _head.pack(fill=tk.X, padx=14, pady=(10, 2))
        _title = tk.Label(_head, text=f"📝 {grade_var.get()} · {type_var.get()} · {len(_clean)} 道 · 在线答题",
                          bg=PALETTE["bg"], font=("Microsoft YaHei", 18, "bold"),
                          fg=PALETTE["pink_dark"])
        _title.pack(side=tk.LEFT)

        _ctrl = tk.Frame(_head, bg=PALETTE["bg"]); _ctrl.pack(side=tk.RIGHT)
        tk.Label(_ctrl, text="🔤", bg=PALETTE["bg"],
                 font=("Microsoft YaHei", 15)).pack(side=tk.LEFT)
        _size_lbl = tk.Label(_ctrl, text=str(_fs[0]), bg=PALETTE["bg"], fg="#8B6914",
                             font=("Microsoft YaHei", 15, "bold"), width=3)
        _size_lbl.pack(side=tk.LEFT)

        def _bump(_delta):
            _fs[0] = max(12, min(36, _fs[0] + _delta))
            _size_lbl.config(text=str(_fs[0]))
            _apply_fonts(_fs[0])

        tk.Button(_ctrl, text="A-", font=("Microsoft YaHei", 14, "bold"), bg=PALETTE["white"],
                  fg=PALETTE["text_light"], relief="flat", padx=6, cursor="hand2",
                  command=lambda: _bump(-2)).pack(side=tk.LEFT, padx=2)
        tk.Button(_ctrl, text="A+", font=("Microsoft YaHei", 14, "bold"), bg=PALETTE["white"],
                  fg=PALETTE["text_light"], relief="flat", padx=6, cursor="hand2",
                  command=lambda: _bump(2)).pack(side=tk.LEFT)

        tk.Label(_win, text="选择题点选项, 填空题直接输入 → 全部做完点下方「完成并批改」",
                 bg=PALETTE["bg"], fg=PALETTE["text_light"],
                 font=PALETTE["small_font"]).pack(pady=(0, 6))

        _body = tk.Frame(_win, bg=PALETTE["bg"]); _body.pack(fill=tk.BOTH, expand=True, padx=10)
        _canvas = tk.Canvas(_body, bg=PALETTE["white"], highlightthickness=0)
        _vsb = ttk.Scrollbar(_body, orient="vertical", command=_canvas.yview)
        _holder = tk.Frame(_canvas, bg=PALETTE["white"])
        _holder.bind("<Configure>", lambda e: _canvas.configure(scrollregion=_canvas.bbox("all")))
        _canvas.create_window((0, 0), window=_holder, anchor="nw", width=820)
        _canvas.configure(yscrollcommand=_vsb.set)
        _canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        _vsb.pack(side=tk.RIGHT, fill=tk.Y)
        _canvas.bind_all("<MouseWheel>", lambda e: _canvas.yview_scroll(int(-e.delta / 60), "units"))
        _win.bind("<Destroy>", lambda e: (_canvas.unbind_all("<MouseWheel>")
                                          if str(e.widget) == str(_win) else None))

        _rows = []  # [(q, var, feedback_label)]
        for _i, _q in enumerate(_clean, 1):
            _card = tk.Frame(_holder, bg=PALETTE["white"]); _card.pack(fill=tk.X, padx=14, pady=8)
            _ql = tk.Label(_card, text=f"{_i}. {_q['question']}", bg=PALETTE["white"],
                           fg=PALETTE["text"], font=("Microsoft YaHei", _fs[0], "bold"),
                           wraplength=880, justify="left", anchor="w")
            _ql._fdelta = 0
            _ql.pack(anchor="w", fill=tk.X)
            _var = tk.StringVar(value="")
            if _q["options"]:
                for _j, _o in enumerate(_q["options"]):
                    _L = "ABCD"[_j] if _j < 4 else str(_j + 1)
                    _rb = tk.Radiobutton(_card, text=f"{_L}. {_o}", value=_L, variable=_var,
                                         bg=PALETTE["white"], fg=PALETTE["text"],
                                         anchor="w", justify="left", wraplength=860,
                                         font=("Microsoft YaHei", _fs[0] - 2),
                                         activebackground=PALETTE["white"],
                                         selectcolor=PALETTE["white"])
                    _rb._fdelta = -2
                    _rb.pack(anchor="w", padx=(28, 0))
            else:
                _en = tk.Entry(_card, textvariable=_var, width=40,
                               font=("Microsoft YaHei", _fs[0] - 2))
                _en._fdelta = -2
                _en.pack(anchor="w", padx=(28, 0), pady=3)
            _fb = tk.Label(_card, text="", bg=PALETTE["white"],
                           font=("Microsoft YaHei", _fs[0] - 2, "bold"), justify="left")
            _fb._fdelta = -2
            _fb.pack(anchor="w", padx=(28, 0))
            _rows.append((_q, _var, _fb))
        _apply_fonts(_fs[0])

        _summary = tk.Label(_win, text="", bg=PALETTE["bg"],
                            font=("Microsoft YaHei", 18, "bold"), fg=PALETTE["mint_dark"])
        _summary._fdelta = -1
        _summary.pack(pady=(6, 0))

        _btn_row = tk.Frame(_win, bg=PALETTE["bg"]); _btn_row.pack(fill=tk.X, pady=6)
        tk.Button(_btn_row, text="关闭", font=PALETTE["small_font"], bg=PALETTE["white"],
                  fg=PALETTE["text_light"], relief="flat", padx=14, pady=4,
                  cursor="hand2", command=_win.destroy).pack(side=tk.RIGHT, padx=20)

        _ai_box = scrolledtext.ScrolledText(_win, font=("Microsoft YaHei", _fs[0] - 2),
                                            bg=PALETTE["white"],
                                            fg=PALETTE["text"], relief="flat", wrap="word", height=8)
        _ai_box._fdelta = -2

        def _submit():
            _correct, _judged, _wrong = 0, 0, []
            _wrong_rows = []
            for _i, (_q, _var, _fb) in enumerate(_rows, 1):
                _stu = (_var.get() or "").strip()
                _ans = _q["answer"]
                if not _ans:
                    _fb.config(text="（该题未取到标准答案，未判分）", fg=PALETTE["text_light"])
                    continue
                if _q["options"]:
                    _L, _txt = _resolve_choice_answer(_ans, _q["options"])
                    if not _L:
                        _fb.config(text=f"（答案「{_ans}」无法对应选项，未判分）",
                                   fg=PALETTE["text_light"])
                        continue
                    _ok = _letter(_stu) == _L
                    _show = f"{_L}. {_txt}"
                else:
                    _ok = _norm(_stu) == _norm(_ans)
                    _show = re.split(r"[—–]", _ans)[0].strip() or _ans
                _judged += 1
                if _ok:
                    _correct += 1
                    _fb.config(text="✅ 正确", fg=PALETTE["mint_dark"])
                else:
                    _fb.config(text=f"❌ 正确答案: {_show}", fg="#C62828")
                    _wrong.append(f"{_i}. 题目: {_q['question']} | 孩子答: {_stu or '(未作答)'} | 正确答案: {_ans}")
                    _wrong_rows.append((f"{_i}. {_q['question']}", _stu or "(未作答)", _ans))

            # 👤 登录后自动存入错题本 / 考试记录
            try:
                from ui import tutor_account as _acct
                _acct.record_quiz(type_var.get() or "英语", len(_rows), _correct, _wrong_rows)
            except Exception:
                pass

            _total = len(_rows) * 5
            _score = _correct * 5
            _pct = int(_correct * 100 / max(_judged, 1))
            _level = ("优秀 ⭐⭐⭐⭐⭐" if _pct >= 90 else "良好 ⭐⭐⭐⭐" if _pct >= 75
                      else "及格 ⭐⭐⭐" if _pct >= 60 else "需努力 ⭐⭐")
            _summary.config(text=f"得分 {_score}/{_total} · 答对 {_correct}/{_judged} · 正确率 {_pct}% · {_level}")
            _submit_btn.config(state="disabled", text="✅ 已完成批改")
            _ai_box.pack(fill=tk.BOTH, padx=14, pady=(4, 10), before=_btn_row)

            if not _wrong:
                _ai_box.insert("1.0", "🎉 全对！太棒了，继续保持这个状态！")
                return
            _ensure_helpers()
            if not _HAS_AI:
                _ai_box.insert("1.0", "（AI 未配置，已完成自动批卷）")
                return
            _ai_box.insert("1.0", "🤖 AI 正在分析错因...")

            def _do():
                _txt = _CALL_DEEPSEEK(
                    system_prompt="你是上海小学英语名师, 讲解用小学生能懂的大白话, 温柔鼓励。",
                    user_prompt=f"""学生在线练习做错了以下题目, 请分析:

{chr(10).join(_wrong)}

请按格式输出:
1. 📋 逐题讲解: (每题错因 + 正确答案为什么对 + 记忆小窍门)
2. 🔍 错因分类: (时态/介词/词汇/句型, 各占几题)
3. 💡 下一步建议: 3 条具体可执行
4. 🌟 一句话鼓励孩子
""",
                    temperature=0.4, max_tokens=1800)

                def _back():
                    _ai_box.delete("1.0", "end")
                    _ai_box.insert("1.0", _txt or "（AI 分析失败，请重试）")
                _win.after(0, _back)

            threading.Thread(target=_do, daemon=True).start()

        _submit_btn = tk.Button(_btn_row, text="✅ 完成并批改", font=("Microsoft YaHei", 14, "bold"),
                                bg=PALETTE["mint_dark"], fg="white", relief="flat",
                                padx=24, pady=6, cursor="hand2", command=_submit)
        _submit_btn.pack(side=tk.LEFT, padx=20)


    # ═══════════════════════════════════════
    # 📷 拍照 OCR 输入
    # ═══════════════════════════════════════
    def _photo_ocr():
        from tkinter import filedialog
        paths = filedialog.askopenfilenames(
            title="📷 选择孩子答题的照片 (可多选)",
            filetypes=[("图片", "*.jpg *.jpeg *.png *.gif"), ("所有文件", "*.*")])
        if not paths:
            return
        if not _check_ai():
            return

        photo_btn.config(state="disabled", text="⏳ AI 看图中...")
        ans_txt.delete("1.0", "end")
        ans_txt.insert("1.0", f"📷 已选 {len(paths)} 张图片, AI 正在识别答题内容... (10-30秒)")

        def _do():
            from ui.exam_ai import call_deepseek_vision
            result = call_deepseek_vision(
                system_prompt="你是专业的 OCR 识别助手, 精准提取学生的英语答题内容。",
                user_prompt="请识别图片中所有英语练习题的学生作答。\n"
                            "按题目编号 1. 2. 3. ... 逐行列出答案。\n"
                            "如果题目中有选择题选项 (A/B/C/D), 直接写选项字母。\n"
                            "如果有书写模糊的字, 按最可能的识别出来。\n"
                            "只输出答案, 不要额外解释。",
                image_paths=list(paths),
                max_tokens=1500,
            )
            ans_txt.delete("1.0", "end")
            if result:
                ans_txt.insert("1.0", f"✅ AI 识别结果 (请核对后批改):\n{'='*40}\n\n{result}")
            else:
                ans_txt.insert("1.0", "❌ 识别失败, 请检查图片清晰度或网络")
            photo_btn.config(state="normal", text="📷 拍照OCR输入")

        threading.Thread(target=_do, daemon=True).start()

    # ═══════════════════════════════════════
    # ✅ AI 批改 (弹窗 + 可打印)
    # ═══════════════════════════════════════
    def _grade():
        if not _check_ai():
            return
        questions = state.get("questions")
        answers = ans_txt.get("1.0", "end").strip()
        if not questions:
            messagebox.showinfo("提示", "请先让 AI 出题")
            return
        if not answers or "AI 正在识别" in answers:
            messagebox.showinfo("提示", "请先输入或拍照上传孩子的答案")
            return

        grade_btn.config(state="disabled", text="⏳ 批改中...")
        threading.Thread(target=lambda: _do_grade(questions, answers), daemon=True).start()

    def _do_grade(questions, answers):
        result = _CALL_DEEPSEEK(
            system_prompt="你是上海小学英语名师, 批改温柔鼓励, 精准指出每个错因, 用小学生能懂的大白话。",
            user_prompt=f"""请批改以下小学生英语练习, 按指定格式输出。

📝 【AI 出的题目】:
{questions}

✍️ 【学生的答案】:
{answers}

请严格按以下格式输出 (不要额外内容):

##SCORE## 总分/满分 (例如 38/50)
##LEVEL## 等级 (优秀⭐⭐⭐⭐⭐ / 良好⭐⭐⭐⭐ / 及格⭐⭐⭐ / 需努力⭐⭐)

📋 逐题批改:
1. ✅/❌ 正确答案: ___  学生答案: ___  解析: (大白话讲错因)
2. ...

##ANALYSIS## 错因分类 (按类型统计):
  🔴 时态混淆: X题 (X%) — 具体表现: ...
  🟡 介词搭配: X题 (X%)
  🔵 词汇拼写: X题 (X%)
  🟢 句型结构: X题 (X%)

##SUGGESTION## 下一步学习建议 (3条):
  1. ...
  2. ...
  3. ...

##ENCOURAGE## 一句话鼓励孩子 (暖心, 小学生语气)
""",
            temperature=0.4, max_tokens=2500)
        # 回到主线程弹窗
        outer.after(0, lambda: _show_grade_popup(result))

    def _show_grade_popup(ai_text):
        grade_btn.config(state="normal", text="✅ AI 批改 (自动分析 + 可打印报告)")
        if not ai_text:
            messagebox.showerror("批改失败", "AI 返回为空, 请重试")
            return

        # ── 解析 AI 返回 ──
        score_m = re.search(r"##SCORE##\s*(\d+)/(\d+)", ai_text)
        level_m = re.search(r"##LEVEL##\s*(.+)", ai_text)
        analysis_m = re.search(r"##ANALYSIS##\s*(.+?)(?=##SUGGESTION##|$)", ai_text, re.DOTALL)
        sug_m = re.search(r"##SUGGESTION##\s*(.+?)(?=##ENCOURAGE##|$)", ai_text, re.DOTALL)
        enc_m = re.search(r"##ENCOURAGE##\s*(.+)", ai_text, re.DOTALL)

        score_str = score_m.group(1) + "/" + score_m.group(2) if score_m else "待评分"
        level_str = level_m.group(1).strip() if level_m else "—"
        correct_ratio = f"{int(score_m.group(1))/int(score_m.group(2))*100:.0f}%" if score_m and int(score_m.group(2)) > 0 else "—"

        # 弹窗
        win = tk.Toplevel(parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
        win.title("📊 AI 批改分析报告")
        win.geometry("820x620")
        win.configure(bg=PALETTE["bg"])

        # 顶部 - 分数卡
        header = tk.Frame(win, bg=PALETTE["lavender_dark"], height=70)
        header.pack(fill=tk.X)
        tk.Label(header, text="📊 AI 批改分析报告", bg=PALETTE["lavender_dark"],
                 fg="white", font=("Microsoft YaHei", 18, "bold")).pack(side=tk.LEFT, padx=16, pady=15)
        tk.Label(header, text=f"分数: {score_str}  ({correct_ratio})  等级: {level_str}",
                 bg=PALETTE["lavender_dark"], fg=PALETTE["yellow"] if "⭐" in level_str else "white",
                 font=("Microsoft YaHei", 14, "bold")).pack(side=tk.RIGHT, padx=20)

        # Notebook 分 Tab
        nb = ttk.Notebook(win); nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Tab 1: 完整批改
        t1 = tk.Frame(nb, bg=PALETTE["bg"]); nb.add(t1, text="   📋 完整批改   ")
        t1_txt = scrolledtext.ScrolledText(t1, bg=PALETTE["white"], fg=PALETTE["text"],
                                           font=PALETTE["body_font"], relief="flat", wrap="word",
                                           padx=14, pady=14)
        _reg_font(t1_txt, PALETTE["body_font"])
        t1_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        # 去掉 ##TAG## 显示
        display_text = re.sub(r"##[A-Z]+##", "", ai_text)
        t1_txt.insert("1.0", display_text.strip())

        # Tab 2: 错因分析
        t2 = tk.Frame(nb, bg=PALETTE["bg"]); nb.add(t2, text="   🔍 错因分析   ")
        t2_txt = scrolledtext.ScrolledText(t2, bg=PALETTE["white"], fg=PALETTE["text"],
                                           font=PALETTE["body_font"], relief="flat", wrap="word",
                                           padx=14, pady=14)
        _reg_font(t2_txt, PALETTE["body_font"])
        t2_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        t2_content = (analysis_m.group(1).strip() if analysis_m else "AI 未返回错因分析") + \
                     "\n\n" + (sug_m.group(1).strip() if sug_m else "")
        t2_txt.insert("1.0", t2_content.strip())

        # Tab 3: 鼓励
        t3 = tk.Frame(nb, bg=PALETTE["bg"]); nb.add(t3, text="   💖 鼓励   ")
        enc_frame = tk.Frame(t3, bg=PALETTE["bg"]); enc_frame.pack(fill=tk.BOTH, expand=True, pady=40)
        tk.Label(enc_frame, text="💖", bg=PALETTE["bg"],
                 font=("Arial", 80)).pack(pady=10)
        tk.Label(enc_frame, text=enc_m.group(1).strip() if enc_m else "继续加油!",
                 bg=PALETTE["bg"], fg=PALETTE["pink_dark"],
                 font=("Microsoft YaHei", 18, "bold"),
                 wraplength=500).pack(pady=10)

        # 底部按钮
        bottom = tk.Frame(win, bg=PALETTE["bg"]); bottom.pack(fill=tk.X, pady=10)
        tk.Button(bottom, text="📄 保存+打印报告", font=PALETTE["body_bold"],
                  bg=PALETTE["pink"], fg="white", relief="flat",
                  padx=20, pady=6, cursor="hand2",
                  command=lambda: _save_and_print_report(ai_text, score_str, level_str,
                                                        correct_ratio, win)).pack(side=tk.RIGHT, padx=10)
        tk.Button(bottom, text="关闭", font=PALETTE["body_bold"],
                  bg=PALETTE["white"], fg=PALETTE["text"], relief="flat",
                  padx=14, pady=6, cursor="hand2",
                  command=win.destroy).pack(side=tk.RIGHT, padx=4)

    def _save_and_print_report(ai_text, score_str, level_str, ratio, popup):
        """🆕 HTML 免费版批改报告 — Safari 打开 → Cmd+P, 零付费!"""
        grade, tp = grade_var.get(), type_var.get()
        out_dir = os.path.join(os.path.expanduser("~"), "Desktop", "AI英语批改")
        os.makedirs(out_dir, exist_ok=True)
        fname = f"批改_{grade}_{tp}_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
        path = os.path.join(out_dir, fname)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        clean_text = re.sub(r"##[A-Z]+##", "——", ai_text)

        # HTML 报告
        html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>AI批改报告 {grade} {tp}</title>
<style>
@page {{ size: A4; margin: 2cm; }}
body {{
  font-family: "PingFang SC", "微软雅黑", sans-serif;
  max-width: 21cm; margin: 0 auto; padding: 0.5cm;
  font-size: 13px; line-height: 1.8; color: #222;
}}
.print-btn {{
  position: fixed; top: 12px; right: 12px;
  background: #ff6b6b; color: white; padding: 8px 16px;
  border: none; border-radius: 20px; cursor: pointer; font-size: 12pt;
  box-shadow: 0 2px 8px rgba(0,0,0,.2);
}}
.banner {{
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  color: white; padding: 20px 24px; border-radius: 12px; margin-bottom: 16px;
  box-shadow: 0 4px 12px rgba(102,126,234,.3);
}}
.banner h1 {{ margin: 0 0 4px 0; font-size: 22pt; }}
.banner .sub {{ font-size: 11pt; opacity: .85; }}
.score-card {{
  display: flex; gap: 16px; margin-bottom: 16px;
}}
.score-box {{
  flex: 1; padding: 16px; border-radius: 10px; text-align: center;
  background: #f8f9fa; border: 1px solid #e9ecef;
}}
.score-box.num {{ font-size: 24pt; font-weight: bold; color: #e65100; }}
.score-box.lbl {{ font-size: 10pt; color: #888; margin-top: 2px; }}
.level-box {{ background: linear-gradient(135deg, #ffecd2 0%, #fcb69f 100%); }}
.level-box.num {{ font-size: 20pt; }}
.content {{
  background: #fff; padding: 16px 20px; border-radius: 10px;
  border: 1px solid #e9ecef; white-space: pre-wrap; font-size: 12pt;
}}
.content .section {{
  font-weight: bold; font-size: 13pt; color: #1a5276; margin-top: 14px;
  padding-bottom: 4px; border-bottom: 2px dashed #e0e0e0;
}}
.content .item {{ padding: 3px 0; }}
@media print {{ .no-print {{ display: none; }} body {{ padding: 0; }} }}
</style></head>
<body>
<button class="print-btn no-print" onclick="window.print()">🖨️ Cmd+P 打印</button>

<div class="banner">
  <h1>📊 AI 批改分析报告</h1>
  <div class="sub">{grade} · {tp} · {now_str}</div>
</div>

<div class="score-card">
  <div class="score-box">
    <div class="num">{score_str}</div>
    <div class="lbl">💯 分数</div>
  </div>
  <div class="score-box">
    <div class="num">{ratio}</div>
    <div class="lbl">📊 正确率</div>
  </div>
  <div class="score-box level-box">
    <div class="num">{level_str}</div>
    <div class="lbl">⭐ 等级</div>
  </div>
</div>

<div class="content">{clean_text}</div>
</body></html>"""

        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        subprocess.Popen(["open", path])
        if messagebox.askyesno("✅ 报告已生成 (免费版)",
                               f"📄 HTML 报告已用浏览器打开 → Cmd+P 免费打印\n\n📍 文件:\n{path}\n\n是否关闭弹窗?"):
            popup.destroy()

    # 绑定按钮
    gen_btn.config(command=_gen)
    word_btn.config(command=_gen_word)
    print_btn.config(command=_print_exam)
    photo_btn.config(command=_photo_ocr)
    clear_btn.config(command=_clear_ans)
    online_btn.config(command=_open_online_quiz)
    grade_btn.config(command=_grade)


# ═══════════════════════════════════════════════
# 🚀 入口: 在 parent Frame 里构建完整英语实验室
# ═══════════════════════════════════════════════
def build_english_lab(parent):
    """构建英语实验室 — 包含 5 个子 Tab 的完整英语学习界面"""
    # 首次调用时延迟初始化 tutor_helper 依赖 (避免循环导入)
    _ensure_helpers()

    # 顶部标题栏
    header = tk.Frame(parent, bg=PALETTE["lavender_dark"], height=44)
    header.pack(fill=tk.X)
    tk.Label(header, text="🔤 英语实验室 · 单词 / 语法 / 词汇 / AI 讲解",
             bg=PALETTE["lavender_dark"], fg="white",
             font=("Microsoft YaHei", 16, "bold")).pack(pady=8)

    # 子 Notebook
    sub_nb = ttk.Notebook(parent)
    sub_nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    t1 = tk.Frame(sub_nb, bg=PALETTE["bg"]); sub_nb.add(t1, text="   📖 单词词库   ")
    build_word_tab(t1)

    t2 = tk.Frame(sub_nb, bg=PALETTE["bg"]); sub_nb.add(t2, text="   📐 语法专题   ")
    build_grammar_tab(t2)

    t3 = tk.Frame(sub_nb, bg=PALETTE["bg"]); sub_nb.add(t3, text="   🎮 词汇闪卡   ")
    build_flashcard_tab(t3)

    t4 = tk.Frame(sub_nb, bg=PALETTE["bg"]); sub_nb.add(t4, text="   ✍️ AI 综合练习   ")
    build_ai_practice_tab(t4)

    t5 = tk.Frame(sub_nb, bg=PALETTE["bg"]); sub_nb.add(t5, text="   📚 英语总览   ")
    _build_overview_tab(t5)


def _build_overview_tab(parent):
    """Tab 5: 英语总览 — 原 ENGLISH_KNOWLEDGE 知识点 + AI 讲解"""
    # 延迟导入避免循环依赖 (tutor_helper L33 导入本模块时 ENGLISH_KNOWLEDGE 还未定义)
    from ui.tutor_helper import ENGLISH_KNOWLEDGE
    body = tk.Frame(parent, bg=PALETTE["bg"]); body.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

    btn_frame = tk.Frame(body, bg=PALETTE["bg"]); btn_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
    txt = scrolledtext.ScrolledText(body, font=PALETTE["body_font"],
                                    bg=PALETTE["white"], fg=PALETTE["text"],
                                    relief="flat", bd=0, wrap="word",
                                    padx=14, pady=14)
    _reg_font(txt, PALETTE["body_font"])
    txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    current_key = {"key": None}

    def _show(k):
        current_key["key"] = k
        txt.delete("1.0", "end")
        txt.insert("1.0", ENGLISH_KNOWLEDGE[k].strip())

    def _ai_explain():
        k = current_key["key"]
        if not k or not HAS_AI:
            return
        orig = ENGLISH_KNOWLEDGE[k][:2000]
        prompt = f"请给小学生用大白话讲解这个英语学习主题, 提炼出最关键的3-5个要点, 并给出具体例子: \n\n【主题】{k}\n\n【内容概要】\n{orig}"
        txt.delete("1.0", "end")
        txt.insert("1.0", f"⏳ AI 正在讲解「{k}」... (5-10秒)")

        def _do():
            result = call_deepseek(
                system_prompt="你是上海小学英语老师, 用小学生听得懂的大白话讲解, 多用比喻和简单例子。",
                user_prompt=prompt, temperature=0.5, max_tokens=1500,
            )
            txt.delete("1.0", "end")
            if result:
                txt.insert("1.0", f"🤖 AI 讲解 · {k}\n{'='*50}\n\n{result}")
            else:
                txt.insert("1.0", "❌ AI 调用失败")
        threading.Thread(target=_do, daemon=True).start()

    # 主题按钮
    for i, key in enumerate(ENGLISH_KNOWLEDGE.keys()):
        def _mk_btn(k=key):
            def _on_click():
                _show(k)
            return _on_click
        b = tk.Button(btn_frame, text=key, command=_mk_btn(),
                      font=PALETTE["body_font"], bg=PALETTE["lavender"], fg=PALETTE["text"],
                      relief="flat", anchor="w", padx=10, pady=5, cursor="hand2", width=18)
        b.pack(anchor="w", pady=3)

    # AI 按钮组 (在按钮下方)
    ai_bar = tk.Frame(btn_frame, bg=PALETTE["bg"]); ai_bar.pack(pady=10, fill=tk.X)
    ai_btn = tk.Button(ai_bar, text="🤖 AI 讲解这个主题", command=_ai_explain,
                       font=PALETTE["body_bold"], bg=PALETTE["pink"], fg=PALETTE["pink_dark"],
                       relief="flat", padx=8, pady=5, cursor="hand2", width=18)
    ai_btn.pack(fill=tk.X)

    _show(list(ENGLISH_KNOWLEDGE.keys())[0])
