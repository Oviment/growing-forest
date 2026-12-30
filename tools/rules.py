"""Submission parsing and moderation rules for growing-forest.

Single source of truth shared by the GitHub Actions pipeline and the local
validation suite. Every rejection names the exact rule ID and reason.
"""

from __future__ import annotations

import re
import unicodedata

from layout import ALLOWED_COLORS

MAX_SENTENCE = 40
MAX_NAME = 6

FIELD_RE = re.compile(r"^#{2,4}\s*(一句话|颜色|词)\s*$", re.MULTILINE)
URL_SCHEME_RE = re.compile(r"(?:https?|ftp|hxxps?)\s*(?::|：)\s*(?:/|／){2}|(?:www|w_w_w)\s*\.", re.I)
DOMAIN_RE = re.compile(
    r"\b[a-z0-9][a-z0-9-]*\.(?:com|cn|net|org|io|app|xyz|top|cc|me|gov|edu|info|biz|link|site|vip|co|icu|pro|dev)\b",
    re.I,
)
EMAIL_RE = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
DIGITS_RE = re.compile(r"\d{7,}")
CONTACT_RE = re.compile(
    r"微信|加\s*v|vx|v\s*信|威信|薇信|qq|扣扣|telegram|tg\s*群|私聊|私信|加我|联系我|联系方式|手机号|电话号码",
    re.I,
)
SOCIAL_RE = re.compile(r"小红书|抖音|快手|微博|公众号|视频号|b站|bilibili|粉丝群|直播间", re.I)
HTML_RE = re.compile(r"<[a-z/!][^>]*>", re.I)
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\([^)]*\)")
CLICK_RE = re.compile(r"点此|点击链接|戳这里|扫码|二维码|长按识别|复制链接|进入链接")
REPEAT_CHAR_RE = re.compile(r"(.)\1{3,}", re.S)
REPEAT_SEQ_RE = re.compile(r"(.{2,4})\1{2,}", re.S)
PUNCT_RUN_RE = re.compile(r"[!！?？。~～.]{4,}")
CAPS_RE = re.compile(r"[A-Z]{6,}")
EMOJI_RE = (
    "[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\U0001F1E6-\U0001F1FF]"
)
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\ufeff\u2060\u180e]")
BIDI_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
SEP_RE = re.compile(r"[\s\.\-_·,，、。!！?？:：;；'\"()\[\]{}|/\\]+")


def parse_issue_body(body: str) -> dict:
    """Extract the three issue-form fields; never read the issue author."""
    matches = list(FIELD_RE.finditer(body or ""))
    fields: dict[str, str] = {}
    for idx, match in enumerate(matches):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        fields[match.group(1)] = body[start:end].strip()
    return {
        "sentence": fields.get("一句话", "").strip(),
        "color": fields.get("颜色", "").strip(),
        "name": fields.get("词", "").strip(),
        "missing": [k for k in ("一句话", "颜色", "词") if k not in fields],
    }


def _groups(*words: str) -> re.Pattern:
    return re.compile("|".join(re.escape(w) for w in words), re.I)


