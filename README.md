# 饮食宏量追踪 · Macro Tracker

常吃的一餐只录一次，下次用 `repeat 1` 就能再记一份。用 `today` 查看今天还剩多少蛋白质和热量额度，用 `week --html` 生成可离线打开的中文周报。数据保存在本机，无需登录。

[下载单文件](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/macro_tracker.py) · [示例周报 HTML](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/docs/week-example.html) · [快速开始](#快速开始) · [English](#english)

![用虚构数据生成的饮食周报，周三未记录，另外六天有记录](docs/weekly-report.png)

上图使用虚构数据。右键另存「示例周报 HTML」后，用浏览器打开即可查看，不需要 Python。

## 漏记几天，周报怎么看？

假设一周只在周六和周日各记了一碗 380 千卡的豆腐面。周报会显示 **已记录 2/7 天**，七天日均为 **108.571 千卡**，有记录的日子平均为 **380 千卡**。两项均值都只反映已录入的餐食。

```text
Date        Protein (g)  Fat (g)  Carbs (g)  Calories (kcal)
…
2025-03-08           25       10         45              380
2025-03-09           25       10         45              380
Average           7.143    2.857     12.857          108.571
Logged avg           25       10         45              380
Logged 2/7 days. Average includes all 7 days.
```

## 快速开始

把 [macro_tracker.py](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/macro_tracker.py) 保存到本地，用 Python 3.9 或更高版本在文件所在目录运行。只用标准库。以下示例使用新建的 `demo.db`，第一餐的 ID 为 1。

```sh
python3 macro_tracker.py --db demo.db add "豆腐面" --protein 25 --fat 10 --carbs 45 --calories 380 --date 2025-03-08
python3 macro_tracker.py --db demo.db repeat 1 --date 2025-03-09
python3 macro_tracker.py --db demo.db week --date 2025-03-09
python3 -X utf8 macro_tracker.py --db demo.db week --date 2025-03-09 --html > week.html
```

用浏览器打开 `week.html`。虚线表示没记餐，显式录入的零热量会显示为 0。报告内嵌所有样式，无需联网。文件不含餐名，但能看到日期和营养摄入量，请谨慎分享。重定向符号 `>` 会覆盖同名文件。

## 日常使用

省略 `--db demo.db` 即可改用日常数据库。日期默认是本机当天，`add`、`repeat`、`today` 和 `week` 都支持 `--date YYYY-MM-DD`。

| 命令 | 用法 |
| --- | --- |
| `add "餐名" --protein 45 --fat 12 --carbs 60` | 三种营养素按克输入，默认热量为 45 × 4 + 12 × 9 + 60 × 4 = 528 千卡。可用 `--calories` 覆盖。 |
| `repeat 1` | 将第 1 号餐食按原名、营养量和热量复制到指定日期，保留原记录。每次执行都会生成新 ID。 |
| `today` | 查看餐食 ID、合计、目标、剩余额度和每项超出量。可用 `today --date 2025-03-08` 找到过去的餐食。 |
| `week` | 查看截至指定日期（含当天）的七天数据。`Average` 始终除以 7，`Logged avg` 只计算至少记录一餐的日期，整周无记录时省略。加 `--html` 输出独立网页。 |
| `goal` | 查看每日目标。可用 `goal --protein 100` 单独调整蛋白质目标，其他三项保持不变。 |
| `delete 1` | 按 ID 永久删除一条记录，已复制的记录不受影响。 |

- 数值范围为 0 至 1,000,000,000，最多三位小数。日均值保留到小数点后三位。
- 每个数据库的默认目标为蛋白质 120 g、脂肪 60 g、碳水化合物 245 g、热量 2000 kcal。这些是软件初始值。修改后对所有日期生效。
- 数据库路径依次取自 `--db PATH`、`MACRO_TRACKER_DB` 环境变量、`~/.macro_tracker.db`。`--db` 可放在子命令前后。文件自动创建，父目录须存在且可写。SQLite 数据库未加密，请勿将个人记录提交到版本库。

如果少敲几次命令让你更愿意坚持记录，欢迎点 Star 收藏。[反馈问题](https://github.com/NTFUjoecole/macro-tracker/issues)时请用虚构数据，不要上传日常数据库。

## English

Track meals in one Python file with a local SQLite database. Log a favorite meal once, repeat it by ID, then compare your seven-day average with your average on days you actually logged meals. The offline HTML report uses Chinese labels. The terminal output is in English.

[Save macro_tracker.py](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/macro_tracker.py) and run it with Python 3.9+ in the same directory. No packages or account required. Use a new `example.db` so the first meal gets ID 1.

```sh
python3 macro_tracker.py --db example.db add "chicken rice" --protein 45 --fat 12 --carbs 60
python3 macro_tracker.py --db example.db repeat 1
python3 macro_tracker.py --db example.db today
python3 macro_tracker.py --db example.db week
python3 -X utf8 macro_tracker.py --db example.db week --html > week.html
```

- The two servings total 1,056 kcal. `add` requires all three macros in grams. Calories default to 4 × (protein + carbs) + 9 × fat. `repeat` keeps any `--calories` override and assigns a new ID. Inputs accept 0 to 1,000,000,000 with up to three decimal places.
- `today` lists IDs, daily totals, goals, remaining amounts and overages. Use `--date YYYY-MM-DD` with `add`, `repeat`, `today` or `week` to select a different date. The default is local today.
- `week` ends on the selected date. `Average` includes all seven days. `Logged avg` only counts days with entries, including zero-calorie entries. Open `week.html` locally in a browser. It omits meal names but contains personal dates and totals. Redirection overwrites the file.
- `goal` shows targets shared across all dates. `goal --protein 100` changes only protein. The initial values are 120 g protein, 60 g fat, 245 g carbs and 2,000 kcal. `delete ID` permanently removes one entry.
- SQLite path precedence is `--db PATH`, then `MACRO_TRACKER_DB`, then `~/.macro_tracker.db`. Keep the unencrypted database and personal reports private.

## 测试 · Tests

在仓库根目录运行。测试使用临时数据库。Run from the repository root. Tests use temporary databases.

```sh
python3 -m unittest discover -v
```

[MIT License](LICENSE)
