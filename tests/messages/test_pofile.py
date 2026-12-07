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

from io import BytesIO, StringIO

import pytest

from babel.core import Locale
from babel.messages import pofile
from babel.messages.catalog import Catalog
from babel.messages.pofile import _enclose_filename_if_necessary, _extract_locations


@pytest.mark.parametrize(
    ('prefix', 'attribute'),
    [('#.', 'auto_comments'), ('#', 'user_comments')],
)
@pytest.mark.parametrize('obsolete', [False, True])
def test_read_po_preserves_repeated_comment_lines(prefix, attribute, obsolete):
    comments = ['KEY:', 'first.long.key', 'KEY:', 'second.long.key']
    source = '\n'.join(f'{prefix} {line}' for line in comments) + '\n'
    message_prefix = '#~ ' if obsolete else ''
    source += f'{message_prefix}msgid "Example"\n{message_prefix}msgstr ""\n'

    catalog = pofile.read_po(StringIO(source))
    message = catalog.obsolete['Example'] if obsolete else catalog['Example']
    assert getattr(message, attribute) == comments


@pytest.mark.parametrize('attribute', ['auto_comments', 'user_comments'])
def test_wrapped_comments_roundtrip(attribute):
    catalog = Catalog()
    comments = ['KEY: ' + 'foo.' * 20, 'KEY: ' + 'bar.' * 20]
    catalog.add('Example', **{attribute: comments})
    first = BytesIO()
    pofile.write_po(first, catalog, omit_header=True)
    first.seek(0)

    restored = pofile.read_po(first)
    second = BytesIO()
    pofile.write_po(second, restored, omit_header=True)
    assert second.getvalue() == first.getvalue()


def test_enclosed_filenames_in_location_comment():
    catalog = Catalog()
    catalog.add("foo", lineno=2, locations=[("main 1.py", 1)], string="")
    catalog.add("bar", lineno=6, locations=[("other.py", 2)], string="")
    catalog.add("baz", lineno=10, locations=[("main 1.py", 3), ("other.py", 4)], string="")
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    buf.seek(0)
    catalog2 = pofile.read_po(buf)
    assert True is catalog.is_identical(catalog2)


@pytest.mark.parametrize('include_lineno', [False, True])
@pytest.mark.parametrize(
    ('locations', 'with_lines', 'without_lines'),
    [
        ([], '', ''),
        ([('b.py', 2), ('a.py', 1), ('a.py', 2), ('b.py', 2)],
         'a.py:1 a.py:2 b.py:2', 'a.py b.py'),
        ([('main.py', 0), ('main.py', None), ('main.py', -1), ('main.py', 2)],
         'main.py main.py:-1 main.py:2', 'main.py'),
        ([('src/account settings.py', 2), ('src/Übersicht.py', 3)],
         '\u2068src/account settings.py\u2069:2 src/Übersicht.py:3',
         '\u2068src/account settings.py\u2069 src/Übersicht.py'),
    ],
)
def test_generate_po_location_order_and_duplicates(locations, with_lines, without_lines, include_lineno):
    catalog = Catalog()
    message = catalog.add('Save', 'Speichern', locations=locations)
    before = message.locations[:]

    lines = list(pofile.generate_po(catalog, omit_header=True, width=10000, include_lineno=include_lineno))

    expected = with_lines if include_lineno else without_lines
    assert [line for line in lines if line.startswith('#:')] == (
        [f'#: {expected}\n'] if expected else []
    )
    assert message.locations == before


def test_generate_po_locations_when_sorting_fails():
    class UnsortableFilename(str):
        def __lt__(self, other):
            raise TypeError('cannot sort filenames')

    catalog = Catalog()
    catalog.add('Save', 'Speichern', locations=[
        (UnsortableFilename('z.py'), 4), (UnsortableFilename('a.py'), 2),
    ])

    lines = list(pofile.generate_po(catalog, omit_header=True))

    assert '#: z.py:4 a.py:2\n' in lines


def test_unescape():
    escaped = '"Say:\\n  \\"hello, world!\\"\\n"'
    unescaped = 'Say:\n  "hello, world!"\n'
    assert unescaped != escaped
    assert unescaped == pofile.unescape(escaped)


def test_unescape_of_quoted_newline():
    # regression test for #198
    assert pofile.unescape(r'"\\n"') == '\\n'


def test_unescape_of_c_escapes():
    # GNU xgettext and msgcat write these control characters as C escapes
    assert pofile.unescape(r'"\a\b\f\n\r\t\v"') == '\a\b\f\n\r\t\v'


def test_read_po_unescapes_vertical_tab():
    buf = StringIO(r'''
msgid "col1\vcol2"
msgstr "Spalte1\vSpalte2"
''')
    catalog = pofile.read_po(buf)
    assert catalog.get('col1\vcol2').string == 'Spalte1\vSpalte2'


