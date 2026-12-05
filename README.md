# 今日对账 · Today's Reckoning

> 睡前用一句话交代今天，AI 还你一段**证词**（你今天其实推进了什么）和一张**处方**（明天只做这一件事）。
>
> *Say one sentence about your day before bed. The app gives you back a **testimony** — what you actually moved forward — and a **prescription**: the one thing to do tomorrow.*

---

> **2026 AI Vibe Coding 大赛**
>
> 主办单位｜香港中文大学（深圳）人文社科学院跨文化交流学科部
>
> **2026 AI Vibe Coding Competition**
> Presented by the Division of Intercultural Communication
> School of Humanities and Social Science
> The Chinese University of Hong Kong, Shenzhen

---

| | |
| --- | --- |
| 在线体验 / Live demo | `（部署后填入 https://…）` |
| 演示账号 / Demo account | **访问码 `raccoon2026`**（无需邮箱/密码）/ Access code `raccoon2026` |
| 技术栈 / Stack | Python 3.13 · Streamlit 1.66.1 · DeepSeek API（OpenAI 兼容） |
| 数据 / Data | 本机 JSON，无账号、不上传 / Local JSON, no account |

---

# 中文

## 一、它解决什么问题

市面上的时间管理工具，几乎都假设你白天会持续记录。但真实的困境发生在**睡前**：你想回顾这一天，脑子里只剩下"好像什么都没干"。

这时候让你打开一个表格，等于让你把白天再重做一遍。而随便找个 AI 聊两句，它又会给你一堆"你真棒"的空话，或者更糟——替你把时间估出来。

我们做的不是记录工具，是**睡前五分钟的对账**：

1. 你说一句今天怎么过的；
2. AI 把它拆成可核对的条目，缺的信息只问 1–2 轮；
3. 给你一段只承认事实的证词，和一条明天唯一要做的事。

图表是配角，那两句话是主角。

## 二、给谁用

- **大学生 / 研究生**：作业、DDL、复习堆在一起，晚上容易陷入"今天又废了"的自责；
- **自我要求高、但容易内耗的人**：需要的是事实，不是鸡汤，也不是更长的待办清单；
- **不适合**：需要精确工时统计（如计费、考勤）的人——我们明确拒绝估算时长。

## 三、怎么用（三步）

1. **点灯**：打开页面只有一盏没亮的台灯和一个按钮。点一下，账房开门。
2. **说一句**：例如"上午上课，下午写作业，晚上刷手机"。AI 会追问 1–2 个必要问题（"刷了多久？"），答不上来就点"跳过"，不会卡住。
3. **拿结论**：得到证词 + 一条明日处方。

之后可以做四件事（都可撤销）：

- **拆账**：B 站 70 分钟 → 学习 50 + 用途待确认 20，总数不变；
- **盖章**：给某件事盖"挺费劲"，时长照实保留；
- **改账**：直接在表里改活动、分类、时段、时长，证词跟着重算，**处方不被覆盖**；
- **留纸条**：写一句给明天的自己，第二天进门时会在台面上出现。

最后点「今天就记到这」：台灯关掉，画面收束，账目落在本机文件里。

## 四、AI 的角色，和一条不能破的红线

AI 在这个产品里做四件事：**拆解**（一句话 → 带时段时长的条目）、**追问**（只问补得上窟窿的问题，且先接一句再问）、**判断语气**（按事实，不按用户自评）、**成文**（证词必须标出引用自哪几条事实）。

红线只有一条：**时长只能来自用户原话。**

用户没说，就记"未知"；图表不把未知按 0 算；证词可以写"还花了一些时间在 X 上"，但绝不能给出具体数字。这条红线写进了提示词、数据校验和测试里，三层都在守。

## 五、AI 工具

| 工具 | 用途 |
| --- | --- |
| **DeepSeek Harness**（两位成员都使用） | 编程助手：后端逻辑、数据结构、测试、调试、文档 |
| **豆包 AI** | 生成小浣熊角色图（4 张情绪图 + 爪印） |
| **Claude** | 前端界面与视觉迭代、代码评审、验收建议 |
| **Mimo / ChatGPT** | 方案讨论、文案打磨、边界情况推演 |

AI 负责实现与提议，**取舍由我们判断**；每修一个 bug 都补一条回归测试。完整的协作过程见 [`docs/ai_collaboration_log.md`](docs/ai_collaboration_log.md)。

## 六、两位真实用户的反馈，以及我们改了什么

两位都是团队成员，也都是这个产品的真实使用者——A 连续三天睡前实际用它记账，B 负责前端并逐条验收。以上反馈均已获本人同意，姓名以字母代称。

### 用户 A（产品 / 后端）

> **反馈 1**："我在'改一下这笔账'里先填分类，回车后显示 `None`；必须按 时长 → 时段 → 分类 的顺序填才正常。"