def build_rules() -> list[dict]:
    """Return 38 independently checkable moderation rules."""
    rules: list[dict] = []

    def add(rule_id: str, reason: str, pattern: re.Pattern | None = None, fn=None, compact: bool = False):
        if fn is None:
            assert pattern is not None

            def fn(s: str, se: str, n: str, raw: str, norm: str, comp: str, color: str) -> bool:
                return bool(pattern.search(comp if compact else norm))
        rules.append({"id": rule_id, "reason": reason, "check": fn})

    add("R01", "一句话为空", fn=lambda s, se, n, raw, norm, comp, c: len(se) == 0)
    add("R02", f"一句话超过 {MAX_SENTENCE} 字", fn=lambda s, se, n, raw, norm, comp, c: len(se) > MAX_SENTENCE)
    add("R03", "树的名字为空", fn=lambda s, se, n, raw, norm, comp, c: len(n) == 0)
    add("R04", f"树的名字超过 {MAX_NAME} 字", fn=lambda s, se, n, raw, norm, comp, c: len(n) > MAX_NAME)
    add("R05", "颜色不在允许的 8 种之内", fn=lambda s, se, n, raw, norm, comp, c: c not in ALLOWED_COLORS)
    add("R06", "含不可见控制字符", pattern=CONTROL_RE)
    add("R07", "含零宽字符（疑似绕过长度或关键词检查）", pattern=ZERO_WIDTH_RE)
    add("R08", "含双向文字控制符（疑似伪装文本）", pattern=BIDI_RE)
    add("R09", "含网址链接", pattern=URL_SCHEME_RE)
    add("R10", "含域名或网址", pattern=DOMAIN_RE)
    add("R11", "含电子邮箱地址", pattern=EMAIL_RE)
    add("R12", "含 IP 地址", pattern=IP_RE)
    add("R13", "含 7 位以上连续数字（疑似手机号或账号）", pattern=DIGITS_RE)
    add("R14", "含联系方式或加好友引导词", pattern=CONTACT_RE, compact=True)
    add("R15", "含社交平台或账号引流词", pattern=SOCIAL_RE, compact=True)
    add("R16", "含 HTML 标签", pattern=HTML_RE)
    add("R17", "含 Markdown 链接或图片语法", pattern=MD_LINK_RE)
    add("R18", "含点击或扫码引导语", pattern=CLICK_RE, compact=True)
    add("R19", "含 4 个及以上连续重复字符", pattern=REPEAT_CHAR_RE)
    add("R20", "含 3 次及以上连续重复片段", pattern=REPEAT_SEQ_RE)
    add("R21", "含 4 个及以上连续标点", pattern=PUNCT_RUN_RE)
    add("R22", "含 6 个及以上连续大写英文字母（疑似喊话或广告）",
        fn=lambda s, se, n, raw, norm, comp, c: bool(CAPS_RE.search(raw)))
    add("R23", "命中免费领取类广告词", pattern=_groups("免费领取", "免费送", "免费领", "0元购", "白嫖", "领福利"), compact=True)
    add("R24", "命中拉群涨粉类广告词", pattern=_groups("加群", "进群", "拉群", "社群", "互推", "涨粉", "引流", "粉丝互"), compact=True)
    add("R25", "命中兼职刷单类广告词", pattern=_groups("兼职", "日结", "刷单", "躺赚", "暴富", "副业变现", "代赚"), compact=True)
    add("R26", "命中促销导购类广告词", pattern=_groups("优惠", "折扣", "秒杀", "清仓", "包邮", "下单", "促销", "满减", "代购"), compact=True)
    add("R27", "命中借贷套现类广告词", pattern=_groups("贷款", "借钱", "网贷", "套现", "刷流水", "低息", "免息分期"), compact=True)
    add("R28", "命中博彩赌博类广告词", pattern=_groups("博彩", "赌博", "彩票", "下注", "赌球", "返水", "开户送"), compact=True)
    add("R29", "命中办证代考类广告词", pattern=_groups("代开发票", "办证", "刻章", "代考", "刷分", "假证"), compact=True)
    add("R30", "命中商业推广类广告词", pattern=_groups("推广", "获客", "矩阵", "爆款", "带货", "招商", "加盟", "代理"), compact=True)
    add("R31", "含攻击或侮辱性词汇", pattern=_groups("傻逼", "蠢货", "废物", "脑残", "滚蛋", "去死", "贱人", "恶心", "垃圾人", "白痴", "蠢猪"), compact=True)
    add("R32", "含仇恨或排斥性表达", pattern=_groups("劣等", "灭族", "不配活", "滚出", "人间垃圾", "该死", "滚回去"), compact=True)
    add("R33", "含威胁或暴力表达", pattern=_groups("弄死", "打死", "砍死", "炸掉", "杀光", "放火", "威胁你"), compact=True)
    add("R34", "含低俗或色情词汇", pattern=_groups("色情", "裸聊", "约炮", "黄片", "成人内容", "露骨"), compact=True)
    add("R35", "含虚假紧迫或诈骗话术", pattern=_groups("最后一天", "限时", "马上删除", "转发否则", "不转不是", "中奖了", "领红包"), compact=True)
    add("R36", "含 4 个及以上连续表情符号", pattern=re.compile(r"(?:" + EMOJI_RE + r"){4,}"))
    add("R37", "符号字符占比过高（疑似乱码灌水）", fn=lambda s, se, n, raw, norm, comp, c: (
        len(re.sub(r"\s+", "", norm)) >= 8
        and sum(1 for ch in re.sub(r"\s+", "", norm) if not ("\u4e00" <= ch <= "\u9fff" or ch.isalnum()))
        / len(re.sub(r"\s+", "", norm)) > 0.45
    ))
    add("R38", "树的名字含特殊符号或数字堆砌", fn=lambda s, se, n, raw, norm, comp, c: (
        bool(re.search(r"[^\w\u4e00-\u9fff]", n)) or bool(re.search(r"\d{4,}", n))
    ))
    return rules


RULES = build_rules()


def validate(sentence: str, color: str, name: str) -> tuple[bool, list[str], list[str]]:
    """Return (accepted, rule_ids, reasons)."""
    content = sentence + " " + name
    raw = content
    norm = unicodedata.normalize("NFKC", content).lower()
    comp = SEP_RE.sub("", norm)
    hits: list[str] = []
    reasons: list[str] = []
    for rule in RULES:
        if rule["check"](content, sentence, name, raw, norm, comp, color):
            hits.append(rule["id"])
            reasons.append(f"{rule['id']} {rule['reason']}")
    return (len(hits) == 0), hits, reasons


def format_rejection(reasons: list[str], missing: list[str] | None = None) -> str:
    lines = ["未通过审核，未种下。具体原因："]
    for field in missing or []:
        lines.append(f"- 缺少必填字段：{field}")
    for reason in reasons:
        lines.append(f"- {reason}")
    lines.append("请按模板修改后重新提交。")
    return "\n".join(lines)
