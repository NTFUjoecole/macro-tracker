"""Track meals and daily nutrition goals in a local SQLite database."""

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


DEFAULT_DB = "~/.macro_tracker.db"
DEFAULT_GOALS = (120, 60, 245, 2000)
NUTRIENTS = ("protein", "fat", "carbs", "calories")
HEADERS = ("Protein (g)", "Fat (g)", "Carbs (g)", "Calories (kcal)")
SCALE = 1000


def parse_amount(text):
    """Use integer thousandths so sums and goal comparisons are exact."""
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("expected a non-negative number") from None
    if not amount.is_finite() or amount < 0:
        raise argparse.ArgumentTypeError("expected a finite, non-negative number")
    if amount > 1_000_000_000:
        raise argparse.ArgumentTypeError("amount cannot exceed 1000000000")
    if amount != amount.quantize(Decimal("0.001")):
        raise argparse.ArgumentTypeError("use at most three decimal places")
    return int(amount * SCALE)


def parse_date(text):
    try:
        day = date.fromisoformat(text)
        if day.isoformat() == text:
            return day
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected a valid date in YYYY-MM-DD format")


def parse_name(text):
    name = text.strip()
    if not name or not name.isprintable():
        raise argparse.ArgumentTypeError("meal name must contain printable text")
    return name


def initialize(database):
    database.executescript("""
        CREATE TABLE IF NOT EXISTS meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meal_date TEXT NOT NULL,
            name TEXT NOT NULL,
            protein_mg INTEGER NOT NULL,
            fat_mg INTEGER NOT NULL,
            carbs_mg INTEGER NOT NULL,
            calories_mkcal INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS meals_by_date ON meals(meal_date);
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            protein_mg INTEGER NOT NULL,
            fat_mg INTEGER NOT NULL,
            carbs_mg INTEGER NOT NULL,
            calories_mkcal INTEGER NOT NULL
        );
    """)
    # Avoid acquiring a SQLite write lock for read-only reports.
    if database.execute("SELECT 1 FROM goals WHERE id = 1").fetchone():
        return
    database.execute(
        "INSERT OR IGNORE INTO goals VALUES (1, ?, ?, ?, ?)",
        tuple(value * SCALE for value in DEFAULT_GOALS),
    )


def read_goals(database):
    return database.execute(
        "SELECT protein_mg, fat_mg, carbs_mg, calories_mkcal FROM goals WHERE id = 1"
    ).fetchone()


def display(amount):
    return format(Decimal(amount) / SCALE, "f")


def table(first_header, rows, names=None):
    lines = [(first_header, *HEADERS)]
    lines.extend((label, *map(display, amounts)) for label, amounts in rows)
    widths = [max(map(len, column)) for column in zip(*lines)]
    output = []
    for index, (label, *amounts) in enumerate(lines):
        columns = [label.ljust(widths[0])]
        columns.extend(value.rjust(width) for value, width in zip(amounts, widths[1:]))
        if names and index <= len(names):
            columns.append("Meal" if index == 0 else names[index - 1])
        output.append("  ".join(columns))
    return "\n".join(output)