**原因**：分类和时段当时是下拉框，打字 + 回车不等于"选中"，单元格回落成空值。
**改进**：改成文本输入，保存时统一归一化（写"娱乐""上午"都能认）；另外把"填了信息但没写活动名"的行从**静默丢弃**改成**拦住提示**——原来这种行会无声消失在小票和明细里。

> **反馈 2**："小票里印章和账目字体一样大，看不出哪笔盖了章；点了'今天就记到这'，也不知道存哪了，按钮还在。"

**改进**：印章和原因改为缩进、小号、浅色；结束态换成"关灯 + 晚安"的收束屏，明确写出写入的文件名，重复按钮不再出现。

### 用户 B（前端 / 视觉）

> **反馈 3**："输入'今天什么都没做'，界面直接显示对账失败。"

**原因**：拆解返回空条目时，代码把它当成了错误。
**改进**：把"没有活动"变成合法状态——允许 0 条账目，先接一句再追问。同时补了一条反向测试，确认这种情况下证词**不会瞎夸**（否则等于换一种方式骗用户）。

> **反馈 4**："先给一笔账盖章，再把它拆成两笔，章和写下的原因一起消失了。"

**原因**：章挂在原记录上，拆账会替换那条记录。
**改进**：拆账时把章和原因迁移到指定分段（`stamp_to`，默认跟第一段），并补了"给第二笔盖章 → 改第一笔 → 存盘重读 → 章仍在"的回归测试。

> **反馈 5**："我只改了第一笔的时长，保存后第二笔也被标成了'用户已确认'。"

**改进**：保存时逐字段比对，只有真正改动过的行才标记 `confirmed`，小票上才能说清哪笔是 AI 识别的、哪笔是用户亲自核过的。

## 七、本地运行

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

copy .env.example .env            # macOS / Linux: cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY=sk-...

python -m streamlit run app.py
```

浏览器打开 `http://localhost:8501`。只想看界面、不想花 token：

```bash
python scripts/seed_demo.py       # 造 7 天演示数据
```

跑测试（不联网、不花钱）：

```bash
python -m pytest -q               # 118 passed
```

## 八、项目结构

```
timemgt/
├── app.py                  # 入口：页面配置 + 侧边栏 + 三个 tab
├── core/                   # 业务层（不 import streamlit，可单独测试）
│   ├── config.py           # 环境变量 / 路径 / 模型配置
│   ├── models.py           # 数据结构与规范化（含"时长不许编"的校验）
│   ├── storage.py          # data.json 原子读写、损坏备份
│   ├── pipeline.py         # 流水线：开始 / 追问 / 改账 / 拆账 / 盖章 / 纸条
│   ├── llm.py              # 模型调用与 JSON 纠错
│   ├── prompts.py          # 全部提示词
│   ├── tones.py / state.py # 语气档位与人设，自评 × 事实的取舍
│   └── receipt.py          # 小票：事实、章、纸条、证词、处方
├── ui/                     # 渲染层
│   ├── home.py             # 今日对账页（开灯 → 交代 → 核对 → 小票 → 收工）
│   ├── scene.py            # 小浣熊值夜班场景（CSS 动效）
│   ├── raccoon_style.py    # 台面、小票纸面、爪印
│   └── ledger_actions.py   # 拆账 / 盖章 / 纸条三种手动操作
├── docs/                   # AI 协作日志、后端契约、验收对照表
├── tests/                  # 118 个测试，全部离线
└── raccoon_images/         # 角色图（豆包生成）
```

---

# English

## 1. The problem

Almost every time-tracking tool assumes you will log continuously through the day. But the real difficulty happens **at bedtime**: you try to look back, and all you can remember is *"I think I did nothing."*

Opening a table at that moment means redoing the whole day as data entry. And asking a generic chatbot gives you either empty praise or, worse, an **invented estimate** of how long things took.

So this is not a tracking tool. It is a **five-minute nightly reckoning**:

1. You say one sentence about your day.
2. The AI turns it into verifiable line items and asks at most 1–2 follow-ups.
3. You get a testimony that only admits facts, plus the single thing to do tomorrow.

Charts are supporting cast. Those two paragraphs are the product.

## 2. Who it is for

- **University students** buried in coursework, deadlines and revision, who end the day feeling they wasted it;
- **People with high standards and a tendency to spiral** — they need facts, not pep talks or another to-do list;
- **Not for**: anyone needing precise hour accounting (billing, attendance). We explicitly refuse to estimate durations.

## 3. How to use it

1. **Turn on the lamp** — the app opens as a dark shop with one button.
2. **Say one sentence** — e.g. *"Classes in the morning, homework in the afternoon, scrolling at night."* The AI asks 1–2 necessary questions ("how long did you scroll?"). You can skip any question.
3. **Get the result** — a testimony plus one prescription for tomorrow.

