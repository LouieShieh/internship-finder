# internship-finder

A command-line tool that merges public internship lists into one ranked shortlist for **F-1 international
students**. It removes roles you have already applied to, reads the job descriptions, and puts first the
roles that fit your skills and that you can actually take.

一个命令行工具：把几个公开的实习列表合并成一份排好序的候选清单，专门面向 **F-1 国际学生**。它会去掉已经投过的岗位，读完 JD 正文，再把最符合你技能、而且你真的能投的岗位排在最前面。

Python 3.11+, standard library only, no API keys. If you want, Claude can also read every posting and judge how well
it fits you; that part is [optional](#ai-reading-optional--ai-读-jd可选), and needs a Claude plan or an API account.

需要 Python 3.11 及以上，只用标准库，不需要任何 API key。另外可以让 Claude 逐个读 JD，判断岗位适不适合你。这部分[可选](#ai-reading-optional--ai-读-jd可选)，需要有 Claude 套餐或者 API 账号。

```text
$ python3 -m internship_finder
lists: Simplify 3206, vansh 2550, Speedy 658, Automated 1092, Boardsweep 3131, DreamWork 1806
kept 1900 rows -> 953 distinct roles
  dropped 10872: posted more than 14 days ago
  dropped   228: not in the US
  dropped   154: title: no technical word in the title
  dropped   151: title: business role
  ...
H-1B data: USCIS H-1B approvals FY2022-FY2023 (66432 employers)
job descriptions: 474 of 824 read, 45 gone, 34 refused with a browser check, 181 unreadable, 90 left for the next run
saved: output/shortlist_2026-12-23.html (open it in a browser)
saved: output/shortlist_2026-12-23.csv
saved: output/dropped_2026-12-23.csv (what was left out, and why)
  80 ★ 12-18 | Amazon                 | Junior Software Development Engineer Intern - Jr. Develo | +30 software job; +20 program for first/second-years; +11 skills 2/3: java, python; ...
  65   12-22 | Evolve Technology      | Machine Learning Engineer Intern - Edge AI & Model Optim | +30 software job; +10 graduation year fits; +9 skills 3/9: docker, git, python; ...
  65   12-15 | Rivian                 | Software Engineering Intern - AI Platform - Autonomy - S | +30 software job; +11 skills not known; +6 wanted role: AI; ...
  ...
```

With `--applied your_applications.xlsx` it also prints how many roles were hidden as already applied, and why.

加上 `--applied 你的投递表.xlsx` 后，它还会列出有多少岗位因为已经投过被隐藏，以及隐藏的原因。

## Why / 为什么做这个

International students applying for internships run into the same problems again and again:

国际学生找实习时，总会反复遇到下面这些问题：

- **The lists overlap.** The same posting shows up on several lists under slightly different names
  ("Software Engineer Intern" vs. "Software Engineering Intern - Summer 2027"), sometimes with different
  company spellings.

  **列表之间大量重复。** 同一个岗位会出现在好几个列表里，职位名写法略有不同（"Software Engineer Intern" 和 "Software Engineering Intern - Summer 2027"），有时连公司名的拼法都不一样。
- **Most postings don't say whether they accept F-1 students.** The lists mark only a few roles as
  "no sponsorship". The rule is usually buried in the job description, as in "must be authorized to work
  now and in the future without sponsorship", or "OPT/CPT not eligible".

  **大多数岗位不说收不收 F-1。** 列表只给很少的岗位标了"不担保"，真正的限制通常写在 JD 正文里，比如 "must be authorized to work now and in the future without sponsorship"，或者 "OPT/CPT not eligible"。
- **Many career pages hide the text.** Job descriptions are loaded by JavaScript, so you have to open
  each one in a browser to find that sentence.

  **很多招聘页面不直接给正文。** JD 是用 JavaScript 加载的，要找那一句话，只能一个个在浏览器里打开看。
- **Tracking what you applied to is manual.** After a few hundred applications it is easy to apply to
  the same role twice, or to forget that you already have three applications at a company.

  **投递记录只能手动核对。** 投到几百个以后，很容易重复投同一个岗位，或者忘了自己在某家公司已经投了三个。

## What it does / 它做了什么

1. **Collects** open Summer internships from six public lists (see [Data sources](#data-sources--数据来源)).

   **收集**：从六个公开列表里取出仍在招的暑期实习（见[数据来源](#data-sources--数据来源)）。
   Companies you never want to miss can be [watched](#companies-you-watch--盯住的公司): then their own career sites are
   asked, too.

   不想漏掉的公司可以[单独盯住](#companies-you-watch--盯住的公司)，程序会直接去查它们的招聘官网。
2. **Filters** to US, recent, tech roles for undergraduates. It drops roles a list marks as "citizens
   only". When a list gives no clear location or season, the role is kept and
   marked instead of dropped. Four kinds of roles are decided by their own posting: one filed under another season
   and a "Software Engineer Co-op" stay only if the posting says summer; one marked "no sponsorship" stays only if the posting can be read
   (many just say the company won't sponsor a visa, which an internship on CPT doesn't need); and one whose title
   doesn't say what the job is ("Development/Programming Intern") stays only if the posting describes software work.

   **过滤**：只留下美国、最近发布、面向本科生的技术岗。地点或季节写得不清楚的岗位会保留并标出来，不会直接删掉。列表标成别的季节的岗位，还有 "Software Engineer Co-op" 这种没写时间的 co-op，只有正文写明是暑期才会留下。列表标了"不担保"的岗位要读到正文才留下（很多只是说公司不办签证，而 CPT 实习本来就不需要）。光看职位名不知道做什么的（比如 "Development/Programming Intern"），正文写的是软件工作才留下。列表标了"仅限公民"的岗位会去掉。
3. **Merges duplicates.** Two rows are one role if they share the company and title words, or link to
   the same posting (same job ID on Workday, Greenhouse, Lever, Ashby, ...). Short links are followed first. After the
   postings are read, copies under two names of a company, each with its own link, are joined too if the title, the
   city and the text agree. Names that a list made from a web address ("Gh") are replaced by the one other lists use
   for the same account ("Guardant Health"). If a role covers several postings, such as one for undergraduates and
   one for graduate students, all of them are read, and it shows one that you can apply to.

   **合并重复**：公司相同且职位名关键词相同，或者链接指向同一个岗位（在 Workday、Greenhouse、Lever、Ashby 等系统上是同一个职位 ID），就算同一个岗位。短链接会先还原成真实地址。读完原帖后，同一家公司用两个名字、两个链接发的同一个岗位也会合并（职位名、城市和正文都要对得上）。有的列表直接拿网址当公司名（比如 "Gh"），会换成其他列表对同一个招聘账号用的名字（"Guardant Health"）。一个岗位下面如果有好几个职位（比如本科生一个、研究生一个），每个都会读，显示你能投的那个。
4. **Removes roles you applied to**, using your own spreadsheet (CSV or Excel, read-only). A role counts
   as applied if:
   - it links to the same posting as one of your rows, or
   - its title is similar to one of yours at the same company, unless both links are on the same job site and give
     different job numbers. Then it is another opening, so it stays and the page names the one it is like. If its
     text turns out to be the same as well, and the city, it is one job with two numbers and counts as applied.

   **去掉已投的岗位**：读你自己的投递表（CSV 或 Excel，只读）。满足以下任一条件，就算已经投过：
   - 链接和你表里某一行指向同一个岗位；
   - 同一家公司下，职位名和你投过的某个岗位相似。如果两个链接在同一个招聘网站上、职位编号不同，那就是另一个岗位，会留下，网页上会写明它和你投过的哪个相似。读完原帖，如果正文和城市也一样，那就是同一个岗位挂了两个编号，算已经投过。

   Your other applications at a company are only counted and shown. They neither hide a role nor lower its score.
   Employers that take a few applications per season start counting anew at some point, and no list says when, so that
   decision stays yours. Company names are matched loosely, and also through the job-site account, so "ModMed" and
   "Modernizing Medicine" are one company when both link to `modmed.wd1.myworkdayjobs.com`.

   你在同一家公司投过的其他岗位，只计数、只显示，不会让岗位被隐藏，也不会扣分。有些公司限制每个招聘季投几个，但什么时候重新计数，哪个列表都不会写，所以投不投由你自己定。公司名用宽松规则匹配，也会通过招聘系统里的公司账号匹配。所以 "ModMed" 和 "Modernizing Medicine" 只要都链接到 `modmed.wd1.myworkdayjobs.com`，就算同一家公司。
5. **Adds H-1B history**: the number of H-1B petitions USCIS approved for the company.

   **补充 H-1B 记录**：USCIS 为这家公司批准过多少份 H-1B 申请。
6. **Reads the job descriptions**, most promising roles first, and flags restrictive wording (see
   [Job description check](#job-description-check--jd-检查)). Text is kept for three days (a week for
   sites that have to be read slowly), so a second run the same day only fetches what is new or failed before. The best
   roles are looked at again every day, so that a job filled since then leaves the chart.

   **读 JD 正文**：从最有希望的岗位开始读，标出限制性的措辞（见 [JD 检查](#job-description-check--jd-检查)）。读过的正文保存三天（要慢慢读的网站保存一周），同一天再跑一次，只会去取新的和上次没读到的。排在最前面的岗位每天都会重看一遍，这几天里招满了的就会从榜上拿掉。
7. **Takes out the roles you can't have**, going by each role's own posting: no visa holders, citizens or graduate
   students only, seniors only, a graduation date that leaves yours out, not in summer, for another school's own
   students, no longer open, or past the deadline. The page lists them at the end with the sentence that says so. `[filters] hide_no_sponsorship = true` also takes out postings that only
   say "we don't sponsor visas".

   **拿掉投不了的岗位**，只看每个岗位自己的正文：不收签证持有者、只要公民或研究生、只要大四、毕业时间对不上、不在暑期、只招别的学校的在校生、已经关闭，或者过了截止日。网页最下面会列出它们，并附上原文里的那句话。设 `[filters] hide_no_sponsorship = true`，只写了"不担保签证"的也会拿掉。
8. **Ranks** the rest with a score that explains itself (see [Ranking](#ranking--排序)).

   **排序**：给剩下的岗位打分，并写明每一分是怎么来的（见[排序](#ranking--排序)）。
9. **Writes** a [web page](#the-web-page--网页) and two files that open directly in Excel, and prints the top rows:
   - `output/index.html`: the best 100 as a chart, always the latest (each day's is kept as `shortlist_<date>.html`);
   - `output/shortlist_<date>.csv`: the whole shortlist;
   - `output/dropped_<date>.csv`: every recent role that was left out, and why, so you can catch a wrong drop.

   **输出**一个[网页](#the-web-page--网页)和两个可以直接用 Excel 打开的文件，同时在终端打印排在最前的几行：
   - `output/index.html`：前 100 名的榜单，永远是最新的一份（每天的另存为 `shortlist_<日期>.html`）；
   - `output/shortlist_<日期>.csv`：完整的候选清单；
   - `output/dropped_<日期>.csv`：最近发布但被去掉的每个岗位和原因，方便你发现误删。

## Quick start / 快速开始

```bash
git clone https://github.com/LouieShieh/internship-finder.git
cd internship-finder
python3 -m internship_finder                     # roles posted in the last 14 days / 最近 14 天发布的岗位
python3 -m internship_finder --days 7 --check-jd 20      # read only the 20 best-looking postings / 只读最有希望的 20 个 JD
python3 -m internship_finder --applied ~/Documents/applications.xlsx --grad-window 2028-12 2030-05
```

To keep your settings, copy `config.example.toml` to `config.toml` and edit it. Fill in `[profile]` first:
without your skills, the ranking can't tell which roles fit you. Git ignores `config.toml`,
so your file paths stay out of the repository. To get an `internship-finder` command, run `pip install -e .`
(optional).

想保存自己的设置，就把 `config.example.toml` 复制成 `config.toml` 再改。先填 `[profile]`：不写技能，排序就看不出哪些岗位适合你。git 会忽略 `config.toml`，所以你的文件路径不会进仓库。想要一个 `internship-finder` 命令，可以运行 `pip install -e .`（可选）。

### Your applications file / 你的投递表

Any CSV or Excel sheet with a company column and a title column works; a link column is optional but
makes matching much more reliable. Columns are found from the header text ("Company" / "Organization",
"Title" / "Position" / "Role", "URL" / "Link"). If the tool can't find them, set them in `config.toml`.
This example is for a tracker template with its header on row 5 and a sample row on row 6:

任何有"公司"列和"职位"列的 CSV 或 Excel 表都能用。"链接"列可以没有，但有了会匹配得准得多。程序按表头文字找列（"Company" / "Organization"、"Title" / "Position" / "Role"、"URL" / "Link"）；找不到的话，可以在 `config.toml` 里指定。下面的例子对应一种表头在第 5 行、第 6 行是示例的投递表模板：

```toml
[applied]
path = "~/Documents/applications.xlsx"
sheet = "Tracker"
first_data_row = 7
# columns = { company = "D", title = "E", url = "F" }
```

A row without a link still counts as the same job if the posting's job number (six digits or more) is anywhere in that row,
for example in your notes. The file is opened read-only and never modified.

没有链接的行，只要在这一行的任何地方（比如备注里）写了职位编号（六位以上），也能认出是同一个岗位。文件只会以只读方式打开，永远不会被修改。

## The web page / 网页

Bookmark `output/index.html`. It is a chart of the best 100 roles. It shows what is new, what went up or down since the last
time, and how many applications you already sent to each company. Every role has two buttons:

把 `output/index.html` 存成书签。它是前 100 名的榜单，标着哪些是新上榜的，哪些比上次升了或降了，还有这家公司你已经投过几个。每个岗位有两个按钮：

- **Details** opens a short page about the role: pay, place, dates, the rules to check before you apply, what the form asks,
  and how the score adds up. With the [AI reading](#ai-reading-optional--ai-读-jd可选) on, Claude also introduces the job:
  what you would do, what they ask for, what of that you have and what you lack.

  **详情**：薪资、地点、时间、投之前要确认的限制、申请表会问什么，还有分数怎么来的。开了 [AI 读 JD](#ai-reading-optional--ai-读-jd可选)的话，Claude 还会写一份介绍：你会做什么，他们要什么，你已经有哪些，还缺哪些。
- **Apply** goes straight to the form on Workday, Lever, Ashby and Workable. Elsewhere it opens the posting, which has the
  form (Greenhouse, for example) or a button that leads there.

  **申请**：Workday、Lever、Ashby、Workable 直接到申请页。其他网站打开岗位页，表格就在页面下方（比如 Greenhouse），或者页面上有申请按钮。

A role whose posting couldn't be read, mostly because its site only opens in a browser, has no place on the chart: its score
is a guess from the title and the company. If the guess is good enough for the chart, the role is listed below it.

有些岗位读不到正文，多半是因为那个网站只让浏览器打开。它们的分数只是按职位名和公司估的，所以不排名次；估分够得上榜的，单独列在榜单下面。

You can also copy a role as a row for your spreadsheet (`copy_row` sets the cells) or remove it from the chart for good. The
page is one file, so it opens offline and on a phone. `language = "zh"` under `[output]` turns it, and what Claude writes
there, into Chinese.

还可以把岗位复制成表格里的一行（每格放什么由 `copy_row` 定），或者从榜上移走，以后不再显示。网页只有一个文件，离线和手机上都能打开。在 `[output]` 里写 `language = "zh"`，网页和 Claude 写的介绍就都是中文。

### Every day / 每天自动更新

On a Mac, one command in the folder with your `config.toml` runs the program every morning:

在 Mac 上，到 `config.toml` 所在的文件夹里运行一条命令，以后每天早上就会自动跑：

```bash
python3 -m internship_finder.daily on 08:00     # "off" stops it, "status" says when it last ran / off 是关掉，status 看上次什么时候跑的
```

If the Mac is asleep at that time, the run starts when you open it; if it is switched off, when you log in. If more than
5% of the postings are left unread, because a site was slow or you closed the Mac again, up to two more rounds read them.
A page that is still open in a tab loads the new chart when you come back to it. On Linux, a cron job does the same.

到点时电脑在睡眠，就等你打开它再跑；关着机，就等你登录后再跑。如果有超过 5% 的正文没读到（网站太慢，或者你又合上了电脑），会再补读，最多两轮。网页一直开着也没关系，切回那个标签页就会换成新的榜单。Linux 上用 cron 就行。

## Companies you watch / 盯住的公司

The lists don't have everything: on one day in January 2027, internships that Amazon and Apple had had open since the
fall were on none of them, or only among the rows that are too old. Name the companies you care about most, and the
tool asks their own career sites in every run:

公开列表并不全：2027 年 1 月的某一天，Amazon 和 Apple 有些秋天就开放的实习，六个列表里要么没有，要么因为发布太久被筛掉了。把你最在意的公司写下来，程序每次运行都会直接去查它们的招聘官网：

```toml
[watch]
companies = ["Amazon", "Apple", "Google", "Tesla"]
abroad = ["China"]   # their roles there as well / 它们在中国的岗位也要
```

- Their roles stay for as long as they are open, however long ago they were posted, and have a chart of their own: you
  switch between the two charts at the top of the page. Those that would not have made it onto the other chart are
  folded up below. All the other rules still apply: a role that you can't take or have applied to is not shown.

  这些公司的岗位只要还开着就一直留着，不管发布了多久，并且单独成一个榜，在网页顶部切换；分数进不了另一个榜的折叠在下面。其他规则不变：你投不了的、已经投过的，照样不显示。
- These sites can be asked: Amazon, Anthropic, Apple, Broadcom, ByteDance, Coinbase, Databricks, DoorDash, Google,
  Microsoft, Netflix, NVIDIA, OpenAI, Palantir, Ramp, Salesforce, SpaceX, Stripe and TikTok. For any other company, what
  the lists have has to do, also with no age limit. That goes for Adobe and Tesla, whose sites turn programs away, for
  LinkedIn and Uber, which close their job search to them, and for Meta, which says that it doesn't want its postings
  collected. Where a posting can't be read, you have to open it yourself.

  能直接查的官网有：Amazon、Anthropic、Apple、Broadcom、ByteDance、Coinbase、Databricks、DoorDash、Google、Microsoft、Netflix、NVIDIA、OpenAI、Palantir、Ramp、Salesforce、SpaceX、Stripe、TikTok。其他公司只能靠公开列表，同样不限发布时间。Adobe 和 Tesla 的官网拒绝程序访问，LinkedIn 和 Uber 不让程序用它们的职位搜索，Meta 写明不许程序收集岗位，所以这五家也只靠列表。读不到正文的岗位要你自己点开看。
- If a site can't be read, the page says so and uses what it had last time. Microsoft's answers only a few requests at
  a time, so the first runs read it bit by bit; after that, only what is new is asked for.

  哪家官网没查到，网页上会写明，并用上一次的结果顶上。Microsoft 一次只回答几个请求，所以头几次运行会分段读完，之后每次只问新的。
- Each role on this chart has its company's logo. They come with the tool for all the companies named here but Ramp,
  drawn from two [public-domain collections](internship_finder/data/logos/SOURCES.md). For other companies, put a picture
  named after the company, such as `ramp.png`, into a folder and add `logos = "my_logos"` under `[watch]`. Without one you
  see the first letter.

  这个榜上每个岗位都带公司的 logo。上面提到的公司除了 Ramp 都自带，图来自两个[放弃版权的图库](internship_finder/data/logos/SOURCES.md)。其他公司可以自己放：把图按公司名命名（比如 `ramp.png`），放进一个文件夹，再在 `[watch]` 下面写 `logos = "my_logos"`。没有图就显示公司名的第一个字母。

## Output columns / 输出列

| Column 列 | Meaning 含义 |
|---|---|
| `rank` | The place on the chart. Empty if the posting couldn't be read, since the score is a guess then<br>榜上的名次。没读到正文的岗位分数是估的，所以是空的 |
| `watched` | `yes` for the [companies you watch](#companies-you-watch--盯住的公司). They are ranked among themselves<br>[盯住的公司](#companies-you-watch--盯住的公司)标 `yes`，它们单独排名次 |
| `score`, `why` | The ranking score and the reasons behind it, largest first<br>排序分数，以及分数的来源（影响大的写在前面） |
| `ai_fit`, `ai_note` | How well the work fits you, from 0 to 10, and why. Empty unless the [AI reading](#ai-reading-optional--ai-读-jd可选) is on<br>工作内容有多适合你（0 到 10 分）和理由。没开 [AI 读 JD](#ai-reading-optional--ai-读-jd可选) 就是空的 |
| `underclass` | `yes` for programs aimed at first- and second-year students<br>面向大一、大二的项目标 `yes` |
| `company`, `title`, `locations`, `posted` | From the lists. `posted` is the earliest date among the rows kept<br>来自列表。`posted` 取留下的几条记录里最早的日期 |
| `salary` | From the lists, else the first pay the posting states<br>来自列表；列表没写就取原帖里写的第一个薪资 |
| `first_listed` | Filled in when a list or the employer showed the same posting even earlier: it has been open for a while, or was opened again<br>同一个岗位更早就在列表里出现过，或者公司更早就发布了，才有值：说明它已经开放很久，或者是重新开放的 |
| `closes` | Last day to apply, if the job site or the posting gives one. No date doesn't mean no deadline<br>申请截止日，招聘网站或正文写了才有。空着不代表没有截止日 |
| `h1b_approvals` | H-1B petitions USCIS approved for this employer in the loaded years. Blank means no name match, not zero<br>已加载年份里 USCIS 为这家雇主批准的 H-1B 数量。空白表示名字没匹配上，不等于零 |
| `h1b_employer` | The legal name that matched, so you can check it ("+N more" when several entities were summed)<br>匹配到的法定公司名，方便核对（多个实体加总时显示 "+N more"） |
| `list_sponsorship` | `offers` if a list marks the role as offering sponsorship<br>列表标了"提供担保"的显示 `offers` |
| `applied_at_company` | How many of your applications are at this company<br>你在这家公司已经投了几个 |
| `applied_alike` | The title of a role you applied to there that sounds the same but has another job number<br>你在这家投过的、名字相似但职位编号不同的那个岗位 |
| `jd_check` | Result of the job description check, including the rules found on the application form<br>JD 检查结果，包括在申请表里查到的限制 |
| `form` | What the [application form](#application-form--申请表) asks for: sponsorship, answers to write, GPA and so on. Empty if the job site doesn't show its form to programs<br>[申请表](#application-form--申请表)里要填什么：问不问担保、要写几篇回答、要不要 GPA 等。招聘网站不公开申请表的，这一列是空的 |
| `seen` | The first day the role was on one of your earlier shortlists in the output folder. Empty means new<br>这个岗位第一次出现在你以前清单里的日期（看输出文件夹里的旧文件）。空着就是新的 |
| `noted` | The last day its link appeared in your own notes, if you set `notes` under `[output]`<br>你自己的笔记里最近一次出现这个链接的日期，要先在 `[output]` 里设 `notes` |
| `sources` | Which lists carry the role<br>哪些列表收录了这个岗位 |
| `url` | The application link (a direct job-site link when any list has one)<br>投递链接（只要有列表给了招聘系统的直链，就优先用直链） |

## Job description check / JD 检查

The tool reads every shortlisted posting by default (`--check-jd N` reads only the N most promising ones,
`--check-jd 0` none), and reports each kind of restriction it finds, with the words that matched:

默认会读清单上的每一个岗位（`--check-jd N` 只读最有希望的 N 个，`--check-jd 0` 一个都不读），把找到的每一类限制连同匹配到的原文一起列出来：

| Flag 标记 | Examples of what it catches 能抓到的例子 |
|---|---|
| `no visa holders` | "without sponsorship now or in the future", "OPT/CPT not eligible", "unrestricted work authorization"<br>不收签证持有者：现在和将来都不需要担保、OPT/CPT 不符合条件、要求不受限的工作许可 |
| `no sponsorship` | "unable to sponsor", "visa sponsorship is not available". Weaker than the row above: an internship on CPT needs no sponsorship, so ask. If the posting also says it takes students on CPT/OPT, the report says so<br>不担保。比上一行弱：用 CPT 实习不需要担保，可以问一下。如果正文同时写了接受 CPT/OPT，报告里会注明 |
| `citizenship/clearance` | "must be a U.S. citizen", "ability to obtain a security clearance"<br>公民身份 / 安全许可：必须是美国公民、能拿到安全许可 |
| `U.S. person/export control` | "U.S. person", ITAR, export licenses. These matter for some nationalities, so read the wording<br>U.S. Person / 出口管制：U.S. person、ITAR、出口许可。对部分国籍有影响，要读原文 |
| `may be export-controlled` | "positions may involve technology subject to export controls". Weaker than the row above: it depends on the team and on your nationality<br>可能涉及出口管制。比上一行弱：要看具体团队和你的国籍 |
| `graduate students only` | "pursuing a Master's or PhD", with no mention of bachelor's students, or "MS/PhD" in the employer's own title, which the lists sometimes leave out<br>只收研究生：只写了硕士或博士，没有提到本科生；或者公司自己的标题里写着 "MS/PhD"（列表有时会漏掉） |
| `season` | The posting names only other seasons ("Fall 2027") or a start outside the summer ("Start date: January 2027"), or the employer's own title says "Spring 2027"<br>季节不对：正文只写了别的季节（"Fall 2027"），或者开始时间不在暑假（"Start date: January 2027"），或者公司自己的标题里写着 "Spring 2027" |
| `for a later summer` | "2028 Summer Analyst Program", with no mention of the summer you are looking for<br>招的是更晚一年的暑假：正文只写了 2028 年暑假，没提你要找的那个暑假 |
| `longer than a summer` | "6-month internship", "duration: at least six months"; it would run into the fall term<br>长达六个月以上，会和秋季学期冲突 |
| `class year` | "rising seniors", "junior or senior standing", "final-year students"<br>年级：只招升大四、要求大三或大四、毕业年级学生 |
| `closed to your class year` | Two rules that can't both fit you: "completed at least 2 years" and "graduating in 2030" for a job in summer 2027. The AI reading finds others<br>不收你这个年级：两条要求不可能同时满足，比如 2027 年暑假的岗位既要读完两年、又要 2030 年毕业。其他情况由 AI 读出来 |
| `for students who are juniors or seniors now` | "currently in the junior or senior year of a bachelor's degree". Only checked if you graduate later than that; a rising junior is a `class year`<br>现在就得是大三或大四。只有按你的毕业时间还不到大三时才查；要 rising junior 的算上面那一条 |
| `graduate students preferred` | "PhD students preferred"; undergraduates can still apply<br>优先研究生，本科生也可以投 |
| `must already live nearby` | "local candidates only", "must live within commuting distance". Not flagged if they let you move there<br>只收住在当地的人。允许你搬过去的不算 |
| `only for people who live there already` | The same, where the words leave no doubt ("must already be located within commuting distance") and the job is in none of your states. Only checked if `near` in `[profile]` names them<br>同上，但原文写死了（"must already be located within commuting distance"），而且岗位不在你附近的州。在 `[profile]` 的 `near` 里写了州才会查 |
| `must live in the U.S. permanently` | "must permanently reside and work in the U.S.". It may only mean that the job isn't done from abroad; ask before you apply<br>要求长期住在美国。也可能只是说不能在国外远程做，投之前先问清楚 |
| `needs a car or a driver's license` | "valid driver's license", "reliable transportation"<br>要驾照或者自己有车 |
| `part-time/term-time` | part-time, year-round, "during the school year", 10–29 hours a week. F-1 students generally can't work off campus during the term<br>兼职 / 学期中：兼职、全年、学期中工作、每周 10–29 小时。F-1 学生学期中一般不能在校外工作 |
| `for another school's own students` | "students enrolled at Rice University", or a part-time job at a university. Only checked if `schools` in `[profile]` names your school<br>只招别的学校的在校生，或者是别的大学里的兼职校内岗。在 `[profile]` 的 `schools` 里写了你的学校才会查 |
| graduation years | Years mentioned near "graduating" / "class of". With `--grad-window`, a ⚠ means the posting's range leaves you out, for example "graduating by June 2028" when you graduate in December 2028<br>毕业年份："graduating" / "class of" 附近出现的年份。设置了 `--grad-window` 时，⚠ 表示岗位要求的毕业时间不包括你，比如岗位写 "graduating by June 2028"，而你 2028 年 12 月毕业 |

Application-form questions such as "Will you now or in the future require sponsorship? Yes / No" are
recognized and not counted as rules.

像 "Will you now or in the future require sponsorship? Yes / No" 这种申请表里的问题，程序能认出来，不会当成限制条件。

Most career sites render the description with JavaScript, so the tool reads the job site's own public
posting API where there is one:

大多数招聘网站用 JavaScript 显示 JD，所以只要招聘系统有公开的职位接口，程序就直接从接口读：

- Workday
- Greenhouse
- Lever
- Ashby
- SmartRecruiters
- Oracle Recruiting Cloud
- Eightfold
- iCIMS
- UKG (UltiPro)
- BambooHR
- Workable
- Rippling
- ADP
- Dayforce
- Cornerstone (`csod.com`; its rules ask for 10 seconds between two requests / 它要求两次请求间隔 10 秒)
- Breezy, Comeet, DirectEmployers, Dover, saashr
- SAP SuccessFactors (from the marks in the page / 读页面里的标记)
- Apple

On other sites it uses the job data the page carries for search engines, then the visible text. A page that
doesn't read like a job description counts as unread, so an empty page is never reported as "no restriction
wording found". If a posting can't be read, `jd_check` says why:

其他网站先读页面里给搜索引擎准备的职位数据，再读可见的文字。看起来不像 JD 的页面算"没读到"，所以空白页不会被误报成 "no restriction wording found"。没读到的岗位，`jd_check` 会写明原因：

| `jd_check` says 显示 | Meaning 含义 |
|---|---|
| the posting is gone | Closed, or open to employees only<br>已经关闭，或者只对内部员工开放 |
| the site asked for a browser check | It refused twice in this run (Workday does this when it is busy). The tool doesn't try to get around the check, so open the link yourself or run again later<br>网站这次两遍都要求浏览器验证（Workday 忙的时候会这样）。程序不会去绕过它，可以自己打开，或者晚点再跑一次 |
| not read yet | The site didn't answer, or it was refusing requests and this one wasn't sent. Run again later: what was read is kept<br>网站没有回应，或者正在拒绝请求、这一条就没去问。晚点再跑一次就行，读过的都有缓存 |
| could not read the posting | Its text needs JavaScript, or the page is broken<br>正文要靠 JavaScript 加载，或者页面坏了 |

**Closed roles lose 100 points; unread ones are scored as average**, because missing text says nothing
about the job.

**已经关闭的岗位扣 100 分；没读到的按平均水平算**，因为没读到正文不代表岗位不好。

**This is a keyword search, not a verdict.** "no restriction wording found" does not mean a company
accepts F-1 students. Read the posting, and ask your school's international student office about CPT
before you accept an offer.

**这只是关键词搜索，不是结论。** "no restriction wording found" 不代表公司接受 F-1 学生。投之前请读原文，接 offer 之前请向学校的国际学生办公室确认 CPT。

If a posting couldn't be read, but others of the same company say that they don't take visa holders, or need citizens
or U.S. persons, the row says so and loses points. Companies mostly have one policy for all their interns.

有的岗位读不到正文，但同一家公司的其他 JD 写了不收签证、只要公民或 U.S. Person，这时也会标出来并扣分，因为一家公司对实习生的政策基本是统一的。

### Application form / 申请表

Some employers state a rule only on the form: the posting welcomes everyone, and the form then offers no graduation date
after June 2028. Greenhouse, Ashby, Lever, Workable and BambooHR show the form without a sign-in, so for postings there
the tool reads its questions too. It never fills in or sends anything.

有些公司只在申请表里写限制：正文谁都欢迎，申请表里的毕业时间却最晚只能选 2028 年 6 月。Greenhouse、Ashby、Lever、Workable 和 BambooHR 不用登录就能看到申请表，所以这几家的岗位会连申请表的问题一起读。程序只看，不会填写，也不会提交任何东西。

A question isn't a rule, so only these count, and `jd_check` marks them with "the form says":

问题本身不算限制，所以只有下面几种会算，`jd_check` 里会标上 "the form says"：

| On the form 申请表里 | Flag 标记 |
|---|---|
| None of the graduation dates to choose from is yours, or "Will you graduate by August 2028?"<br>可选的毕业时间里没有你的，或者直接问"你会在 2028 年 8 月前毕业吗？" | graduation date |
| "Are you a rising senior?"<br>问你是不是升大四 | `class year` |
| "You must be a U.S. person. Are you?"<br>写明必须是 U.S. person | `U.S. person/export control`, `citizenship/clearance` |
| "Are you a U.S. person?", with no rule next to it<br>只问你是不是 U.S. person，没写规定 | `asks if you are a U.S. person` |
| "Do you need sponsorship (e.g. H-1B, OPT)?" You would have to say yes even for an internship<br>把 OPT/CPT 也算成担保：就算只是实习，你也得选"需要" | `counts CPT/OPT as sponsorship` |
| "We are unable to sponsor visas", next to the question<br>问题旁边写了不担保 | `no sponsorship`, `no visa holders` |

The `form` column notes the rest: whether you are asked about sponsorship at all, how many answers you have to write,
whether a cover letter, a transcript, a video or your GPA is needed, and what the form says about using AI.

其余的写在 `form` 列：到底问不问担保，要写几篇回答，要不要求职信、成绩单、视频或 GPA，以及对使用 AI 有什么要求。

## AI reading (optional) / AI 读 JD（可选）

The keyword check only knows the wordings it was taught, and it can't tell whether the work itself suits you. With
`--ai`, Claude reads every posting that could be downloaded and reports how well the work fits you, and each rule that
shuts you out.

关键词检查只认得教过它的写法，也看不出工作内容本身适不适合你。加上 `--ai`，Claude 会把每一份能下载到的 JD 读一遍，告诉你工作内容有多合适，以及有哪些条件把你挡在外面。

There are two ways to reach Claude. **With a Claude plan that includes Claude Code (Pro, Max, ...)**, install
[Claude Code](https://code.claude.com/docs/en/setup), sign in once with `claude auth login`, and put this in `config.toml`:

有两种办法连上 Claude。**如果你的 Claude 套餐包含 Claude Code（Pro、Max 等）**，装好 [Claude Code](https://code.claude.com/docs/en/setup)，用 `claude auth login` 登录一次，再在 `config.toml` 里写：

```toml
[ai]
enabled = true
through = "claude-code"
```

There is nothing to pay per posting, but the readings use up the plan's limits, which you share with your other work in
Claude. That is why a run reads only the 100 best new postings (`max_postings`); the next run goes on from there. If the
plan is used up, the reading stops. The [web page](#the-web-page--网页) takes up to 100 more, one introduction for each new role on it. If you have turned on extra usage for your plan, going past its limits costs money.

这样不用按份付钱，但会占用套餐的额度，而这个额度和你平时用 Claude 是共用的。所以一次只读最有希望的 100 份新 JD（`max_postings`），下次接着读。额度用完就停。[网页](#the-web-page--网页)上每个新岗位还要再读一次，用来写介绍，最多 100 份。如果你给套餐开了额外用量，超出额度的部分会收费。

**With an API account**, where every posting is paid for:

**用 API 账号**，每读一份都要付钱：

```bash
pip install -e ".[ai]"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python3 -m internship_finder --ai
```

To have it on in every run, set `enabled = true` under `[ai]` in `config.toml`. Fill in `[profile]` and
`graduation_window` as well, because that is what a posting is compared with.

想每次都开，就在 `config.toml` 的 `[ai]` 里写 `enabled = true`。`[profile]` 和 `graduation_window` 也要填，AI 就是拿它们和 JD 对照的。

- **Its word is checked.** Each rule must come with the sentence it is based on. If that sentence isn't in the posting,
  or isn't about that rule, the rule is dropped.

  **AI 的话要核对。** 每一条限制都必须附上原文。JD 里没有这句话，或者这句话和那条限制无关，这一条就作废。
- **It adds to the keyword check and never overrules it.** A new rule shows up in `jd_check` as "found by AI" and costs
  the same points. Where the keyword check found a serious rule and the AI didn't, the points stay off, and the role is
  listed at the end of the run so that you can look for yourself.

  **它只补充关键词检查，不推翻它。** 新发现的限制在 `jd_check` 里标成 "found by AI"，扣分标准一样。如果关键词查到了严重的限制、AI 却没看到，分数照扣，同时在最后列出来，由你自己去看。
- **On the API it costs a little money, with a limit.** Before it starts, the program prints an estimate: about $0.30 for 470
  postings with Claude Haiku 5.5, at the prices of December 2026. A run stops before it reaches `max_cost`, which is $1
  unless you change it. The best roles are read first, and answers are kept, so the same posting is never paid for twice.

  **走 API 要花一点钱，但有上限。** 开始前会先打印预估：用 Claude Haiku 5.5 读 470 份 JD 大约 0.30 美元（按 2026 年 12 月的价格）。一次运行在花到 `max_cost` 之前就会停，默认是 1 美元。最有希望的岗位先读，读过的结果会保存，同一份 JD 不会付两次钱。
- **What is sent:** the text of the posting, the skills and roles in `[profile]`, your graduation window, the fact that
  you are an undergraduate on an F-1 visa, and what you write in `about`. Your spreadsheet, your file paths and your name
  are not sent, unless you put your name in `about` yourself.

  **会发出去的内容：** JD 正文、`[profile]` 里的技能和方向、毕业时间范围、你是持 F-1 签证的本科生这一点，还有你写在 `about` 里的话。投递表、文件路径和名字都不会发，除非你自己把名字写进 `about`。

If you aren't signed in, have no credit or plan usage left, or lose the connection, the run goes on without the AI, and the ranking is
the usual one.

没有登录、余额或额度用完、或者断网时，程序会照常跑完，只是没有 AI 这一步，排序和平时一样。

## Ranking / 排序

The score is a plain sum, and the `why` column lists its parts. All of them:

分数就是几项相加，`why` 列会写出每一项。全部规则：

Roles whose posting rules you out are taken out before this. The minus points for such a rule are for the cases in doubt:
the keyword check found it and the AI reading didn't.

正文写明你投不了的岗位，在打分之前就拿掉了。这些规则的扣分只用在拿不准的时候：关键词检查找到了，AI 读的时候没找到。

| Signal 信号 | Points 分数 |
|---|---|
| Software job by its title / by the coding skills its posting asks for (four or more)<br>软件岗：看职位名 / 看正文（要求四种以上编程技能） | +30 / +28 |
| Technical role / vague title<br>技术岗 / 职位名笼统 | +22 / +8 |
| Software title on the hardware side ("Embedded Hardware Engineer")<br>偏硬件的软件岗 | −6 |
| Program for first- and second-year students / posting open to them<br>专门面向大一、大二的项目 / 正文写明大一、大二可以投 | +20 / +8 |
| Title contains one of your `roles`<br>职位名里有你写在 `roles` 里的词 | +6 |
| Skills: 16 × (yours + 1.5) / (asked + 3), plus 1 for each of yours up to 6<br>技能：16 ×（你会的 + 1.5）/（要求的 + 3），你会的每种再 +1（最多 +6） | +1 to +21 |
| No skills known, e.g. an unread posting<br>不知道要求什么技能，比如正文没读到 | +11 |
| [AI reading](#ai-reading-optional--ai-读-jd可选): 4 × (fit − 5), so a posting it hasn't read counts as average<br>AI 读 JD：4 ×（契合度 − 5），没读过的按平均算 | −20 to +20 |
| Your graduation date fits / doesn't fit (0 if Claude read the posting and found no such rule)<br>毕业时间符合 / 不符合（Claude 读过原文、说没有这条要求的不扣） | +10 / −25 |
| Seniors only / rising juniors, or only preferred<br>只要大四 / 要升大三的，或者只是优先 | −15 / −3 |
| Closed to your class year, found by the AI reading<br>AI 读出来不收你这个年级 | −15 |
| Graduate students preferred<br>优先研究生 | −10 |
| Posting is gone / says it is no longer open, found by the AI reading<br>岗位已经关闭 / AI 读出来写着不再招人 | −100 / −50 |
| Posting rules out visa holders, non-citizens or undergraduates<br>正文排除签证持有者、非公民或本科生 | −45 each |
| Posting unread, but at least three others of the company rule out visa holders or non-citizens<br>没读到正文，但同公司至少有三份 JD 不收签证持有者或非公民 | up to −40 |
| Bare "no sponsorship" / the same, but it takes students on CPT/OPT<br>只写了"不担保" / 不担保，但接受 CPT/OPT | −12 / −3 |
| Only a list says "no sponsorship", its posting doesn't<br>只有列表标了"不担保"，正文没写 | −8 |
| Says it takes students on CPT/OPT / a list says it sponsors<br>写明接受 CPT/OPT / 列表标了会担保 | +4 / +5 |
| H-1B approvals of the employer, on a log scale<br>这家公司的 H-1B 批准数（按对数算） | +1 to +9 |
| May be export-controlled<br>可能涉及出口管制 | −10 |
| The form asks if you are a U.S. person / counts CPT/OPT as sponsorship / doesn't ask about sponsorship<br>申请表问你是不是 U.S. person / 把 CPT/OPT 算成担保 / 完全不问担保 | −25 / −12 / +4 |
| Posting unread, and lists mark at least three others of the company, and many of its roles, as closed to F-1<br>没读到正文，而且列表把这家公司的至少三个岗位、相当一部分岗位标为不收 F-1 | −8 / −20 |
| Defense or government work, where citizenship is often asked only on the application form<br>国防、政府类工作，往往到申请表里才问公民身份 | −15 |
| Not in summer, or six months and longer / a list gives another season / season not stated<br>不在暑期，或者长达六个月以上 / 列表写的是别的学期 / 没写学期 | −30 / −8 / −6 |
| Only for people who already live nearby, or who live in the U.S. permanently / needs a car or a driver's license<br>只收住在当地的人，或者要求长期住在美国 / 要车或驾照 | −15 / −4 |
| Unpaid / part-time or during the school year / location unclear<br>无薪 / 兼职或学期中 / 地点不明 | −20 / −5 / −4 |
| Pay per hour: $40 or more / $28 or more / below $20<br>时薪：$40 以上 / $28 以上 / 不到 $20 | +6 / +3 / −4 |
| Posted today, one point less every two days<br>今天发布，之后每两天少 1 分 | +6 to 0 |
| Applications close within ten days / closed already<br>十天内截止 / 已经过了截止日 | +3 / −50 |
| A copy of a posting already listed<br>和前面某个岗位重复 | −25 |

The weights are judgment calls, not a trained model. They live in one function, `score()` in
`internship_finder/score.py`. To make a part count for more or less, use `[weights]` in `config.toml`; for example,
`h1b = 2` doubles the points for H-1B approvals.

这些分值是凭经验定的，不是训练出来的模型。它们都在 `internship_finder/score.py` 的 `score()` 函数里。想让某一项更重或更轻，在 `config.toml` 的 `[weights]` 里设，比如 `h1b = 2` 就是把 H-1B 批准数这一项的分数翻倍。

**A good source for your own weights is your own record.** Once you have a hundred applications, compare which kinds of
postings answered: programs for your class year or regular ones, large employers or small ones, early applications or
late ones.

**定权重最好的依据是你自己的投递记录。** 投到一百个左右，就可以比较哪类岗位给了回音：面向你这个年级的项目还是普通岗位，大公司还是小公司，投得早的还是投得晚的。

## H-1B data / H-1B 数据

The H-1B counts come from the USCIS [H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub):
the number of initial and continuing petitions approved per employer. A company that has never sponsored
an H-1B is less likely to take F-1 interns it can't convert to full time. That makes the count a useful
hint, but not a rule: internships on CPT don't need sponsorship at all.

H-1B 数量来自 USCIS 的 [H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub)，即每家雇主获批的首次和续签申请数。从没担保过 H-1B 的公司，不太愿意招以后没法转全职的 F-1 实习生，所以这个数字是一个有用的参考，但不是规则：用 CPT 做实习本身完全不需要担保。

- **What gets downloaded.** By default the tool downloads the archived per-year exports (FY2022 and FY2023,
  about 6 MB) once and caches them in `.cache/`. FY2023 is a partial year.

  **会下载什么。** 默认只下载一次 USCIS 存档的年度数据（FY2022 和 FY2023，约 6 MB），缓存在 `.cache/`。FY2023 只有部分年份的数据。
- **Newer years.** Data through FY2026 is only in the interactive hub. To add it:
  1. Open the hub's **Crosstab** view.
  2. Choose **Download**, then **CSV**.
  3. Pass the file with `--h1b-csv FILE` or list it under `[h1b] csv` in `config.toml`.

  **更新的年份。** 到 FY2026 的数据只能在交互式数据中心里拿，步骤：
  1. 打开数据中心的 **Crosstab** 视图；
  2. 选 **Download**，再选 **CSV**；
  3. 用 `--h1b-csv 文件` 传进来，或者写在 `config.toml` 的 `[h1b] csv` 里。

  The parser looks for an "Employer" column and sums every "Approval" column. It has been tested on the
  archived format and on UTF-16, tab-separated crosstab files, so check that the numbers look right the
  first time you use a new export.

  解析时找 "Employer" 列，并把所有 "Approval" 列加起来。测试过存档格式和 UTF-16、制表符分隔的 crosstab 文件。第一次用新导出的文件时，请检查一下数字对不对。
- **How names are matched.** Names are normalized, then matched exactly or as a whole-word prefix
  ("Amazon" → "AMAZON.COM SERVICES LLC", "AMAZON WEB SERVICES INC", ...). Names shorter than four letters
  must match exactly. Check `h1b_employer` before relying on a number.

  **名字怎么匹配。** 先把名字规范化，再按完全一致或整词前缀匹配（"Amazon" → "AMAZON.COM SERVICES LLC"、"AMAZON WEB SERVICES INC" 等）。少于四个字母的名字必须完全一致。用这个数字之前，先看一下 `h1b_employer`。

## Data sources / 数据来源

| List 列表 | What it adds 提供什么 |
|---|---|
| [SimplifyJobs/Summer2027-Internships](https://github.com/SimplifyJobs/Summer2027-Internships) | The largest hand-curated list (`listings.json`)<br>规模最大的人工整理列表（`listings.json`） |
| [vanshb03/Summer2027-Internships](https://github.com/vanshb03/Summer2027-Internships) | Marks many more roles as "no sponsorship" / "citizens only"<br>标"不担保"/"仅限公民"的岗位多得多 |
| [speedyapply/2027-SWE-College-Jobs](https://github.com/speedyapply/2027-SWE-College-Jobs) | Includes salaries for many roles<br>很多岗位带薪资 |
| [zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships](https://github.com/zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships) | Reads employer job boards directly, so it finds roles the curated lists haven't added (in November 2026, about 290 US tech internships for Summer 2027 that none of the other three listed)<br>直接读公司自己的招聘系统，能找到人工列表还没收录的岗位（2026 年 11 月，约有 290 个美国 2027 暑期技术实习是另外三个列表都没有的） |
| [Boardsweep/summer-2027-internships](https://github.com/Boardsweep/summer-2027-internships) | Reads thousands of employer job boards and marks postings that offer no sponsorship, need citizenship or want a graduate degree<br>读几千家公司的招聘系统，并标出不担保、仅限公民、要求研究生的岗位 |
| [dreamworkhq/Tech-Internships-2027](https://github.com/dreamworkhq/Tech-Internships-2027) | Finds roles on smaller career sites. Its links lead to DreamWork's own job pages, whose terms don't allow programs to read them. If the employer uses Workday, the tool looks for the posting on the employer's own site instead; the rest it leaves to you<br>能找到小公司自己网站上的岗位。它的链接指向 DreamWork 自己的职位页，条款不允许程序读取。雇主用 Workday 的，会改去雇主自己的网站找原帖；其余的要你自己打开看 |

The lists are downloaded when the tool runs and are not redistributed; each belongs to its maintainers.
For another year, pass `--year 2028`. All lists but the automated one follow a yearly naming pattern. The automated
list's URL is set per cycle in `internship_finder/sources.py`, or you can override it with
`[search] source_urls`.

列表在运行时下载，本仓库不转发这些数据，它们归各自的维护者所有。换年份用 `--year 2028`：除了自动列表，其他列表每年都按固定规则命名；自动列表的地址按招聘季写在 `internship_finder/sources.py` 里，也可以用 `[search] source_urls` 覆盖。

**Etiquette.** The tool only reads public lists and the public posting APIs that job sites provide for
career pages. It identifies itself with a `User-Agent` of `internship-finder/<version>`. It spaces out its
requests to each site, waits when a site says it is busy, and stops asking a site that turns scripts away. It
doesn't log in anywhere, doesn't scrape LinkedIn or Indeed (their terms forbid it), and caches what it can
(short links, job descriptions, H-1B files).

**使用规范。** 程序只读公开列表，以及招聘系统为招聘页面提供的公开职位接口。请求时如实标明身份，`User-Agent` 为 `internship-finder/<版本号>`。对同一个网站的请求会隔开时间，网站说忙就等一等，网站拒绝脚本就不再去问。它不登录任何网站，不爬 LinkedIn 或 Indeed（它们的条款禁止爬取），能缓存的都会缓存（短链接、JD 正文、H-1B 文件）。

## Exclusion list / 排除表

**No company is hidden by default.** Every posting is judged by its own text, because one posting that shuts out F-1
students doesn't speak for the other teams of that company.

**默认不会隐藏任何公司。** 每个岗位只看它自己的正文：一个岗位不收 F-1，不代表这家公司别的团队也不收。

- to never see a company again, list it in a file of your own and add that with `[filters] exclude_files`;

  完全不想看到某家公司，就写进自己的排除表，用 `[filters] exclude_files` 加进来；
- `internship_finder/data/excluded_companies.txt` lists companies with an internship posting that said it won't consider
  F-1 students, with the date it was checked. To hide all their roles, use `--default-exclusions`;

  `internship_finder/data/excluded_companies.txt` 列出了有实习 JD 明确不考虑 F-1 学生的公司，每条都注明了核查日期。想把它们的岗位全部隐藏，加 `--default-exclusions`；
- if an entry is wrong, open an issue.

  发现哪条不对，欢迎提 issue。

## Development / 开发

```bash
python3 -m unittest discover -s tests -v    # offline; about 380 tests / 离线运行，约 380 个测试
```

| Module 模块 | Responsibility 职责 |
|---|---|
| `sources.py` | Download and parse each list into `Listing` records<br>下载并解析每个列表，转成 `Listing` 记录 |
| `employers.py` | Ask the career sites of the companies you watch<br>查你盯住的公司的招聘官网 |
| `filters.py` | Grade titles (software / technical / vague / not a fit, with a reason), underclass programs, exclusion list<br>给职位名分级（软件 / 技术 / 笼统 / 不合适，并写明原因）、低年级项目识别、排除表规则 |
| `places.py` | Tell US locations from foreign and unclear ones<br>判断地点在美国、在国外还是不清楚 |
| `normalize.py` | Company keys, title tokens<br>公司名归一化、职位名关键词 |
| `net.py` | HTTP requests: certificates, pacing per site, retries<br>网络请求：证书、按网站控制间隔、重试 |
| `links.py` | Job-site link patterns (posting ID + company account), short-link resolution with cache<br>招聘系统链接规则（职位 ID + 公司账号），带缓存的短链接还原 |
| `applied.py` | Read your CSV/XLSX (standard-library XLSX reader) and match roles against it<br>读你的 CSV/XLSX（用标准库实现的 XLSX 读取），判断岗位是否已投 |
| `pipeline.py` | Filter → merge → compare with applications → H-1B (pure functions)<br>过滤 → 合并 → 对比已投 → H-1B（都是纯函数） |
| `readers.py` | Read posting text from each job site, with a cache<br>从各个招聘系统读 JD 正文，带缓存 |
| `jd.py` | Flag restrictions in a posting, check its graduation years and season<br>标出正文里的限制，检查毕业年份和季节 |
| `questions.py`, `forms.py` | Read the questions of an application form, and find the rules in them<br>读出申请表里的问题，再从中找出限制 |
| `ai.py` | Decide what to ask the AI about a posting, and check its quotes<br>决定问 AI 什么，并核对它引用的原文 |
| `brief.py` | Ask the AI to introduce a job, for the web page<br>让 AI 给网页写岗位介绍 |
| `claude.py` | Have the AI read the postings: cost limit, saved answers, when to stop<br>让 AI 读 JD：费用上限、结果保存、什么时候停 |
| `senders.py` | Send one request to Claude, over the API or through Claude Code<br>把一个请求发给 Claude，走 API 或者走 Claude Code |
| `score.py` | Score and rank roles, with reasons<br>给岗位打分、排序，并写明原因 |
| `careers.py` | Finds a posting on its employer's own Workday site<br>去雇主自己的 Workday 网站找原帖 |
| `seen.py` | Remember earlier shortlists<br>记住以前的清单 |
| `report.py`, `words.py`, `data/page.*` | Write the web page; its words in both languages; its style and script<br>生成网页；网页上的中英文；样式和脚本 |
| `logos.py`, `data/logos` | The logos on the chart of the companies you watch<br>盯住的公司那个榜上的 logo |
| `daily.py` | Run the program every day on a Mac<br>在 Mac 上每天自动运行 |
| `h1b.py` | Parse USCIS exports and match company names to employers<br>解析 USCIS 数据，把公司名匹配到雇主 |
| `config.py`, `cli.py` | Settings (defaults → `config.toml` → flags) and the command line<br>配置（默认值 → `config.toml` → 命令行参数）和命令行入口 |

## Limitations / 局限

- **Keyword checks miss things.** They can miss rules written in unusual ways and can flag harmless
  sentences. Always read the posting.

  **关键词检查会漏。** 写法特别的限制可能抓不到，无害的句子也可能被误标。一定要读原文。
- **The AI reading can be wrong too.** Checking its quotes catches rules it makes up, not rules it overlooks, and the fit
  is an opinion. In its introductions only the pay and the dates are checked against the posting.

  **AI 也会读错。** 核对原文能挡住它编造的限制，挡不住它漏看的；契合度也只是一种看法。它写的介绍里，只有薪资和时间核对过原文。
- **Company-name matching is heuristic.** That applies to both the exclusion list and the H-1B data.

  **公司名匹配是启发式的。** 排除表和 H-1B 数据都是这样。
- **The ranking is a starting point.** The weights are judgment calls. Look past the top 20.

  **排序只是起点。** 权重是凭判断定的，前 20 名以后也值得翻一翻。
- **List dates vary.** `posted` is when a list first showed the role, which isn't always when the company
  posted it.

  **列表的日期不一定准。** `posted` 是列表最早收录这个岗位的日期，不一定是公司真正发布的日期。
- **Not legal advice.** Work authorization rules (CPT, OPT, export control) depend on your situation;
  your school's international student office has the final word.

  **不构成法律建议。** 工作许可的规则（CPT、OPT、出口管制）因人而异，以学校国际学生办公室的答复为准。

## License / 许可证

MIT
