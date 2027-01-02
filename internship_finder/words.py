"""The words on the web page, in English and Chinese.

The rest of the program speaks English: labels, notes and the reasons for a score are part of the CSV, and other modules
compare them. Only the page is translated, here, from the finished text.
"""

import re

from . import jd
from .readers import BLOCKED, CLOSED, SKIPPED, UNREADABLE

TEXT = {
    "en": {
        "lang": "en", "name": "Internship Chart", "headline": "Today’s top {n} internships",
        "lead": "Picked from {all} open roles and ranked by how well they fit you.",
        "lead_new": " {new} of them are new today.", "updated": "Updated {month}/{day}, {time}",
        "short": "Claude couldn’t finish today, so {n} roles have no introduction yet.",
        "all": "All", "fresh": "New", "soon": "Closing soon", "clear": "No restrictions", "off": "Removed",
        "guess": "Posting not read, so the score is a guess",
        "unread": "{n} more whose posting couldn’t be read",
        "unread_note": "Their score is a guess from the title and the company, so they have no place on the chart. "
                       "Open the posting before you decide.",
        "unread_one": "Posting not read", "guessed": "{n} points at a guess",
        "chart": "All other companies", "comma": ", ",
        "watch": "{n} roles at the companies you watch",
        "watch_note": "Everything there that you can still apply to, however long ago it was posted.",
        "watch_unread": "Programs can’t read these postings. Open one to see what it asks for.",
        "watch_low": "{n} more that suit you less",
        "watch_sites": "Checked on their own sites: {names}.",
        "watch_lists": "Only from public lists, which can miss some: {names}.",
        "watch_none": "Nothing for you right now: {names}.",
        "watch_late": "{company}’s own site couldn’t be read in full today. What is missing comes from {day}.",
        "watch_failed": "{company}’s own site couldn’t be read in full today, so some roles may be missing.",
        "none": "Nothing here today.", "details": "Details", "apply": "Apply", "apply_long": "Go to the application",
        "original": "Read the posting", "copy": "Copy as a row", "copied": "Copied", "not_copied": "Couldn’t copy",
        "remove": "Remove from chart", "restore": "Put back", "close": "Close", "previous": "Previous", "next": "Next",
        "new": "New", "up": "Up {n} since last time", "down": "Down {n} since last time", "young": "First/second-years",
        "rank": "No. {n}", "points": "{n} points",
        "place": "Location", "pay": "Pay", "dates": "Dates", "posted": "Posted", "closes": "Apply by",
        "h1b": "H-1B approvals",
        "fit": "Match, by Claude", "there": "Your applications there", "sent": "{n} sent there",
        "sent_alike": "{n} sent there, one of them like this", "alike": "You applied to a role like this, with another job "
        "number",
        "noted": "In your notes", "unknown": "Not stated",
        "date": "{month}/{day}", "days_left": "{n} days left", "today": "today", "more": " and {n} more",
        "care": "Check before you apply", "about": "About the job", "tasks": "What you would do",
        "needs": "What they ask for",
        "wishes": "Nice to have", "strengths": "What you have", "gaps": "What you lack", "form": "The form",
        "why": "How the score adds up", "rest": "smaller parts", "found_by_ai": "found by Claude",
        "disputed": "Claude found no such rule in the posting",
        "elsewhere": "{count} of {read} other postings there: {rule}",
        "by_claude": "Claude wrote this introduction from the posting. The posting itself is what counts.",
        "from_posting": "From the posting", "takes_opt": "Takes students on CPT/OPT",
        "no_grad": "The graduation date doesn’t fit",
        "left_out": "{n} roles left out because you can’t take them",
        "left_out_note": "Each one says so in its own posting. If a reason looks wrong, open the posting.",
    },
    "zh": {
        "lang": "zh-CN", "name": "实习榜", "headline": "今天最值得投的 {n} 个实习",
        "lead": "从 {all} 个还在招的岗位里排出来的，越靠前越适合你。", "lead_new": "今天新上榜 {new} 个。",
        "updated": "{month} 月 {day} 日 {time} 更新",
        "short": "这次 Claude 没能读完，还有 {n} 个岗位暂时没有介绍，下次会补上。",
        "all": "全部", "fresh": "新上榜", "soon": "快截止", "clear": "没有限制", "off": "已移走",
        "guess": "没读到原文，分数是估的",
        "unread": "还有 {n} 个没读到原文",
        "unread_note": "分数只是按职位名和公司估的，所以不排名次。先点开原文看一眼，再决定投不投。",
        "unread_one": "没读到原文", "guessed": "估 {n} 分",
        "chart": "其他公司", "comma": "、",
        "watch": "大厂里你能投的 {n} 个",
        "watch_note": "只要还在招、你又没投过，就都在这里，不管发布了多久。",
        "watch_unread": "这家的岗位页程序读不了，先点开看一眼要求再投。",
        "watch_low": "另外 {n} 个不太对口",
        "watch_sites": "今天查了官网的：{names}。",
        "watch_lists": "官网查不了、只能靠网上名单的：{names}，可能有漏。",
        "watch_none": "现在没有你能投的：{names}。",
        "watch_late": "{company} 官网今天没查全，缺的用了 {day} 的结果。",
        "watch_failed": "{company} 官网今天没查全，可能有漏。",
        "none": "今天这里没有岗位。", "details": "详情", "apply": "申请", "apply_long": "去申请",
        "original": "看原网页", "copy": "复制到表格", "copied": "已复制", "not_copied": "没复制成",
        "remove": "从榜上移走", "restore": "放回榜上", "close": "关闭", "previous": "上一个", "next": "下一个",
        "new": "新", "up": "比上次升了 {n} 名", "down": "比上次降了 {n} 名", "young": "低年级可投",
        "rank": "第 {n} 名", "points": "{n} 分",
        "place": "地点", "pay": "薪资", "dates": "时间", "posted": "发布", "closes": "截止", "h1b": "H-1B 批准数",
        "fit": "Claude 匹配分", "there": "这家你投过", "sent": "这家投过 {n} 个",
        "sent_alike": "这家投过 {n} 个，有一个类似的", "alike": "你投过一个类似的，但职位编号不同", "noted": "笔记里提过", "unknown": "没写",
        "date": "{month} 月 {day} 日", "days_left": "还剩 {n} 天", "today": "今天", "more": " 等 {n} 处",
        "care": "投之前先确认", "about": "这个岗位", "tasks": "你会做什么", "needs": "他们要什么", "wishes": "有就更好",
        "strengths": "你已经有的", "gaps": "你还缺的", "form": "申请表", "why": "分数怎么来的", "rest": "其他小项",
        "found_by_ai": "Claude 读出来的", "disputed": "Claude 在原文里没找到这条限制",
        "elsewhere": "这家另外 {read} 个岗位里有 {count} 个：{rule}",
        "by_claude": "介绍是 Claude 根据岗位原文写的，以原网页为准。", "from_posting": "原文摘录",
        "takes_opt": "收用 CPT/OPT 的学生", "no_grad": "毕业时间对不上",
        "left_out": "投不了的 {n} 个，没有放进榜单",
        "left_out_note": "每个都是它自己的原文里写明的。觉得理由不对，就点开原文看。",
    },
}

