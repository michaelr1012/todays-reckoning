# 今日对账 v2.4 · 验收对照表

> 用法：从上往下走一遍，通过的打勾。没通过的记下编号（比如 C2），直接发我。
>
> 前置：
> - 页面：<http://localhost:8501>
> - 离线自检：`python scripts/check_flow.py`（不花钱、不调接口）
> - 全量测试：`python -m pytest -q`，应显示 **106 passed**

---

## A. 只理账（营业牌选「帮我理一理」）

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| A1 | 选「帮我理一理」→ 交代今天 → 追问答完/跳过 | 有证词，**处方区为空**（或整块不显示） | `check_flow①` · `test_want_prescription_false_gives_only_testimony` | ☐ |
| A2 | 保持只理账，把一笔拆成 50 + 20 | 证词更新，**处方仍为空**（不会冒出"明天…"） | `check_flow①` · `test_split_keeps_want_prescription_false` | ☐ |
| A3 | 打开今日小票 | 小票上有证词，**没有处方条目** | `check_flow③` | ☐ |

## B. 擦账（改一笔）

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| B1 | 「改一下这笔账」→ **只改第一行**时长 → 保存 | 第一行来源 = **你改过**；第二行仍是 **AI 识别** | `test_manual_edit_only_marks_the_changed_segment` | ☐ |
| B2 | 刷新页面 | 两行来源不变（已落盘，不是只在内存） | — | ☐ |
| B3 | 把「B站看线代」的分类改成 **学习** → 保存 → 刷新 | 仍是学习，**没被关键词翻回娱乐** | `test_confirmed_category_beats_keyword_inference` | ☐ |
| B4 | 改完账看证词和处方 | **证词变了**，**处方没变** | `test_manual_edit_keeps_prescription` | ☐ |

> 想连处方一起换：调用时传 `keep_prescription=False`（默认是保留）。

## C. 拆账

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| C1 | 把 70 分钟那笔拆成「学习 50」 | 变成 **学习 50 + 待确认 20**，总数仍是 **70** | `check_flow②` · `test_split_fact_keeps_total_minutes` | ☐ |
| C2 | 故意拆出 **80** 分钟 | 提示「**超过原时长：原账只有 70 分钟…**」；原账仍是 70 | `test_split_over_original_is_rejected` | ☐ |
| C3 | 拆完看时间图 | 出现「学习」块和灰色的「待确认」块 | — | ☐ |
| C4 | 拆完看证词 | 证词**重写**了（不是原来那句） | `test_manual_edit_forces_testimony_rewrite` | ☐ |
| C5 | 拆完看列表 | 原来的 70 分钟那条**消失了**，换成两条新记录（id 也变了） | — | ☐ |

> 前端注意：拆完按返回的 `segments` 重画；盖章用"当前点中那一行"的新 id。

## D. 盖章

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| D1 | 给一笔盖「这件事挺费劲」+ 写一句原因 | 账里的**分钟数不变**；章和原因都显示 | `test_mark_weight_keeps_minutes` | ☐ |
| D2 | 给 70 分钟那笔盖章，然后拆成 50 + 20 | 先弹「这枚章跟哪一笔走？」；选完章在选中那段 | `test_split_carries_the_stamp` | ☐ |
| D3 | 不弹选择框、直接拆 | 章**默认跟第一段**，不会丢 | `test_split_carries_the_stamp` | ☐ |
| D4 | 拆完看小票 | 章 **1 枚**，原因原话还在 | `check_flow③` | ☐ |
| D5 | 盖完章再点「取消盖章」（待接线） | 章和原因一起消失，**分钟数不变** | `test_clear_stamp_removes_it` | ☐ |
| D6 | 传一个越界的 `stamp_to`（开发自测） | 抛「stamp_to 超出范围」，不静默移位 | `test_split_rejects_out_of_range_stamp_to` | ☐ |

## E. 抽屉纸条

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| E1 | 留一张「下次从哪接」→ 关页面 → 再打开 | 能读回上次写的原话 | `test_carry_note_roundtrip` · `test_previous_carry_note` | ☐ |
| E2 | 同一天留纸条后再打开 | 读的是**上一次**的，不是刚写的这条 | `test_previous_carry_note` | ☐ |

## F. 今日小票

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| F1 | 打开小票 | 进门原话 + 核实后的事实 + 总时长 + 章 + 纸条，全都在 | `test_receipt_contains_stamps_and_note` | ☐ |
| F2 | 改一笔 → 再看小票 | 小票数字和条目**跟着变** | — | ☐ |
| F3 | 只理账的那天看小票 | 没有处方条目 | `check_flow③` | ☐ |
| F4 | 给**第二笔**盖章 → 改**第一笔**的时长 → 存盘重读 | 章仍是 **1 枚**，原因原话还在 | `check_flow④` · `test_editing_one_row_keeps_the_other_rows_stamp` | ☐ |

## G. 重新交代（P1，别丢账）

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| G1 | 改过一笔账后，在输入框再补一句（如"晚上还跑了步"） | 之前改过的账和章**还在**，新的一句被加进来 | `test_restart_keeps_confirmed_facts_and_stamps` | ☐ |
| G2 | 只理账那天补一句 | 处方**仍为空** | `test_restart_inherits_want_prescription` | ☐ |
| G3 | 补完之后看小票 | "进门原话"里同时有最初那句和补充的那句 | 同上（`raw_text` 含"补充"） | ☐ |

## H. 回归（不该坏的老功能）

| # | 操作 | 预期看到 | 自动化对应 | ✅ |
| --- | --- | --- | --- | --- |
| H1 | 跑全量测试 | **112 passed** | — | ☐ |
| H2 | 输入「今天什么都没做」 | 先安慰一句再追问，**不报错** | `test_empty_day_is_comforted_and_questioned` | ☐ |
| H3 | 什么都不说 + 跳过追问 | 结尾给台阶话，不训人 | `test_empty_day_gets_a_gentle_nudge` | ☐ |
| H4 | 输入「好无聊」 | 语气转温柔安抚，不报错 | `test_extract_failure_still_starts_a_chat` | ☐ |

---

## 已知风险（还没修，先记着）

| 风险 | 影响 | 建议 |
| --- | --- | --- |
| 编辑器删掉一行没有撤销 | 误删只能重说一遍 | 演示时不演示删除 |
| 两个标签页同时改同一天 | 后保存的覆盖先保存的 | 演示只开一个标签页 |
| 小票总时长不含未知时长 | 数字看起来偏小 | 小票上补一句"另有 N 段时长未知" |

> 「重新对账丢账」已由后端解决：调用 `start_day(..., previous_day=当天记录)` 即可，见契约第 8 节。

## 失败了先看这里

| 现象 | 大概率原因 | 找谁 |
| --- | --- | --- |
| 拆账后处方又出现 | 前端没传 `want_prescription`，或用了旧的 `day` | 后端 `split_fact` |
| 只改一笔，两笔都变"你改过" | 前端把整表当"已确认"提交 | 后端 `apply_manual_edits` |
| 拆完章没了 | 拆账时没传 `stamp_to` | 后端 `split_fact` |
| 分类保存后变回去 | 该条没带 `confirmed=True` | 后端 `normalize_segment` |
| 刷新后全丢了 | 前端没调 `store.save_day(day)` | 前端 |
| 拆完界面错行 | 用了旧 id 对位 | 前端 |

## 自动化命令

```bash
python scripts/check_flow.py          # 只理账 → 盖章 → 拆账 → 小票（离线）
python -m pytest -q                   # 106 passed
python -m pytest -q tests/test_pipeline.py -k "split or want_prescription or marks"
```
