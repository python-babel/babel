import datetime

import pytest

from babel import dates
from babel.util import UTC

TEST_DT = datetime.datetime(2016, 1, 8, 11, 46, 15)
TEST_TIME = TEST_DT.time()
TEST_DATE = TEST_DT.date()


@pytest.mark.parametrize(
    ("start", "end", "skeleton", "expected"),
    [
        (TEST_DT, TEST_DT, "yMMMd", "8.1.2016"),
        (TEST_DT, TEST_DT, "xxx", "8.1.2016 11.46.15"),
        (TEST_TIME, TEST_TIME, "xxx", "11.46.15"),
        (TEST_DATE, TEST_DATE, "xxx", "8.1.2016"),
    ],
)
def test_format_interval_same_instant(start, end, skeleton, expected):
    assert dates.format_interval(start, end, skeleton, fuzzy=False, locale="fi") == expected


def test_format_interval_no_difference():
    t1 = TEST_DT
    t2 = t1 + datetime.timedelta(minutes=8)
    assert dates.format_interval(t1, t2, "yMd", fuzzy=False, locale="fi") == "8.1.2016"


def test_format_interval_in_tz(timezone_getter):
    t1 = TEST_DT.replace(tzinfo=UTC)
    t2 = t1 + datetime.timedelta(minutes=18)
    hki_tz = timezone_getter("Europe/Helsinki")
    formatted = dates.format_interval(t1, t2, "Hmv", tzinfo=hki_tz, locale="fi")
    assert formatted == "13.46\u201314.04 aikavyöhyke: Suomi"


def test_format_interval_12_hour():
    t2 = TEST_DT
    t1 = t2 - datetime.timedelta(hours=1)
    formatted = dates.format_interval(t1, t2, "hm", locale="en")
    assert formatted == "10:46\u2009\u2013\u200911:46\u202fAM"


def test_format_interval_day_period():
    # zh_Hant spells the "hm" interval formats with the flexible day period
    # field (B), which the interval code has to be able to compare.
    t2 = TEST_DT
    t1 = t2 - datetime.timedelta(hours=1)
    assert dates.format_interval(t1, t2, "hm", locale="zh_Hant") == "上午10:46至11:46"

    t1 = datetime.datetime(2016, 1, 8, 11, 0)
    t2 = datetime.datetime(2016, 1, 8, 14, 0)
    assert dates.format_interval(t1, t2, "hm", locale="zh_Hant") == "上午11:00至下午2:00"

    # The comparison uses the same day period the formatter writes, so an
    # instant that has its own label keeps it.
    noon = datetime.datetime(2026, 12, 13, 12, 0)
    assert dates.format_interval(
        noon,
        noon + datetime.timedelta(minutes=1),
        "Bhm",
        locale="en",
    ) == "12:00 noon\u2009\u2013\u200912:01 in the afternoon"


def test_format_interval_invalid_skeleton():
    t1 = TEST_DATE
    t2 = TEST_DATE + datetime.timedelta(days=1)
    formatted = dates.format_interval(t1, t2, "mumumu", fuzzy=False, locale="fi")
    assert formatted == "8.1.2016\u20139.1.2016"
    assert dates.format_interval(t1, t2, fuzzy=False, locale="fi") == "8.1.2016\u20139.1.2016"


def test_issue_825():
    formatted = dates.format_timedelta(
        datetime.timedelta(hours=1),
        granularity='hour',
        threshold=100,
        format='short',
        locale='pt',
    )
    assert formatted == '1 h'
