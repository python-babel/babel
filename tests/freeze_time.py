"""
Freeze the datetime module enough for Babel's tests.

Inspired by `freezegun`, but minimal and self-contained.

Note that `from datetime import ...` style imports are understandably not supported.
Babel currently doesn't do those, and it shouldn't, either.
"""

from __future__ import annotations

import contextlib
import datetime
from collections.abc import Iterator
from unittest import mock

_frozen: datetime.datetime  # naive, UTC


class _IsInstanceOfBase(type):
    # Make `isinstance(real_datetime_obj, datetime.datetime)` still work while patched.
    def __instancecheck__(cls, obj) -> bool:
        return isinstance(obj, cls.__base__)


class _FrozenDatetime(datetime.datetime, metaclass=_IsInstanceOfBase):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return _frozen
        return _frozen.replace(tzinfo=datetime.timezone.utc).astimezone(tz)


class _FrozenDate(datetime.date, metaclass=_IsInstanceOfBase):
    @classmethod
    def today(cls):
        return _frozen.date()


class _FrozenTime(datetime.time, metaclass=_IsInstanceOfBase):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return _frozen.time()
        return _frozen.replace(tzinfo=datetime.timezone.utc).astimezone(tz).time()


@contextlib.contextmanager
def freeze_time(time_to_freeze: str | datetime.datetime) -> Iterator[datetime.datetime]:
    """
    Freeze "now" to the given naive UTC datetime or ISO 8601 string.

    Yields the frozen datetime.
    """
    global _frozen
    if isinstance(time_to_freeze, str):
        time_to_freeze = datetime.datetime.fromisoformat(time_to_freeze)
    _frozen = time_to_freeze
    with (
        mock.patch.object(datetime, "datetime", _FrozenDatetime),
        mock.patch.object(datetime, "date", _FrozenDate),
        mock.patch.object(datetime, "time", _FrozenTime),
    ):
        yield _frozen
