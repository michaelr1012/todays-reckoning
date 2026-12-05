# 后端接口契约（前端照着这个接）

> 一句话：**前端只通过 `core/pipeline.py` 的函数读写，不直接碰 `data.json`。**
> 所有函数都返回「一整天」的完整 dict，界面拿它重新渲染即可。

## 1. 一天长什么样（`day`）

界面主要读这些字段；带 ★ 的是这一版新增的。

```json
{
  "date": "2026-12-04",
  "raw_text": "下午在 B 站看视频",
  "segments": [
    {
      "id": "f1a",
      "activity": "B站看线代课程",
      "category": "学习",
      "minutes": 50,
      "slot": "下午",
      "source": "user_edit",
      "confirmed": true,
      "edits": [],
      "weight": "",
      "weight_note": ""
    }
  ],
  "testimony": "你今天在 B 站看了 50 分钟线代课程……",
  "cited_facts": ["f1a", "f1b"],
  "prescription": {
    "action": "把线代第三章的例题过一遍",
    "duration_minutes": 15,
    "reason": "……",
    "tip": "……",
    "done": false
  },
  "feel_level": null,
  "tone_key": "level_2",
  "questions": [],
  "chat": [],
  "carry_note": "",
  "want_prescription": true
}
```

★ `source`：`ai_extract` / `user_answer` / `user_edit`（界面上显示"AI 识别 / 你的回答 / 你改过"）
★ `confirmed`：用户动过的账为 `true`，**重算时不会把分类改回去**
★ `weight` / `weight_note`：盖章（`light` / `heavy` + 一句原因）
★ `carry_note`：抽屉纸条
★ `cited_facts`：证词引用了哪几条事实（`testimony` 的来源）

分类共 7 个：`学习 / 运动 / 社交 / 娱乐 / 杂事 / 睡眠 / 待确认`。
**「待确认」只由拆账产生**，AI 不会自己给出。

## 2. 函数表

| 函数 | 什么时候调 | 调接口 | 返回 |
| --- | --- | --- | --- |
| `pipeline.start_day(date_str, raw_text, *, feel_level=None, want_prescription=None, previous_day=None, replace_confirmed=False)` | 用户进门说完第一句 / 补充一句 | 是 | `day` |
| `pipeline.answer_round(day, {question_id: 回答})` | 回答一轮追问 | 是 | `day` |
| `pipeline.skip_round(day)` | 跳过追问、直接要结论 | 是 | `day` |
| `pipeline.apply_manual_edits(day, segments, *, keep_prescription=True)` | **改一笔账**（活动/分类/时段/时长） | 是 | `day` |
| `pipeline.split_fact(day, fact_id, parts, *, keep_prescription=True, stamp_to=None)` | **拆一笔账**（70 → 50 + 20） | 是 | `day` |
| `pipeline.mark_weight(day, fact_id, weight, note="")` | 盖章 | 否 | `day` |
| `pipeline.clear_stamp(day, fact_id)` | 取消盖章（盖错了） | 否 | `day` |
| `pipeline.save_carry_note(day, text)` | 留抽屉纸条 | 否 | `day` |
| `pipeline.shrink_prescription(day)` | 「还是太大」 | 是 | `day` |
| `receipt.build_receipt(day)` | 生成今日小票 | 否 | 小票 dict |
| `store.previous_carry_note(date_str)` | 进门时读上次的纸条 | 否 | `{"date", "note"}` |

## 3. 「保存修改」到底调哪个

- **改一笔**（用户改了活动名 / 分类 / 时段 / 时长）→ `apply_manual_edits`

  ```python
  segments = [dict(s) for s in day["segments"]]        # 复制一份再改
  segments[i]["category"] = "学习"
  segments[i]["minutes"] = 45
  day = pipeline.apply_manual_edits(day, segments)
  store.save_day(day)
  ```

  只要传了 `confirmed` 条目，分类就按用户选的走，不会被关键词推断翻回去。
  传整张 `segments` 列表，未改动的条目原样带回来即可。

