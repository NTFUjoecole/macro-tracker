# 饮食宏量追踪 · Macro Tracker

在命令行记录每餐的蛋白质、脂肪、碳水化合物和热量，查看每日剩余额度、超标提示和最近七天的统计。数据保存在本地 SQLite 文件中，无需联网或注册账号。

## 快速开始

在项目目录中使用 Python 3.9 或更高版本运行。只用 Python 标准库，无需安装依赖。也可以把 `python3 -m macro_tracker` 换成 `python3 macro_tracker.py`。

```sh
python3 -m macro_tracker --help
python3 -m macro_tracker add --help
```

以下餐名和数据均为虚构示例。使用一个新的 `demo.db`，即可复现示例中的编号和统计：

```sh
python3 -m macro_tracker --db demo.db goal --protein 65
python3 -m macro_tracker --db demo.db add "chicken rice" --protein 45 --fat 12 --carbs 60 --date 2025-03-08
python3 -m macro_tracker --db demo.db add "豆腐面" --protein 25 --fat 10 --carbs 45 --calories 380 --date 2025-03-08
python3 -m macro_tracker --db demo.db today --date 2025-03-08
```

最后一条命令的输出：

```text
Meals for 2025-03-08
ID         Protein (g)  Fat (g)  Carbs (g)  Calories (kcal)  Meal
1                   45       12         60              528  chicken rice
2                   25       10         45              380  豆腐面
Total               70       22        105              908
Goal                65       60        245             2000
Remaining            0       38        140             1092
OVER GOAL: Protein by 5 g
```

第一餐的热量由 `45 × 4 + 60 × 4 + 12 × 9 = 528` 计算得出。第二餐通过 `--calories` 指定为 380 千卡。当天蛋白质合计 70 克，比设定的 65 克多 5 克，因此剩余额度为 0，并显示超标提示。

## 命令与计算规则

| 命令 | 用法 |
| --- | --- |
| `add "餐名" --protein 克 --fat 克 --carbs 克` | 记录一餐。默认热量为 `蛋白质 × 4 + 碳水 × 4 + 脂肪 × 9`，可用 `--calories 千卡` 覆盖。 |
| `today` | 列出每餐的 ID、营养量、总计、目标和剩余额度。每个超过目标的项目都会单独显示 `OVER GOAL` 和超出量。 |
| `week` | 按日期从早到晚显示截至当天的七天总量和日均值。没有记录的日期按 0 计算，平均值始终除以 7。 |
| `goal` | 不带数值参数时查看目标。可指定任意组合的 `--protein`、`--fat`、`--carbs`、`--calories`，未指定的目标保持不变。 |
| `delete ID` | 按 `add` 或 `today` 显示的编号永久删除一条记录。 |

- `add`、`today` 和 `week` 默认使用本机的当天日期。`--date YYYY-MM-DD` 分别指定记录日期、查询日期或七天统计的最后一天（含当天）。
- 蛋白质、脂肪和碳水化合物以克（g）为单位，热量以千卡（kcal）为单位。输入范围为 0 至 1,000,000,000，最多三位小数。日均值四舍五入到小数点后三位。
- 每个数据库有一组每日目标，默认是蛋白质 **120 g**、脂肪 **60 g**、碳水化合物 **245 g**、热量 **2000 kcal**。这些只是软件初始值，不是个人饮食建议。修改后会保存并用于所有日期的查询，热量目标不会随其他目标自动改变。
- 每个命令均支持 `--help`。以下示例继续使用同一份虚构数据：

```sh
python3 -m macro_tracker week --db demo.db --date 2025-03-08
python3 -m macro_tracker goal --db demo.db
python3 -m macro_tracker delete 2 --db demo.db
```

## 数据库与测试

数据库路径的优先级为：**`--db PATH` > `MACRO_TRACKER_DB` 环境变量 > `~/.macro_tracker.db`**（用户主目录）。`--db` 可放在子命令前后。首次使用时会自动创建文件，父目录须已存在且可写。数据库未加密，请勿将实际饮食记录提交到版本库。

```sh
MACRO_TRACKER_DB=demo.db python3 -m macro_tracker today --date 2025-03-08
python3 -m unittest discover -v
```

测试使用临时数据库，不会读写日常记录。项目采用 [MIT 许可证](LICENSE)。

## English summary

Macro Tracker is a local, standard-library-only Python 3.9+ CLI. Run it from this directory; no installation is needed. All examples use fictional data. The Chinese quick start includes a complete sample report.

```sh
python3 -m macro_tracker --db example.db add "chicken rice" --protein 45 --fat 12 --carbs 60
python3 -m macro_tracker --db example.db today
python3 -m macro_tracker --db example.db week
python3 -m macro_tracker --db example.db goal --protein 100 --calories 1900
python3 -m macro_tracker --db example.db goal
```

- `add` requires all three macros in grams. Calories are `4 × (protein + carbs) + 9 × fat` unless you supply `--calories` in kcal. Enter non-negative numbers up to 1,000,000,000 with at most three decimal places.
- `today` shows meals, totals, goals, and remaining amounts. Each excess gets its own `OVER GOAL` warning. `week` averages seven calendar days, counting unlogged days as zero. `--date YYYY-MM-DD` selects the meal date, report date, or inclusive week end; the default is local today.
- `goal` shows or updates the goals shared by all dates in this database. Defaults are **120 g protein, 60 g fat, 245 g carbs, 2000 kcal**. Only supplied values change. These are example defaults, not dietary advice.
- `delete ID` permanently removes the meal with the ID shown by `add` or `today`. Use `--help` with any command.
- SQLite path precedence: `--db PATH` (before or after the command), then `MACRO_TRACKER_DB`, then `~/.macro_tracker.db`. The parent directory must exist. The database is not encrypted.

Run `python3 -m unittest discover -v` for the isolated test suite. Licensed under [MIT](LICENSE).