def test_denormalize_on_msgstr_without_empty_first_line():
    # handle irregular multi-line msgstr (no "" as first line)
    # gracefully (#171)
    msgstr = '"multi-line\\n"\n" translation"'
    expected_denormalized = 'multi-line\n translation'

    assert expected_denormalized == pofile.denormalize(msgstr)
    assert expected_denormalized == pofile.denormalize(f'""\n{msgstr}')


@pytest.mark.parametrize(
    ("line", "locations"),
    [
        ("\u2068file1.po\u2069", ["file1.po"]),
        ("file1.po \u2068file 2.po\u2069 file3.po", ["file1.po", "file 2.po", "file3.po"]),
        (
            "file1.po:1 \u2068file 2.po\u2069:2 file3.po:3",
            ["file1.po:1", "file 2.po:2", "file3.po:3"],
        ),
        (
            "\u2068file1.po\u2069:1 \u2068file\t2.po\u2069:2 file3.po:3",
            ["file1.po:1", "file\t2.po:2", "file3.po:3"],
        ),
        ("file1.po  file2.po", ["file1.po", "file2.po"]),
        ("file1.po \u2068\u2069 file2.po", ["file1.po", "file2.po"]),
    ],
)
def test_extract_locations_valid_location_comment(line, locations):
    assert locations == _extract_locations(line)


@pytest.mark.parametrize(
    "line",
    [
        "\u2068file 1.po",
        "file 1.po\u2069",
        "\u2069file 1.po\u2068",
        "\u2068file 1.po:1 \u2068file 2.po\u2069:2",
        "\u2068file 1.po\u2069:1 file 2.po\u2069:2",
    ],
)
def test_extract_locations_invalid_location_comment(line):
    with pytest.raises(ValueError):
        _extract_locations(line)


@pytest.mark.parametrize(
    "filename",
    [
        "file.po",
        "file_a.po",
        "file-a.po",
        "file\n.po",
        "\u2068file.po\u2069",
        "\u2068file a.po\u2069",
    ],
)
def test_enclose_filename_if_necessary_no_change(filename):
    assert filename == _enclose_filename_if_necessary(filename)


@pytest.mark.parametrize(
    "filename",
    [
        "file a.po",
        "file\ta.po",
    ],
)
def test_enclose_filename_if_necessary_enclosed(filename):
    assert "\u2068" + filename + "\u2069" == _enclose_filename_if_necessary(filename)


def test_unknown_language_roundtrip():
    buf = StringIO(r'''
msgid ""
msgstr ""
"Language: sr_SP\n"''')
    catalog = pofile.read_po(buf)
    assert catalog.locale_identifier == 'sr_SP'
    assert not catalog.locale
    buf = BytesIO()
    pofile.write_po(buf, catalog)
    assert 'sr_SP' in buf.getvalue().decode()


def test_unknown_language_write():
    catalog = Catalog(locale='sr_SP')
    assert catalog.locale_identifier == 'sr_SP'
    assert not catalog.locale
    buf = BytesIO()
    pofile.write_po(buf, catalog)
    assert 'sr_SP' in buf.getvalue().decode()


def test_iterable_of_strings():
    """
    Test we can parse from an iterable of strings.
    """
    catalog = pofile.read_po(['msgid "foo"', 'msgstr "Voh"'], locale="en_US")
    assert catalog.locale == Locale("en", "US")
    assert catalog.get("foo").string == "Voh"


@pytest.mark.parametrize("order", [1, -1])
def test_iterable_of_mismatching_strings(order):
    # Mixing and matching byteses and strs in the same read_po call is not allowed.
    with pytest.raises(Exception):  # noqa: B017 (will raise either TypeError or AttributeError)
        pofile.read_po(['msgid "foo"', b'msgstr "Voh"'][::order])


def test_issue_1087():
    buf = StringIO(r'''
msgid ""
msgstr ""
"Language: \n"
''')
    assert pofile.read_po(buf).locale is None


@pytest.mark.parametrize("case", ['msgid "foo"', 'msgid "foo"\nmsgid_plural "foos"'])
@pytest.mark.parametrize("abort_invalid", [False, True])
def test_issue_1134(case: str, abort_invalid: bool):
    buf = StringIO(case)

    if abort_invalid:
        # Catalog not created, aborted with PoFileError
        with pytest.raises(pofile.PoFileError, match="missing msgstr for msgid 'foo' on 0"):
            pofile.read_po(buf, abort_invalid=True)
    else:
        # Catalog is created with warning, no abort
        output = pofile.read_po(buf)
        assert len(output) == 1
        assert output["foo"].string in ((''), ('', ''))