def insert_meal(database, args):
    """Insert one validated meal. Return its ID and calories in thousandths."""
    calories = args.calories
    if calories is None:
        calories = 4 * (args.protein + args.carbs) + 9 * args.fat
    cursor = database.execute(
        """INSERT INTO meals (meal_date, name, protein_mg, fat_mg, carbs_mg, calories_mkcal)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (args.date.isoformat(), args.name, args.protein, args.fat, args.carbs, calories),
    )
    return cursor.lastrowid, calories


def add(database, args):
    meal_id, calories = insert_meal(database, args)
    return f"Added #{meal_id} on {args.date}: {args.name} ({display(calories)} kcal)"


def repeat(database, args):
    """Copy a meal in one statement, preserving any calorie override."""
    cursor = database.execute(
        """INSERT INTO meals (meal_date, name, protein_mg, fat_mg, carbs_mg, calories_mkcal)
           SELECT ?, name, protein_mg, fat_mg, carbs_mg, calories_mkcal
           FROM meals WHERE id = ?""",
        (args.date.isoformat(), args.id),
    )
    if cursor.rowcount == 0:
        raise ValueError(f"no meal with ID {args.id}")
    return f"Repeated meal #{args.id} as #{cursor.lastrowid} on {args.date}"


def delete(database, args):
    cursor = database.execute("DELETE FROM meals WHERE id = ?", (args.id,))
    if cursor.rowcount == 0:
        raise ValueError(f"no meal with ID {args.id}")
    return f"Deleted meal #{args.id}"


def goal(database, args):
    changes = tuple(getattr(args, nutrient) for nutrient in NUTRIENTS)
    if any(value is not None for value in changes):
        database.execute(
            """UPDATE goals SET protein_mg = COALESCE(?, protein_mg),
                                fat_mg = COALESCE(?, fat_mg),
                                carbs_mg = COALESCE(?, carbs_mg),
                                calories_mkcal = COALESCE(?, calories_mkcal)
               WHERE id = 1""",
            changes,
        )
    return table("Daily", [("Goal", read_goals(database))])


def today(database, args):
    meals = database.execute(
        """SELECT id, name, protein_mg, fat_mg, carbs_mg, calories_mkcal
           FROM meals WHERE meal_date = ? ORDER BY id""",
        (args.date.isoformat(),),
    )
    rows = []
    names = []
    totals = [0] * len(NUTRIENTS)
    for meal_id, name, *amounts in meals:
        rows.append((str(meal_id), amounts))
        names.append(name)
        totals = [total + amount for total, amount in zip(totals, amounts)]

    goals = read_goals(database)
    remaining = [max(0, target - total) for target, total in zip(goals, totals)]
    rows.extend([("Total", totals), ("Goal", goals), ("Remaining", remaining)])
    output = [f"Meals for {args.date}"]
    if not names:
        output.append("No meals recorded.")
    output.append(table("ID", rows, names))
    for nutrient, total, target in zip(NUTRIENTS, totals, goals):
        if total > target:
            unit = "kcal" if nutrient == "calories" else "g"
            output.append(f"OVER GOAL: {nutrient.capitalize()} by {display(total - target)} {unit}")
    return "\n".join(output)


REPORT_CSS = """
* { box-sizing: border-box }
body { margin: 0; background: #f5f6f0; color: #163e39; font: 16px/1.5 system-ui, sans-serif;
       font-variant-numeric: tabular-nums }
main { max-width: 1060px; margin: auto; padding: 32px 24px }
header, .brand, .energy, h2 { display: flex; align-items: center; gap: 12px }
header, h2 { justify-content: space-between }
.brand { font-weight: 700; color: #247562; letter-spacing: .03em }
.icon { width: 28px; height: 28px; border-radius: 9px; background: #164f45;
        display: flex; justify-content: center; align-items: end; padding: 6px; gap: 2px }
.icon i { height: 45%; width: 4px; background: #f6c56c; border-radius: 2px }
.icon i:nth-child(2) { height: 100% }
.icon i:last-child { height: 75% }
h1 { font-size: 30px; margin: 12px 0 0 }
header p { color: #48665e; margin: 0; align-self: end }
.summary { display: grid; grid-template-columns: 1fr 1fr 1fr; background: #12473e;
           border-radius: 18px; margin: 20px 0; padding: 24px 0; color: #f8fffa }
.summary div { padding: 0 26px; border-left: 1px solid #407068 }
.summary div:first-child { border: 0 }
.summary strong { display: block; font-size: clamp(20px, 3vw, 34px); line-height: 1.4; margin: 5px 0 }
.summary strong small { font-weight: 500; font-size: 15px }
.summary div:nth-child(2) strong { color: #ffd084 }
.summary p { margin: 0; font-size: 13px; color: #c2dcd4 }
section { background: white; border: 1px solid #dfe7df; border-radius: 18px; padding: 20px 26px }
h2 { font-size: 19px; margin: 0 0 12px }
h2 small { font-size: 13px; font-weight: normal; color: #546e66 }
table { border-collapse: collapse; width: 100%; text-align: right }
th, td { padding: 11px 0; border-bottom: 1px solid #e8eee9 }
th { font-weight: 500 }
thead, .empty, .weekday { color: #61746e; font-size: 14px }
tr:last-child td, tbody tr:last-child th { border: 0 }
th:first-child, th:nth-child(2) { text-align: left }
th:nth-child(2) { width: 40% }
.weekday { margin-left: 10px }
.track { flex: 1; background: #edf1eb; border-radius: 8px; height: 11px }
.track i { display: block; height: 100%; background: #22917a; border-radius: inherit }
.energy b { min-width: 78px; font-weight: 600 }
.empty .track { background: transparent; height: 0; border-top: 2px dashed #d5dfd9 }
td small { display: none }
footer { text-align: center; margin-top: 16px; color: #61746e; font-size: 13px }
@media(max-width: 720px) {
  main { padding: 20px 12px }
  header { display: block }
  h1 { font-size: 24px; margin: 6px 0 }
  .summary { grid-template-columns: 1fr 1fr; padding: 14px 0; font-size: 14px; margin: 14px 0 }
  .summary div { padding: 0 12px }
  .summary div:first-child { grid-column: span 2; display: flex; align-items: center; gap: 10px; margin-bottom: 8px }
  .summary div:nth-child(2) { border: 0 }
  .summary p { font-size: 12px }
  .summary strong small { font-size: 12px }
  section { padding: 14px }
  h2 { display: block; margin: 0 }
  h2 small { display: block }
  table, tbody { display: block }
  thead { display: none }
  tr { display: grid; grid-template-columns: repeat(3, 1fr); border-bottom: 1px solid #e8eee9;
       padding: 12px 0; row-gap: 5px; text-align: left }
  tr:last-child { border: 0 }
  th, td { padding: 0; border: 0 }
  td:nth-child(2) { grid-column: span 2 }
  td small { display: inline; font-size: 12px; color: #61746e }
  td { font-size: 13px }
  .weekday { margin-left: 4px; font-size: 12px }
}
"""


def week_html(rows, logged, average, logged_average):
    """Render only generated dates and numeric totals. Never include meal names."""
    peak = max(1, max(amounts[-1] for _, amounts in rows))
    lines = []
    for day, amounts in rows:
        weekday = "一二三四五六日"[date.fromisoformat(day).weekday()]
        present = day in logged
        width = 100 * amounts[-1] / peak
        calories = display(amounts[-1]) if present else "未记录"
        nutrients = "".join(
            f'<td><small>{label} </small>{display(value) if present else "—"}</td>'
            for label, value in zip(("蛋白", "脂肪", "碳水"), amounts[:3])
        )
        lines.append(f"""
<tr class="{'logged' if present else 'empty'}">
  <th scope="row">{day[5:]}<span class="weekday">周{weekday}</span></th>
  <td><div class="energy"><span class="track"><i style="width:{width:.2f}%"></i></span>
    <b>{calories}</b></div></td>{nutrients}
</tr>""")
    mean = f'{display(logged_average[-1])} <small>kcal</small>' if logged else "暂无记录"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>饮食周报 · {rows[0][0]} 至 {rows[-1][0]}</title>
<style>{REPORT_CSS}</style>
</head>
<body><main>
<header>
  <div><div class="brand"><span class="icon" aria-hidden="true"><i></i><i></i><i></i></span>Macro Tracker</div>
  <h1>饮食周报</h1></div>
  <p>{rows[0][0]} 至 {rows[-1][0]}</p>
</header>
<div class="summary">
  <div>记录天数<strong>{len(logged)} <small>/ 7 天</small></strong><p>当天至少记录一餐</p></div>
  <div>记录日均热量<strong>{mean}</strong><p>只计算有记录的日期</p></div>
  <div>七天日均热量<strong>{display(average[-1])} <small>kcal</small></strong><p>未记录的日期按 0 计算</p></div>
</div>
<section>
<h2>每日摄入 <small>热量单位为 kcal，营养素单位为 g</small></h2>
<table>
<thead><tr><th>日期</th><th>热量</th><th>蛋白质</th><th>脂肪</th><th>碳水化合物</th></tr></thead>
<tbody>{"".join(lines)}</tbody>
</table>
</section>
<footer>条形长度按本周最高热量计算。虚线表示当天未记录餐食。</footer>
</main></body>
</html>"""


def week(database, args):
    if args.date.toordinal() < 7:
        raise ValueError("week end date must be 0001-01-07 or later")
    start = args.date - timedelta(days=6)
    records = database.execute(
        """SELECT meal_date, SUM(protein_mg), SUM(fat_mg), SUM(carbs_mg), SUM(calories_mkcal)
           FROM meals WHERE meal_date BETWEEN ? AND ? GROUP BY meal_date""",
        (start.isoformat(), args.date.isoformat()),
    )
    by_date = {day: amounts for day, *amounts in records}
    rows = []
    for offset in range(7):
        day = (start + timedelta(days=offset)).isoformat()
        rows.append((day, by_date.get(day, (0, 0, 0, 0))))
    totals = [Decimal(sum(column)) for column in zip(*(amounts for day, amounts in rows))]
    average = [round(total / 7) for total in totals]
    logged = len(by_date)
    logged_average = [round(total / logged) for total in totals] if logged else None
    if args.html:
        return week_html(rows, by_date, average, logged_average)
    rows.append(("Average", average))
    if logged:
        rows.append(("Logged avg", logged_average))
        note = f"Logged {logged}/7 days. Average includes all 7 days."
    else:
        note = "Logged 0/7 days. No meals recorded."
    return table("Date", rows) + "\n" + note


def photo(path, args):
    """Keep the non-photo commands usable with only macro_tracker.py installed."""
    if not 0 <= args.port <= 65535:
        raise ValueError("--port must be between 0 and 65535")
    if path == ":memory:":
        raise ValueError("photo needs a database file to keep confirmed meals")
    try:
        import photo_server
    except ModuleNotFoundError as exc:
        if exc.name not in {"photo_server", "vision_agent"}:
            raise
        raise ValueError("请下载完整项目。The photo command needs photo_server.py, "
                         "vision_agent.py and photo.html alongside macro_tracker.py") from None
    try:
        photo_server.run(path, args.port)
    except KeyboardInterrupt:
        pass


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db", metavar="PATH", default=argparse.SUPPRESS,
        help=f"SQLite file (default: MACRO_TRACKER_DB or {DEFAULT_DB})",
    )
    parser = argparse.ArgumentParser(description=__doc__, parents=[common])
    commands = parser.add_subparsers(required=True)

    def command(handler, description):
        subparser = commands.add_parser(
            handler.__name__, help=description, description=description, parents=[common]
        )
        subparser.set_defaults(handler=handler)
        return subparser

    photo_parser = command(photo, "Start a local page to estimate meals with your own vision agent.")
    photo_parser.add_argument("--port", type=int, default=8765,
                              help="loopback port, 0 to choose automatically (default: 8765)")
    add_parser = command(add, "Record one meal. Calories default to 4 × (protein + carbs) + 9 × fat.")
    add_parser.add_argument("name", type=parse_name, help="meal name")
    repeat_parser = command(repeat, "Copy a meal to the selected date, keeping its original calories.")
    repeat_parser.add_argument("id", type=int, help="meal ID shown by add or today")
    day_parser = command(today, "Show meals, totals, remaining amounts and over-goal warnings.")
    week_parser = command(week, "Compare averages for all seven days and days with meals recorded.")
    week_parser.add_argument("--html", action="store_true", help="Print an offline HTML report without meal names.")
    goal_parser = command(goal, "Show daily goals or change only the supplied goals.")
    delete_parser = command(delete, "Delete one meal by the ID shown by add or today.")
    delete_parser.add_argument("id", type=int, help="meal ID")

    for subparser in (add_parser, repeat_parser, day_parser, week_parser):
        subparser.add_argument(
            "--date", type=parse_date, default=date.today(), metavar="YYYY-MM-DD",
            help="local calendar date (default: today)",
        )
    for subparser in (add_parser, goal_parser):
        for nutrient in NUTRIENTS:
            subparser.add_argument(
                f"--{nutrient}", type=parse_amount,
                required=subparser is add_parser and nutrient != "calories",
                metavar="KCAL" if nutrient == "calories" else "GRAMS",
                help=f"{nutrient} (non-negative, up to three decimal places)",
            )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    path = getattr(args, "db", os.environ.get("MACRO_TRACKER_DB") or DEFAULT_DB)
    if not path.strip():
        parser.error("--db requires a non-empty file path")
    path = os.path.expanduser(path)
    try:
        if args.handler is photo:
            return photo(path, args)
        with closing(sqlite3.connect(path)) as database, database:
            initialize(database)
            output = args.handler(database, args)
    except sqlite3.Error as error:
        parser.error(f"database {path!r}: {error}")
    except (ValueError, OverflowError, OSError) as error:
        parser.error(str(error))
    print(output)


if __name__ == "__main__":
    main()
