#
# Copyright (C) 2007-2011 Edgewall Software, 2013-2026 the Babel team
# All rights reserved.
#
# This software is licensed as described in the file LICENSE, which
# you should have received as part of this distribution. The terms
# are also available at https://github.com/python-babel/babel/blob/master/LICENSE.
#
# This software consists of voluntary contributions made by many
# individuals. For the exact contribution history, see the revision
# history and logs, available at https://github.com/python-babel/babel/commits/master/.

import __future__

from io import BytesIO

import pytest

from babel import util
from babel.util import parse_future_flags


class _FF:
    division = __future__.division.compiler_flag
    print_function = __future__.print_function.compiler_flag
    with_statement = __future__.with_statement.compiler_flag
    unicode_literals = __future__.unicode_literals.compiler_flag


def test_distinct():
    assert list(util.distinct([1, 2, 1, 3, 4, 4])) == [1, 2, 3, 4]
    assert list(util.distinct('foobar')) == ['f', 'o', 'b', 'a', 'r']


def test_pathmatch():
    assert util.pathmatch('**.py', 'bar.py')
    assert util.pathmatch('**.py', 'foo/bar/baz.py')
    assert not util.pathmatch('**.py', 'templates/index.html')
    assert util.pathmatch('**/templates/*.html', 'templates/index.html')
    assert not util.pathmatch('**/templates/*.html', 'templates/foo/bar.html')
    assert util.pathmatch('^foo/**.py', 'foo/bar/baz/blah.py')
    assert not util.pathmatch('^foo/**.py', 'blah/foo/bar/baz.py')
    assert util.pathmatch('./foo/**.py', 'foo/bar/baz/blah.py')
    assert util.pathmatch('./blah.py', 'blah.py')
    assert not util.pathmatch('./foo/**.py', 'blah/foo/bar/baz.py')


def test_fixed_zone_negative_offset():
    assert util.FixedOffsetTimezone(-60).zone == 'Etc/GMT-60'


def test_fixed_zone_zero_offset():
    assert util.FixedOffsetTimezone(0).zone == 'Etc/GMT+0'


def test_fixed_zone_positive_offset():
    assert util.FixedOffsetTimezone(330).zone == 'Etc/GMT+330'


def parse_encoding(s):
    return util.parse_encoding(BytesIO(s.encode('utf-8')))


def test_parse_encoding_defined():
    assert parse_encoding('# coding: utf-8') == 'utf-8'


def test_parse_encoding_undefined():
    assert parse_encoding('') is None


def test_parse_encoding_non_ascii():
    assert parse_encoding('K\xf6ln') is None


@pytest.mark.parametrize(('source', 'result'), [
    ('''
from __future__ import print_function,
    division, with_statement,
    unicode_literals
''', _FF.print_function | _FF.division | _FF.with_statement | _FF.unicode_literals),
    ('''
from __future__ import print_function, division
print('hello')
''', _FF.print_function | _FF.division),
    ('''
from __future__ import print_function, division, unknown,,,,,
print 'hello'
''', _FF.print_function | _FF.division),
    ('''
from __future__ import (
    print_function,
    division)
''', _FF.print_function | _FF.division),
    ('''
from __future__ import \\
    print_function, \\
    division
''', _FF.print_function | _FF.division),
    ('from __future__ import division  # reason, print_function', _FF.division),
    ('from __future__ import (division, print_function)  # noqa', _FF.division | _FF.print_function),
    ('''
from __future__ import (
    division,  # keep division,
    annotations,
)
''', _FF.division | __future__.annotations.compiler_flag),
    ('from __future__ import (# comment\n    annotations,\n)', __future__.annotations.compiler_flag),
    ('from __future__ import ( # comment\n    annotations,\n)', __future__.annotations.compiler_flag),
    ('from __future__ import (\n    # comment\n    annotations,\n)', __future__.annotations.compiler_flag),
    ('from __future__ import division  # from __future__ import annotations', _FF.division),
    ('"""# Title"""; from __future__ import annotations', __future__.annotations.compiler_flag),
    ('example = "from __future__ import annotations  # example"', 0),
    ('# from __future__ import annotations', 0),
    ('from __future__ import division  # reason\nvalue = (', _FF.division),
    ('"""Docs\n# from __future__ import annotations\n"""\nfrom __future__ import division', _FF.division),
    ('s = """text # from __future__ import annotations\n"""', 0),
    ('s = f"""{1}\n# from __future__ import annotations\n"""', 0),
    ('s = """\nfrom __future__ import annotations\n"""', 0),
    ('x = """unterminated\nfrom __future__ import division  # reason, print_function', _FF.division),
    ('if True:\n    pass\n  pass\nfrom __future__ import division  # reason', _FF.division),
    (' )\n\0\nfrom __future__ import division  # reason, print_function', _FF.division),
])
def test_parse_future(source, result):
    fp = BytesIO(source.encode('latin-1'))
    flags = parse_future_flags(fp)
    assert flags == result