After that, four reversible actions: **split an entry** (70 min → 50 study + 20 unconfirmed, total unchanged), **stamp it** ("this one was hard"), **edit the ledger** (testimony recomputes, prescription is preserved), and **leave a note** for tomorrow. Finally press *"that's it for today"*: the lamp goes out and the day closes.

## 4. The AI's role — and one red line

The AI **parses** the sentence into timed entries, **asks** only the questions that close real gaps (always acknowledging first), **decides tone** from facts rather than from self-rating, and **writes** the testimony — which must cite the entries it used.

The one red line: **durations may only come from the user's own words.**

If the user did not say, the entry stays *unknown*; charts never treat unknown as zero; the testimony may say "some time went into X" but never a specific number. This rule is enforced in the prompts, in data normalisation, and in the test suite.

## 5. AI tools

| Tool | Role |
| --- | --- |
| **DeepSeek Harness** (both members) | Coding assistant: backend logic, data structures, tests, debugging, docs |
| **Doubao AI** | Raccoon character art (4 mood images + paw print) |
| **Claude** | Frontend and visual iteration, code review, acceptance feedback |
| **Mimo / ChatGPT** | Design discussions, copywriting, edge-case analysis |

The AI implements and proposes; **we decide**. Every bug fix ships with a regression test. The full collaboration log is in [`docs/ai_collaboration_log.md`](docs/ai_collaboration_log.md).

## 6. Feedback from two real users, and what we changed

Both are team members and genuine users: A used it nightly for three days, B built and reviewed the interface line by line. Their feedback is included with their consent, with names replaced by letters.

**Feedback 1 (A).** *"When I fill in the category first in the ledger editor, it shows `None`; it only works if I fill duration → slot → category in that order."*
**Cause:** those two columns were dropdowns — typing and pressing Enter is not "selecting", so the cell fell back to empty.
**Fix:** plain text inputs plus normalisation on save. We also changed rows that have data but **no activity name** from being *silently dropped* to being *blocked with a warning*.

**Feedback 2 (A).** *"The stamp line looks the same size as the ledger line, so I can't tell which entry is stamped; and after 'that's it for today' I can't see where the data went."*
**Fix:** stamps and reasons are now indented, smaller and lighter; the ending became a "lights off, good night" screen that states the exact data file and no longer shows duplicate buttons.

**Feedback 3 (B).** *"Typing 'I did nothing today' shows a reckoning failure."*
**Cause:** an empty extraction result was treated as an error.
**Fix:** "nothing to record" is now a legal state — zero entries, one supportive sentence, then an open question. A negative test checks the testimony does **not** fabricate praise in this case.

**Feedback 4 (B).** *"I stamped an entry, then split it in two — the stamp and its reason disappeared."*
**Cause:** the stamp lived on the original row, which splitting replaces.
**Fix:** splitting migrates the stamp to a chosen part (`stamp_to`, defaulting to the first), covered by a regression test: stamp the second row → edit the first → save → reload → the stamp is still there.

**Feedback 5 (B).** *"I only edited the first row, but the second row was also marked 'confirmed by user'."*
**Fix:** the save path now diffs field by field; only rows that genuinely changed are marked, so the receipt can distinguish AI-extracted facts from user-verified ones.

## 7. Run locally

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

copy .env.example .env            # macOS / Linux: cp .env.example .env
# put DEEPSEEK_API_KEY=sk-... into .env

python -m streamlit run app.py    # http://localhost:8501
```

Offline demo data (no API cost) and tests:

```bash
python scripts/seed_demo.py
python -m pytest -q               # 118 passed, fully offline
```

## 8. Data and privacy

No accounts, no analytics, no upload: everything is stored in a single `data.json` on the machine (or container) running the app. The API key never leaves the server; the client only sends the sentence the user typed to the model provider.

---

## 附：数据与隐私 / Appendix: data & privacy

- 无账号、无追踪、无第三方统计；所有记录只存在运行机器的 `data.json` 里。
- 发给模型的只有用户自己输入的那句话，以及必要的追问上下文。
- `.env` 与 `data.json` 都在 `.gitignore` 中，不会进入仓库。

## 相关文档 / Related docs

| 文档 | 内容 |
| --- | --- |
| [`docs/ai_collaboration_log.md`](docs/ai_collaboration_log.md) | AI 协作日志：7 轮迭代，问题 → 判断 → 验证 |
| [`docs/backend_contract.md`](docs/backend_contract.md) | 后端接口契约（给前端接手用） |
| [`docs/acceptance_checklist.md`](docs/acceptance_checklist.md) | 验收对照表：操作 → 预期 → 对应测试 |
