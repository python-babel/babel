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


def test_format_interval_invalid_skeleton():
    t1 = TEST_DATE
    t2 = TEST_DATE + datetime.timedelta(days=1)
    formatted = dates.format_interval(t1, t2, "mumumu", fuzzy=False, locale="fi")
    assert formatted == "8.1.2016\u20139.1.2016"
    assert dates.format_interval(t1, t2, fuzzy=False, locale="fi") == "8.1.2016\u20139.1.2016"


@pytest.mark.parametrize("fuzzy", [True, False])
@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        # The fallback pattern joins both ends, each formatted with the skeleton.
        (
            datetime.time(10, 5, 1),
            datetime.time(10, 5, 30),
            "10:05:01\u2009\u2013\u200910:05:30",
        ),
        (
            datetime.datetime(2016, 1, 8, 9, 0),
            datetime.datetime(2016, 1, 8, 21, 0),
            "09:00:00\u2009\u2013\u200921:00:00",
        ),
    ],
)
def test_format_interval_fallback_uses_requested_skeleton(start, end, expected, fuzzy):
    # "Hms" has no interval format in "en", but it is a known skeleton (24 hour clock)
    assert "Hms" not in dates.Locale.parse("en").interval_formats
    assert dates.format_interval(start, end, "Hms", fuzzy=fuzzy, locale="en") == expected


def test_format_interval_fallback_without_skeleton_uses_defaults():
    t1 = datetime.time(10, 5, 1)
    t2 = datetime.time(10, 5, 30)
    formatted = dates.format_interval(t1, t2, None, locale="en")
    assert formatted == "10:05:01\u202fAM\u2009\u2013\u200910:05:30\u202fAM"


def test_format_interval_skeleton_with_interval_format_is_unchanged():
    t1 = datetime.time(12, 12)
    t2 = datetime.time(16, 16)
    assert dates.format_interval(t1, t2, "Hm", locale="en_GB") == "12:12\u201316:16"


def test_issue_825():
    formatted = dates.format_timedelta(
        datetime.timedelta(hours=1),
        granularity='hour',
        threshold=100,
        format='short',
        locale='pt',
    )
    assert formatted == '1 h'
