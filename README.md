# 饮食宏量追踪 · Macro Tracker

**拍照或上传一张餐食照片，连接自己的视觉 Agent，核对热量和营养素后再保存。** 也可以完全离线，用命令行记餐、复用常吃的一餐，生成七天周报。

[下载完整项目 ZIP](https://github.com/NTFUjoecole/macro-tracker/archive/refs/heads/main.zip) · [设置 Agent](#连接自己的-agent) · [命令行快速开始](#快速开始) · [示例周报](docs/week-example.html) · [English](#english)

![拍照记餐页面，左侧选图与份量说明，右侧核对本餐热量、三项营养素和日期](docs/photo-review.png)

截图使用示意图和本机模拟接口，数值仅用于演示操作。

## 拍照记餐

下载并解压上方 **完整项目 ZIP**，在包含 `macro_tracker.py` 的目录打开终端。只需 Python 3.9+ 和现代浏览器，无需安装第三方依赖。

```sh
python3 macro_tracker.py photo
```

Windows 可用 `py -3 macro_tracker.py photo`。保持终端运行，在**运行程序的设备**上打开终端显示的地址（默认 <http://127.0.0.1:8765/>）。不要双击 `photo.html`。如果端口被占用，加上 `--port 0` 让系统自动选择。按 Ctrl+C 退出。

1. 点右上角 **Agent 设置**，填写接口地址、视觉模型 ID 和 API 密钥。可先点「测试连接」发一条短文字，再点「应用设置」。测试通过仅说明文字请求可用。
2. 点「拍照」并允许摄像头权限，或用「选择照片」、拖放、粘贴。每次一张 JPG、PNG 或 WebP，最大 20 MB。HEIC 需先转成 JPG。没有可用摄像头时，可先用手机拍好再把照片传到电脑选取。
3. 补充克重、做法、用油和实际吃掉的比例。检查「分析热量」下方显示的服务地址，点击按钮才会发送照片和说明。修改说明后请重新分析。
4. 检查估算依据，按实际情况修改餐名、日期、千卡、蛋白质、脂肪和碳水克数。点「确认记入本机」才会写入 SQLite。也可以点「手动填写」，无须连接模型。

照片难以反映食物密度、隐藏油脂和调味料。需要更精确的数据时，请以实称重量和营养标签为准。已保存的餐食能用原有 `today`、`repeat`、`delete` 和 `week` 命令管理。首次试用可用 `python3 macro_tracker.py --db demo.db photo` 隔离数据，之后用 `python3 macro_tracker.py --db demo.db today` 查看。

## 连接自己的 Agent

支持接收图片的 **OpenAI 兼容 API**。需要真实的视觉模型 ID，普通对话网页链接或仅接收文本的机器人不能直接分析照片。

| 服务 | 接口地址示例 | 模型与认证 |
| --- | --- | --- |
| Chat Completions | `https://api.openai.com/v1` | 默认示例模型为 `gpt-4.1-mini`，使用自己账号可用的视觉模型和 API 密钥 |
| Responses | `https://api.openai.com/v1/responses` | 填完整的 `/responses` 地址，使用对应视觉模型 |
| 自建网关 | `https://agent.example.com/v1/chat/completions` | 替换为自己的服务地址，支持 Bearer 密钥 |
| 本机模型 | `http://127.0.0.1:11434/v1` | 使用本机服务已加载的视觉模型 ID，服务允许时密钥可留空 |

基础地址会自动补齐 `/chat/completions`。仅本机回环地址可以用 HTTP，远程服务须用 HTTPS。请使用最终地址，不支持重定向、URL 内的密钥或查询参数。连接测试和分析可能产生服务商费用。

页面手填的配置只用于本次页面会话。若希望重复使用，可在启动前设置 `MACRO_AGENT_ENDPOINT`、`MACRO_AGENT_MODEL`、`MACRO_AGENT_KEY`。例如在 Bash 中运行：

```bash
export MACRO_AGENT_ENDPOINT='https://api.openai.com/v1'
export MACRO_AGENT_MODEL='gpt-4.1-mini'
read -rs -p 'API key: ' MACRO_AGENT_KEY && echo
export MACRO_AGENT_KEY
python3 macro_tracker.py photo
unset MACRO_AGENT_KEY
```

- 环境密钥由本机 Python 服务读取，仅限配置中的接口地址。页面手填的密钥在更改地址时会清空。请勿提交密钥、数据库、报告或个人餐食照片。
- 页面只监听 `127.0.0.1`。其他设备无法通过局域网直连。请在可信的个人设备上使用，不要把本机服务暴露到公网。
- 浏览器将照片重新编码为最长边不超过 1600 像素的 JPEG，再发送给所选服务。程序不会将照片、密钥、备注或模型原始回答写入餐食数据库。远程服务仍可能处理或保留所发送的数据，请先检查其隐私政策。
- 自建 Agent 应在标准接口的文本回复中给出 JSON。示例：`{"name":"豆腐面","calories":380,"protein":25,"fat":10,"carbs":45,"assumptions":"按一碗估算，用油量不确定。"}`。营养字段使用非负数值，最多三位小数。无餐食时返回 `{"food":false}`。识别失败不会自动记餐。

## 查看周报

![用虚构数据生成的饮食周报，周三未记录，另外六天有记录](docs/weekly-report.png)

上图使用虚构数据。右键另存[示例周报 HTML](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/docs/week-example.html)后，用浏览器打开即可查看，不需要 Python。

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

只用命令行记餐与周报时，仍可把 [macro_tracker.py](https://raw.githubusercontent.com/NTFUjoecole/macro-tracker/main/macro_tracker.py) 保存到本地，用 Python 3.9 或更高版本在文件所在目录运行。只用标准库。以下示例使用新建的 `demo.db`，第一餐的 ID 为 1。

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

**Photo logging** requires the [full project](https://github.com/NTFUjoecole/macro-tracker/archive/refs/heads/main.zip). Run `python3 macro_tracker.py photo`, keep the terminal open and visit the printed loopback URL on the same device. The Chinese UI lets you capture, select, drop or paste one JPEG, PNG or WebP (up to 20 MB). Configure your own image-capable OpenAI-compatible Chat Completions or Responses API in **Agent 设置**. The connection test sends only text. Choose **分析热量** to send a resized JPEG and portion notes to that provider, which may retain data or charge fees. Edit the estimates, then choose **确认记入本机** to write meal totals to SQLite. No photo, prompt or key is stored in the database. Photo estimates can be inaccurate.

Settings last for the page session. Optionally set `MACRO_AGENT_ENDPOINT`, `MACRO_AGENT_MODEL` and `MACRO_AGENT_KEY` before launch. The API base URL defaults to `https://api.openai.com/v1`. A full endpoint ending in `/responses` selects the Responses API. HTTP is restricted to loopback addresses. Keep the local server private.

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

在仓库根目录运行。测试使用临时数据库、模拟模型和回环 HTTP 服务，不需要密钥或相机。Run from the repository root. Tests use temporary databases and mock model responses.

```sh
python3 -m unittest discover -v
```

[MIT License](LICENSE)