- **拆一笔**（B 站 70 → 学习 50 + 待确认 20）→ `split_fact`

  ```python
  day = pipeline.split_fact(
      day,
      fact_id="f1",
      parts=[{"activity": "B站看线代课程", "category": "学习", "minutes": 50}],
  )
  store.save_day(day)
  ```

  50 是用户确认的部分；剩下的 20 会自动补成「待确认」，**总时长不变**（70）。
  也可以显式传两段，等价。

  **拆分后 id 会变**：原来那条记录被替换，返回的 `segments` 里是新记录（新 id）。
  前端按返回的列表重画，盖章时用"用户当前点中那一行"的新 id，不要用旧 id 去对位。

  拆出的分钟数**超过原账**会抛
  `ValueError("超过原时长：原账只有 70 分钟，你拆出了 80 分钟，请改小一点")`，
  原账保持不动（没有落盘、也没有改内存里的那份）。前端捕获后把消息原样展示即可。

  **章怎么跟着走**：原账上如果盖过章，拆账时传 `stamp_to`（0 = 返回列表里的第一段，
  默认 0），章和当初写的原因会一起搬过去。前端可以这样判断要不要弹选择框：

  ```python
  original = next(s for s in day["segments"] if s["id"] == fact_id)
  if original["weight"]:            # 有章，问你跟哪一笔走
      day = pipeline.split_fact(day, fact_id, parts, stamp_to=用户选的下标)
  ```

  不传 `stamp_to` 也不会丢章——默认跟第一段。

- **盖章 / 纸条** → `mark_weight` / `save_carry_note`，都不调接口，立刻返回。
  盖错了要撤：`clear_stamp(day, fact_id)`，章和原因一起清掉，账不动。

## 4. 小票

```python
from core import receipt
ticket = receipt.build_receipt(day)
```

返回：`date / opening（进门原话）/ facts / total_minutes / by_category /
testimony / prescription / stamps（盖过的章）/ carry_note`。
小票上的数字全部来自 `segments`，所以改账后自动同步。

## 5. 三条规矩

1. **只加字段，不改字段**：新字段都有默认值，旧 `data.json` 照常读。
2. **界面不改 `day` 里的事实结构**，要改就走 `apply_manual_edits` / `split_fact`。
3. **改账会重写证词**（`rewrite=True`），这是有意的：上一版证词已经过期。
   **处方默认保留**（`keep_prescription=True`）——用户改的是今天的事实，不是明天的建议；
   想连处方一起换，传 `keep_prescription=False`。

## 8. 重新交代不会丢账（P1）

用户在输入框里补一句，是全流程里最容易丢数据的地方：如果直接重建当天记录，
他改过的账、盖的章、留的纸条都会没。

**规矩：先把当天记录读出来，传进去。**

```python
previous = store.get_day(date_str)          # 可能为 None
day = pipeline.start_day(
    date_str,
    prompt,
    feel_level=feel_level,
    want_prescription=want_prescription,
    previous_day=previous,                  # ← 关键，不传就会重建
)
store.save_day(day)
```

传了 `previous_day` 之后：

- 用户**确认过的条目原样保留**（章、原因、修改历史都跟着）
- AI 没确认过的条目，被这次拆解的结果替换
- 纸条 `carry_note` 保留；原话变成「原话 + 补充：新的一句」，小票上的"进门原话"不会只剩半句
- `want_prescription` 不传就沿用当天的选择
- 想彻底重来：传 `replace_confirmed=True`，或先 `store.delete_day()` 再开新的一天

不传 `previous_day` = 旧行为（整天重建），只在你确定要覆盖时用。

## 9. 边界与报错

| 情况 | 行为 |
| --- | --- |
| 拆出的时长 > 原账 | `split_fact` 抛 `ValueError`，消息可直接展示，原账不动 |
| 拆出的时长 < 原账 | 自动补一段「待确认」，总数不变 |
| 拆出的时长 = 原账 | 不补，两段正好 |
| 原账时长本来就是未知 | 不做上限校验，按传入的分段记账 |
| 没有找到 `fact_id` | 抛 `ValueError("没有找到要拆分的那条账")` |
| `stamp_to` 越界（且原账确实有章） | 抛 `ValueError("stamp_to 超出范围：拆完只有 2 段，收到 5")`；不传 `stamp_to` 不受影响 |
| 改账后刷新 | `confirmed` 让分类保持用户的选择，不会被关键词翻回去 |
| 只改了一笔 | 只有**改动过**的那条变成 `confirmed=True` / `source=user_edit`，其余保持原样 |
| 当天选了「只理一理」 | 改账、拆账、换语气都不会生成处方（沿用 `want_prescription=False`） |
| 传了 `previous_day` 且当天有确认过的账 | 确认过的条目保留，未确认的按新原话重建；不传则整天重建 |

## 6. 样例

- `docs/samples/before.json`：改账前（1 条事实，B 站 70 分钟，娱乐）
- `docs/samples/after.json`：改账后（2 条事实，学习 50 + 待确认 20，合计 70）

这两份就是界面要渲染的形状，直接用。