@pytest.mark.parametrize(
    ('first_line_prefix', 'width'),
    [
        ('msgid ', 76),
        ('msgstr ', 76),
        ('msgctxt ', 76),
        ('msgid_plural ', 76),
        ('msgstr[0] ', 76),
        ('msgstr ', 40),
    ],
)
def test_normalize_first_line_prefix_boundary(first_line_prefix, width):
    fitting = 'a' * (width - len(first_line_prefix) - 2)
    overflowing = 'a' * (width - len(first_line_prefix) - 1)

    assert pofile.normalize(fitting, width=width, first_line_prefix=first_line_prefix) == f'"{fitting}"'
    assert pofile.normalize(
        overflowing,
        width=width,
        first_line_prefix=first_line_prefix,
    ) == f'""\n"{overflowing}"'


def test_normalize_obsolete_prefix_counted_once_per_line():
    text = 'alpha beta gamma delta epsilon zeta eta theta'
    result = pofile.normalize(
        text,
        prefix='#~ ',
        width=40,
        first_line_prefix='#~ msgstr ',
    )
    lines = result.splitlines()
    assert lines[0] == '""'
    for line in lines[1:]:
        assert line.startswith('#~ "')
        assert len(line) <= 40
    # 5 + 31 = 36 < 40, whereas + 4 ('zeta') = 40 (not < 40)
    assert lines[1] == '#~ "alpha beta gamma delta epsilon "'


@pytest.mark.parametrize('width', [None, 0, -5])
def test_normalize_disabled_wrapping(width):
    single = 'x' * 120
    assert pofile.normalize(single, width=width, first_line_prefix='msgstr ') == f'"{single}"'

    multi = 'first ' * 20 + '\n' + 'second ' * 20
    normalized = pofile.normalize(multi, prefix='#~ ', width=width, first_line_prefix='#~ msgstr ')
    expected_first = 'first ' * 20
    expected_second = 'second ' * 20
    assert normalized == f'""\n#~ "{expected_first}\\n"\n#~ "{expected_second}"'


def test_normalize_single_unbreakable_word_width_76_vs_1():
    word = 'x' * 100
    assert pofile.normalize(word, width=76, first_line_prefix='msgstr ') == f'""\n"{word}"'
    assert pofile.normalize('foo', width=1, first_line_prefix='msgid ') == '"foo"'
    assert pofile.normalize('', width=1, first_line_prefix='msgid ') == '""'


@pytest.mark.parametrize(
    ('text', 'width', 'first_line_prefix', 'expected'),
    [
        ('hello   ', 76, 'msgstr ', '"hello   "'),
        ('hello   ', 12, 'msgstr ', '""\n"hello   "'),
        ('a' * 66 + '\n', 76, 'msgstr ', '""\n"' + 'a' * 66 + '\\n"'),
        ('alpha beta\n', 12, 'msgstr ', '""\n"alpha "\n"beta\\n"'),
        ('  hello world  ', 12, 'msgstr ', '""\n"  hello "\n"world  "'),
    ],
)
def test_normalize_trailing_whitespace_and_newlines(text, width, first_line_prefix, expected):
    assert pofile.normalize(text, width=width, first_line_prefix=first_line_prefix) == expected


@pytest.mark.parametrize(
    'text',
    [
        '',
        'a',
        'hello world',
        'say "hi"\t\\there',
        'a' * 67,
        'a' * 68,
        'a' * 74,
        'a' * 100,
        'a' * 66 + '\n',
        '  leading and trailing  ',
        'line1\nline2\n',
        'line1\n\nline3\n',
        'word ' * 25,
        'supercalifragilisticexpialidocious',
    ],
)
@pytest.mark.parametrize('width', [1, 10, 15, 40, 76, 120, None, 0, -5])
@pytest.mark.parametrize('first_line_prefix', [None, 'msgid ', 'msgstr ', 'msgid_plural '])
def test_normalize_denormalize_roundtrip(text, width, first_line_prefix):
    normalized = pofile.normalize(text, width=width, first_line_prefix=first_line_prefix)
    assert pofile.denormalize(normalized) == text


@pytest.mark.parametrize(
    'text',
    [
        '',
        'short',
        'a' * 65,
        'a' * 66,
        'alpha beta gamma delta epsilon zeta eta theta',
        'line1\nline2\n',
    ],
)
@pytest.mark.parametrize('width', [15, 40, 76, None, 0])
def test_normalize_denormalize_obsolete_prefix_roundtrip(text, width):
    normalized = pofile.normalize(
        text,
        prefix='#~ ',
        width=width,
        first_line_prefix='#~ msgstr ',
    )
    if '\n' in normalized:
        stripped = '\n'.join(
            line.removeprefix('#~ ') if idx > 0 else line
            for idx, line in enumerate(normalized.splitlines())
        )
    else:
        stripped = normalized
    assert pofile.denormalize(stripped) == text
