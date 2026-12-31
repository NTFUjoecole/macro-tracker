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


def add(database, args):
    calories = args.calories
    if calories is None:
        calories = 4 * (args.protein + args.carbs) + 9 * args.fat
    cursor = database.execute(
        """INSERT INTO meals (meal_date, name, protein_mg, fat_mg, carbs_mg, calories_mkcal)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (args.date.isoformat(), args.name, args.protein, args.fat, args.carbs, calories),
    )
    return f"Added #{cursor.lastrowid} on {args.date}: {args.name} ({display(calories)} kcal)"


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
    columns = zip(*(amounts for day, amounts in rows))
    averages = [round(Decimal(sum(column)) / 7) for column in columns]
    rows.append(("Average", averages))
    return table("Date", rows)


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

    add_parser = command(add, "Record one meal. Calories default to 4 × (protein + carbs) + 9 × fat.")
    add_parser.add_argument("name", type=parse_name, help="meal name")
    day_parser = command(today, "Show meals, totals, remaining amounts and over-goal warnings.")
    week_parser = command(week, "Show seven days ending on the selected date, including empty days.")
    goal_parser = command(goal, "Show daily goals or change only the supplied goals.")
    delete_parser = command(delete, "Delete one meal by the ID shown by add or today.")
    delete_parser.add_argument("id", type=int, help="meal ID")

    for subparser in (add_parser, day_parser, week_parser):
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
    try:
        with closing(sqlite3.connect(os.path.expanduser(path))) as database, database:
            initialize(database)
            output = args.handler(database, args)
    except sqlite3.Error as error:
        parser.error(f"database {path!r}: {error}")
    except (ValueError, OverflowError) as error:
        parser.error(str(error))
    print(output)


if __name__ == "__main__":
    main()