LABELS = {
    jd.VISA: "不收需要签证的学生", jd.CITIZEN: "要公民身份或安全许可", jd.US_PERSON: "只收公民、绿卡这类身份（出口管制）",
    jd.GRADUATE: "只收研究生", jd.NO_SPONSOR: "不给 sponsor", jd.EXPORT: "可能涉及出口管制", jd.CLASS_YEAR: "对年级有要求",
    jd.PART_TIME: "兼职或在学期中", jd.SEASON: "不在暑期", jd.GRADUATE_FIRST: "优先要研究生", jd.LONG: "比一个暑假长",
    jd.LOCAL: "要本来就住在附近", jd.CAR: "要有车或驾照", jd.RESIDENT: "要长期住在美国",
    jd.COUNTS_OPT: "把 CPT/OPT 也算作要 sponsor", jd.ASKS_STATUS: "会问你是不是公民或绿卡", jd.NOT_YOUR_YEAR: "不收你这个年级",
    jd.JUNIOR_NOW: "要现在就是大三或大四", jd.OTHER_SCHOOL: "只招别的学校的在校生",
    jd.LATER_SUMMER: "招的是更晚一年的暑假", jd.TOO_FAR: "只收已经住在当地的人",
    jd.GRADUATION: "毕业时间对不上", jd.NO_PAY: "没有工资", jd.NOT_OPEN: "已经停止招人",
    jd.GONE: "已经下架", jd.TOO_LATE: "已经过了截止日",
}
ENGLISH_LABELS = {jd.VISA: "Turns away visa holders", jd.CITIZEN: "Needs citizenship or a clearance",
                  jd.US_PERSON: "U.S. persons only (export control)"}
