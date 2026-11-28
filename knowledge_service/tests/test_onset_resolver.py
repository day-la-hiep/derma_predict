import unittest
from datetime import UTC, date, datetime

from app.services.onset_resolver import resolve_onset, resolve_structured_onset

REF = date(2026, 11, 12)


class OnsetResolverTest(unittest.TestCase):
    def test_relative_phrases(self) -> None:
        cases = {
            "hôm qua": date(2026, 11, 11),
            "khoảng 3 ngày nay": date(2026, 11, 9),
            "từ tuần trước": date(2026, 11, 5),
            "2 tuần": date(2026, 10, 29),
            "hai tuần nay": date(2026, 10, 29),
            "5 tháng": date(2026, 6, 15),
            "năm năm": date(2021, 11, 13),
            "năm ngày": date(2026, 11, 7),
            "hôm nay": REF,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(resolve_onset(text, REF), expected)

    def test_month_name_picks_latest_past_year(self) -> None:
        self.assertEqual(resolve_onset("từ tháng 10", REF), date(2026, 10, 1))
        self.assertEqual(resolve_onset("tháng 12", REF), date(2025, 12, 1))

    def test_unresolvable_returns_none(self) -> None:
        for text in ["", "từ nhỏ", "bẩm sinh", "không rõ", "vài ngày", "gần đây"]:
            with self.subTest(text=text):
                self.assertIsNone(resolve_onset(text, REF))


class StructuredOnsetTest(unittest.TestCase):
    def test_part_of_day_hour_and_day_from_message_time(self) -> None:
        sent = datetime(2026, 11, 28, 2, 30, tzinfo=UTC)  # 9:30 sáng giờ Việt Nam
        cases = {
            (0, "day", "morning"): ("2026-11-28T06:00+07:00", "part"),  # "rát từ sáng"
            (1, "day", "evening"): ("2026-11-27T18:00+07:00", "part"),  # "từ tối qua"
            (0, "day", "evening"): ("2026-11-27T18:00+07:00", "part"),  # "từ tối" nói lúc sáng = tối hôm trước
            (2, "hour", None): ("2026-11-28T07:30+07:00", "hour"),  # "2 tiếng trước"
            (3, "day", None): ("2026-11-25", "day"),  # "3 ngày nay"
            (2, "week", None): ("2026-11-14", "day"),
        }
        for (ago, unit, part), expected in cases.items():
            with self.subTest(ago=ago, unit=unit, part=part):
                self.assertEqual(resolve_structured_onset(ago, unit, part, sent), expected)
        # model tính sai ago nhưng chép đúng cụm: quy tắc đọc cụm thắng
        self.assertEqual(resolve_structured_onset(0, "day", None, sent, "2 ngày nay"), ("2026-11-26", "day"))
        self.assertEqual(resolve_structured_onset(0, "day", "evening", sent, "từ tối qua"), ("2026-11-27T18:00+07:00", "part"))
        self.assertEqual(resolve_structured_onset(0, "day", None, sent, "mới 2 tiếng"), ("2026-11-28T07:30+07:00", "hour"))


if __name__ == "__main__":
    unittest.main()
