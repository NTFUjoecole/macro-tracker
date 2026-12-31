import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import macro_tracker


class AmountTests(unittest.TestCase):
    def test_amounts_round_trip_at_supported_limits(self):
        for amount in ("0", "0.001", "999999999.999", "1000000000"):
            with self.subTest(amount=amount):
                self.assertEqual(macro_tracker.display(macro_tracker.parse_amount(amount)), amount)


class MacroTrackerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.database = self.home / "test.db"
        environment = patch.dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            MACRO_TRACKER_DB=str(self.database),
        )
        environment.start()
        self.addCleanup(environment.stop)

    def cli(self, *args, status=0):
        output, errors = StringIO(), StringIO()
        exit_code = 0
        with redirect_stdout(output), redirect_stderr(errors):
            try:
                macro_tracker.main(args)
            except SystemExit as exit_error:
                exit_code = exit_error.code
        self.assertEqual(exit_code, status, errors.getvalue() or output.getvalue())
        if status:
            self.assertIn("error:", errors.getvalue())
            return errors.getvalue()
        return output.getvalue()

    def test_reports_can_run_while_another_writer_is_active(self):
        self.cli("goal")
        with closing(sqlite3.connect(self.database)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            for command in ("today", "week", "goal"):
                self.assertTrue(self.cli(command))

    def add(self, name, protein, fat, carbs, day=None, calories=None):
        args = ["add", name, "--protein", str(protein), "--fat", str(fat), "--carbs", str(carbs)]
        if day is not None:
            args.extend(["--date", day])
        if calories is not None:
            args.extend(["--calories", str(calories)])
        return self.cli(*args)

    def assert_row(self, output, *values):
        self.assertIn(list(map(str, values)), [line.split() for line in output.splitlines()])

    def test_add_and_today(self):
        day = "2025-03-08"
        self.assertIn("528 kcal", self.add("chicken rice", 45, 12, 60, day))
        self.add("豆腐面", 25, 10, 45, day, calories=380)
        output = self.cli("today", "--date", day)
        self.assertIn("chicken rice", output)
        self.assertIn("豆腐面", output)
        self.assert_row(output, "Total", 70, 22, 105, 908)
        self.assert_row(output, "Goal", 120, 60, 245, 2000)
        self.assert_row(output, "Remaining", 50, 38, 140, 1092)
        self.assertNotIn("OVER GOAL", output)

    def test_fractional_calorie_computation_and_zero_override(self):
        day = "2025-02-01"
        self.assertIn("18.25 kcal", self.add("sample", 1.5, 0.25, 2.5, day))
        self.add("override", 3, 1, 0, day, calories=0)
        self.assert_row(self.cli("today", "--date", day), "Total", 4.5, 1.25, 2.5, 18.25)

    def test_repeat_keeps_original_and_copies_exact_values(self):
        self.add("豆腐面", 25.125, 10, 45, "2025-03-08", calories=380.001)
        result = self.cli("repeat", "1", "--date", "2025-03-09")
        self.assertIn("#1 as #2 on 2025-03-09", result)
        for meal_id, day in [(1, "2025-03-08"), (2, "2025-03-09")]:
            self.assert_row(self.cli("today", "--date", day), meal_id, 25.125, 10, 45, 380.001, "豆腐面")
        self.cli("delete", "1")
        self.assertIn("no meal with ID 1", self.cli("repeat", "1", "--date", "2025-03-09", status=2))
        self.assert_row(self.cli("today", "--date", "2025-03-09"), "Total", 25.125, 10, 45, 380.001)

    def test_repeat_same_day_defaults_to_today(self):
        self.add("sample", 1, 2, 3, calories=0)
        self.assertIn("#1 as #2", self.cli("repeat", "1"))
        self.assert_row(self.cli("today"), "Total", 2, 4, 6, 0)

    def test_goal_changes_persist_and_keep_unspecified_values(self):
        self.assert_row(self.cli("goal"), "Goal", 120, 60, 245, 2000)
        self.cli("goal", "--protein", "72.5", "--calories", "1500")
        self.cli("goal", "--fat", "0")
        self.assert_row(self.cli("goal"), "Goal", 72.5, 0, 245, 1500)
        self.assert_row(self.cli("today"), "Remaining", 72.5, 0, 245, 1500)

    def test_over_goal_warnings_show_each_excess(self):
        self.cli("goal", "--protein", "10.25", "--fat", "5", "--carbs", "20", "--calories", "90")
        self.add("sample", 11, 7, 25, "2025-04-15")
        output = self.cli("today", "--date", "2025-04-15")
        self.assert_row(output, "Remaining", 0, 0, 0, 0)
        self.assertIn("OVER GOAL: Protein by 0.75 g", output)
        self.assertIn("OVER GOAL: Fat by 2 g", output)
        self.assertIn("OVER GOAL: Carbs by 5 g", output)
        self.assertIn("OVER GOAL: Calories by 117 kcal", output)

    def test_exact_goal_is_not_over(self):
        self.cli("goal", "--protein", "0.3", "--calories", "1.2")
        self.add("first", 0.1, 0, 0, "2025-01-02")
        self.add("second", 0.2, 0, 0, "2025-01-02")
        output = self.cli("today", "--date", "2025-01-02")
        self.assert_row(output, "Total", 0.3, 0, 0, 1.2)
        self.assertNotIn("OVER GOAL", output)

    def test_week_includes_empty_days_and_excludes_outside_dates(self):
        self.add("before", 99, 99, 99, "2024-12-27")
        self.add("start", 7, 0, 7, "2024-12-28")
        self.add("last morning", 1, 1, 1, "2025-01-03", calories=20)
        self.add("last evening", 6, 6, 0, "2025-01-03")
        self.add("after", 99, 99, 99, "2025-01-04")
        output = self.cli("week", "--date", "2025-01-03")
        self.assertEqual(
            [line.split()[0] for line in output.splitlines()[1:9]],
            ["2024-12-28", "2024-12-29", "2024-12-30", "2024-12-31",
             "2025-01-01", "2025-01-02", "2025-01-03", "Average"],
        )
        self.assert_row(output, "2024-12-28", 7, 0, 7, 56)
        self.assert_row(output, "2025-01-01", 0, 0, 0, 0)
        self.assert_row(output, "2025-01-03", 7, 7, 1, 98)
        self.assert_row(output, "Average", 2, 1, 1.143, 22)
        self.assert_row(output, "Logged", "avg", 7, 3.5, 4, 77)
        self.assertIn("Logged 2/7 days", output)

    def test_week_counts_zero_amounts_as_logged(self):
        self.add("zero", 0, 0, 0, "2025-03-08")
        self.add("sample", 14, 7, 21, "2025-03-09")
        output = self.cli("week", "--date", "2025-03-09")
        self.assertIn("Logged 2/7 days", output)
        self.assert_row(output, "Average", 2, 1, 3, 29)
        self.assert_row(output, "Logged", "avg", 7, 3.5, 10.5, 101.5)

    def test_week_without_meals_has_no_logged_average(self):
        output = self.cli("week", "--date", "2025-03-09")
        self.assert_row(output, "Average", 0, 0, 0, 0)
        self.assertIn("Logged 0/7 days. No meals recorded.", output)
        self.assertNotIn("Logged avg", output)

    def test_week_html_is_offline_and_omits_meal_names(self):
        self.add("private <img src=example>", 20.25, 10, 45, "2025-03-08", calories=350)
        self.add("private dinner", 5, 0, 0, "2025-03-08", calories=70)
        self.add("private lunch", 1, 0, 0, "2025-03-09", calories=140)
        html = self.cli("week", "--date", "2025-03-09", "--html")
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn("2025-03-03 至 2025-03-09", html)
        self.assertNotRegex(html, r"private|<script|src=|href=|url\(|https?://")
        self.assertIn("记录日均热量<strong>280 ", html)
        self.assertIn("七天日均热量<strong>80 ", html)
        self.assertIn("25.25", html)
        self.assertIn("<b>420</b>", html)
        self.assertIn("width:100.00%", html)
        self.assertIn("width:33.33%", html)

    def test_week_html_distinguishes_zero_and_missing(self):
        args = ["week", "--date", "2025-03-09", "--html"]
        empty = self.cli(*args)
        self.assertIn("暂无记录", empty)
        self.assertEqual(empty.count("<b>未记录</b>"), 7)
        self.add("zero", 0, 0, 0, "2025-03-09")
        report = self.cli(*args)
        self.assertNotIn("暂无记录", report)
        self.assertEqual(report.count("<b>未记录</b>"), 6)
        self.assertEqual(report.count("<b>0</b>"), 1)
        self.assertIn("记录日均热量<strong>0 ", report)

    @patch("macro_tracker.date", wraps=date)
    def test_default_date_is_local_today(self, local_date):
        local_date.today.return_value = date(2025, 3, 1)
        added = self.add("sample", 1, 2, 3)
        output = self.cli("today")
        week = self.cli("week")
        self.assertIn("on 2025-03-01", added)
        self.assertIn("Meals for 2025-03-01", output)
        self.assert_row(output, "Total", 1, 2, 3, 34)
        self.assert_row(week, "2025-03-01", 1, 2, 3, 34)

    def test_leap_day_and_empty_adjacent_day(self):
        self.add("leap meal", 1, 1, 1, "2024-02-29")
        self.assertIn("leap meal", self.cli("today", "--date", "2024-02-29"))
        empty = self.cli("today", "--date", "2024-03-01")
        self.assertIn("No meals recorded", empty)
        self.assert_row(empty, "Total", 0, 0, 0, 0)
        self.assert_row(empty, "Remaining", 120, 60, 245, 2000)

    def test_invalid_dates(self):
        for invalid in ("2025-02-29", "2025-13-01", "20250201", "2025-2-1", "yesterday"):
            with self.subTest(invalid=invalid):
                error = self.cli("today", "--date", invalid, status=2)
                self.assertIn("YYYY-MM-DD", error)
        self.assertIn("0001-01-07", self.cli("week", "--date", "0001-01-06", status=2))

    def test_invalid_amounts_and_names(self):
        options = ("--protein", "--fat", "--carbs", "--calories")
        for option in options:
            with self.subTest(option=option):
                args = ["add", "sample"]
                for flag in options:
                    args.extend([flag, "-1" if flag == option else "1"])
                error = self.cli(*args, status=2)
                self.assertIn(option, error)
                self.assertIn("non-negative", error)
        for invalid in ("-0.1", "NaN", "inf", "bad", "0.0001", "1e100"):
            with self.subTest(invalid=invalid):
                self.assertIn("--carbs", self.cli("goal", "--carbs", invalid, status=2))
        self.assertIn("meal name", self.cli("add", "   ", status=2))
        self.assertIn("--protein", self.cli("add", "incomplete", status=2))
        self.assertFalse(self.database.exists())

    def test_delete_by_id(self):
        self.add("keep", 1, 0, 1, "2025-01-01")
        self.add("remove", 3, 2, 1, "2025-01-01")
        self.cli("delete", "2")
        output = self.cli("today", "--date", "2025-01-01")
        self.assertIn("keep", output)
        self.assertNotIn("remove", output)
        self.assert_row(output, "Total", 1, 0, 1, 8)
        self.assertIn("no meal with ID 2", self.cli("delete", "2", status=2))

    def test_db_flag_overrides_environment_and_home_default(self):
        self.cli("goal", "--protein", "11")
        self.assertTrue(self.database.is_file())
        separate = str(self.home / "separate.db")
        self.cli("--db", separate, "goal", "--protein", "22")
        self.assert_row(self.cli("goal", "--db", separate), "Goal", 22, 60, 245, 2000)
        self.assert_row(self.cli("goal"), "Goal", 11, 60, 245, 2000)
        del os.environ["MACRO_TRACKER_DB"]
        self.assert_row(self.cli("goal"), "Goal", 120, 60, 245, 2000)
        self.assertTrue((self.home / ".macro_tracker.db").is_file())

    def test_database_open_error(self):
        missing = str(self.home / "missing" / "file.db")
        self.assertIn("file.db", self.cli("--db", missing, "today", status=2))
        self.assertIn("non-empty", self.cli("--db", "", "today", status=2))
        self.assertFalse(self.database.exists())

    def test_photo_uses_selected_database_and_port_without_initializing(self):
        with patch("photo_server.run") as run:
            self.cli("photo", "--db", "~/custom.db", "--port", "0")
            run.assert_called_once_with(str(self.home / "custom.db"), 0)
            self.assertFalse((self.home / "custom.db").exists())
            self.assertIn("--port", self.cli("photo", "--port", "65536", status=2))
            self.assertIn("database file", self.cli("photo", "--db", ":memory:", status=2))
            self.assertEqual(run.call_count, 1)

    def test_help_does_not_create_database(self):
        for args in ([], ["photo"], ["add"], ["repeat"], ["today"], ["week"], ["goal"], ["delete"]):
            with self.subTest(args=args):
                self.assertIn("--db", self.cli(*args, "--help"))
        self.assertFalse(self.database.exists())