STATUS = {
    "en": {CLOSED: "The posting is gone.", BLOCKED: "The site only opens in a browser, so the posting wasn’t read. The "
           "score is a guess from the title and the company.",
           SKIPPED: "The site didn’t answer this time, so the posting wasn’t read. The score is a guess from the title and "
                    "the company.",
           UNREADABLE: "The posting couldn’t be read. The score is a guess from the title and the company."},
    "zh": {CLOSED: "这个岗位已经下架了。", BLOCKED: "这个网站只让浏览器打开，程序没读到正文。分数是按职位名和公司估的，点开原网页看。",
           SKIPPED: "这次网站没有回应，程序没读到正文。分数是按职位名和公司估的，下次会再读。",
           UNREADABLE: "程序读不到这个岗位的正文。分数是按职位名和公司估的，点开原网页看。"},
}
_LABEL = "(" + "|".join(sorted(map(re.escape, LABELS), key=len, reverse=True)) + ")"
# The reasons of score.py and the notes of forms.py: pattern -> Chinese. \1 in the replacement is the first group.
PHRASES = [(re.compile(pattern), chinese) for pattern, chinese in (
    (r"software job", "软件岗"), (r"software work, by its description", "原文写的是软件工作"), (r"technical role", "技术岗"),
    (r"loosely technical", "和技术沾边"), (r"title doesn't say what the job is", "看职位名不知道做什么"), (r"hardware side", "偏硬件"),
    (r"program for first/second-years", "专门给低年级的项目"), (r"open to first/second-years", "低年级可投"),
    (r"wanted role: (.*)", r"你想做的方向：\1"), (r"skills (\d+)/(\d+): none", r"要的 \2 项技能你都没有"),
    (r"skills (\d+)/(\d+): (.*)", r"要的 \2 项技能你有 \1 项：\3"), (r"skills not known", "没写要什么技能，按平均算"),
    (r"AI: fit (\d+)/10", r"Claude 匹配分 \1/10"), (r"posting is gone", "岗位已经下架"),
    (r"no sponsorship, but takes CPT/OPT", "不给 sponsor，但收 CPT/OPT"), (r"takes CPT/OPT", "收 CPT/OPT"),
    (r"form doesn't ask about sponsorship", "申请表不问 sponsor"),
    (r"graduation year doesn't fit", "毕业时间对不上"), (r"graduation year fits", "毕业时间对得上"),
    (r"(\d+) of (\d+) postings there are closed to F-1", r"这家 \2 个岗位里有 \1 个不收 F-1"),
    (r"defense/government work", "国防或政府相关"), (r"list says it sponsors", "清单上写着给 sponsor"),
    (r"list says no sponsorship", "清单上写着不给 sponsor"), (r"H-1B approvals (\d+)", r"H-1B 批准过 \1 份"),
    (r"a list says (.*)", r"清单上写的是 \1"), (r"season not stated", "没写是哪个季节"), (r"location unclear", "没写清楚地点"),
    (r"(\$\d+)/hr", r"时薪 \1"), (r"new", "刚发布不久"), (r"closed on (.*)", r"\1 已经截止"),
    (r"closes in (\d+) days", r"还有 \1 天截止"), (r"same posting as (.*)", r"和 \1 的是同一份岗位"),
    (r"asks about sponsorship", "会问要不要 sponsor"), (r"no sponsorship question", "不问 sponsor"),
    (r"(\d+) answers? to write", r"要写 \1 道问答题"), (r"asks for your GPA", "要填 GPA"),
    (r"needs a cover letter", "要交 cover letter"), (r"needs a transcript", "要交成绩单"), (r"needs a video", "要录视频"),
    (r"⚠ has a line meant for AI tools, so answer it yourself: (.*)", r"里面有一句写给 AI 看的话，要自己填：\1"),
    (r"⚠ about using AI: (.*)", r"对用 AI 有要求：\1"), (r"asks: (.*)", r"会问：\1"),
    (r"⚠ (\d+) of (\d+) other postings there: (.*)", r"这家另外 \2 个岗位里有 \1 个：\3"),
)]
_UNITS = {"en": {"hr": "/hr", "wk": "/week", "mo": "/month", "yr": "/year"},
          "zh": {"hr": "/小时", "wk": "/周", "mo": "/月", "yr": "/年"}}
_PER = r"(?:p?/ ?|per |an? )(?:hour|hr|h|week|wk|month|mo|year|yr|annual|annum)\b\.?"
_PAY = re.compile(rf"\$ ?(?P<low>\d[\d,.]*k?)(?: ?USD)?(?: ?{_PER})?"
                  rf"(?: ?(?:-|–|—|\bto\b) ?\$? ?(?P<high>\d[\d,.]*k?))?", re.I)
_UNIT = re.compile(r"(?:p?/ ?|per |an? )(hour|hr|h|week|wk|month|mo|year|yr|annual|annum)\b"
                   r"|\b(hourly|weekly|monthly|yearly|annual(?:ly)?)\b", re.I)


def _amount(text):
    """ "87360" -> "87,360", "18.00" -> "18" """
    text = re.sub(r"[.,]+$|\.0+(?=k?$)", "", text or "")
    return re.sub(r"(?<=\d)(?=(\d{3})+(?!\d))", ",", text) if re.fullmatch(r"\d+", text) else text


class Words:
    def __init__(self, language="en"):
        self.language, self.text = language, TEXT[language]

    def __call__(self, name, **values):
        return self.text[name].format(**values)

    def label(self, label):
        """A flag of jd.py."""
        if self.language == "zh":
            return LABELS.get(label, label)
        return ENGLISH_LABELS.get(label, label[:1].upper() + label[1:])

    def status(self, status):
        return STATUS[self.language][status]

    def phrase(self, text):
        """One reason for the score, or one note about the form."""
        if self.language == "en":
            return text
        for pattern, chinese in PHRASES:
            if match := pattern.fullmatch(text):
                return match.expand(chinese)
        # "class year: rising junior", "other postings there: no visa holders", "the form asks if you are ..."
        if match := re.fullmatch(rf"(the form |other postings there: )?{_LABEL}(?:: (.*))?", text, re.S):
            start = {"the form ": "申请表", "other postings there: ": "这家其他岗位："}.get(match[1], "")
            return start + LABELS[match[2]] + (f"：{match[3]}" if match[3] else "")
        if match := re.fullmatch(r"not summer: (.*)", text, re.S):
            return f"不在暑期：{match[1]}"
        return text

    def quote(self, text):
        """The words a flag is based on. Those stay in the language of the posting."""
        return text.replace("the form says: ", "申请表写着：", 1) if self.language == "zh" else text

    def day(self, day):
        return self("date", month=day.month, day=day.day)

    def pay(self, text):
        """The lists and the postings write pay in many ways: "$18–\u2060$35/hr", "$87360/annual", "22 USD/hr", "The hourly
        range is $18.00 - $35.00." If the text has a single amount or range, only that is left."""
        text = re.sub(r"[\u2060\u200b]", "", text).strip()
        text = re.sub(r"^(\d[\d.,]*) ?USD\b", r"$\1", text)
        found = list(_PAY.finditer(text))
        if len(found) != 1:
            return text
        low, high = (_amount(found[0][name]) for name in ("low", "high"))
        if low == "0":  # "$0.00 - $0.00 Per Hour": a field that nobody filled in
            return ""
        per = ""
        if unit := _UNIT.search(text):
            letter = (unit[1] or unit[2])[0].lower()
            per = _UNITS[self.language][{"h": "hr", "w": "wk", "m": "mo"}.get(letter, "yr")]
        return f"${low}" + (f"–{high}" if high and high != low else "") + per

    def places(self, text, limit=2):
        """places.shown() gives "Austin, TX; Remote; +3 more"."""
        names = [name for name in text.split("; ") if name]
        rest = sum(int(name[1:-5]) for name in names if re.fullmatch(r"\+\d+ more", name))
        names = [name for name in names if not re.fullmatch(r"\+\d+ more", name)]
        total, comma = len(names) + rest, "、" if self.language == "zh" else "; "
        ending = "" if total <= limit else self("more", n=total if self.language == "zh" else total - limit)
        return comma.join(names[:limit]) + ending
