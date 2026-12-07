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

import logging
import sys
from datetime import datetime
from io import BytesIO, StringIO

import pytest

from babel.messages import Catalog, Message, frontend, pofile


def test_join_locations():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('utils.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 utils.py:3
msgid "foo"
msgstr ""'''


def test_write_po_file_with_specified_charset():
    catalog = Catalog(charset='iso-8859-1')
    catalog.add('foo', 'äöü', locations=[('main.py', 1)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=False)
    po_file = buf.getvalue().strip()
    assert b'"Content-Type: text/plain; charset=iso-8859-1\\n"' in po_file
    assert 'msgstr "äöü"'.encode('iso-8859-1') in po_file


def test_duplicate_comments():
    catalog = Catalog()
    catalog.add('foo', auto_comments=['A comment'])
    catalog.add('foo', auto_comments=['A comment'])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#. A comment
msgid "foo"
msgstr ""'''


def test_wrap_long_lines():
    text = """Here's some text where
white space and line breaks matter, and should

not be removed

"""
    catalog = Catalog()
    catalog.add(text, locations=[('main.py', 1)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, no_location=True, omit_header=True,
                    width=42)
    assert buf.getvalue().strip() == b'''msgid ""
"Here's some text where\\n"
"white space and line breaks matter, and"
" should\\n"
"\\n"
"not be removed\\n"
"\\n"
msgstr ""'''


def test_wrap_long_lines_with_long_word():
    text = """Here's some text that
includesareallylongwordthatmightbutshouldnt throw us into an infinite loop
"""
    catalog = Catalog()
    catalog.add(text, locations=[('main.py', 1)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, no_location=True, omit_header=True,
                    width=32)
    assert buf.getvalue().strip() == b'''msgid ""
"Here's some text that\\n"
"includesareallylongwordthatmightbutshouldnt"
" throw us into an infinite "
"loop\\n"
msgstr ""'''


def test_wrap_long_lines_in_header():
    """
    Verify that long lines in the header comment are wrapped correctly.
    """
    catalog = Catalog(project='AReallyReallyLongNameForAProject',
                      revision_date=datetime(2007, 4, 1))
    buf = BytesIO()
    pofile.write_po(buf, catalog)
    assert b'\n'.join(buf.getvalue().splitlines()[:7]) == b'''\
# Translations template for AReallyReallyLongNameForAProject.
# Copyright (C) 2007 ORGANIZATION
# This file is distributed under the same license as the
# AReallyReallyLongNameForAProject project.
# FIRST AUTHOR <EMAIL@ADDRESS>, 2007.
#
#, fuzzy'''


def test_wrap_locations_with_hyphens():
    catalog = Catalog()
    catalog.add('foo', locations=[
        ('doupy/templates/base/navmenu.inc.html.py', 60),
    ])
    catalog.add('foo', locations=[
        ('doupy/templates/job-offers/helpers.html', 22),
    ])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#: doupy/templates/base/navmenu.inc.html.py:60
#: doupy/templates/job-offers/helpers.html:22
msgid "foo"
msgstr ""'''


def test_no_wrap_and_width_behaviour_on_comments():
    catalog = Catalog()
    catalog.add("Pretty dam long message id, which must really be big "
                "to test this wrap behaviour, if not it won't work.",
                locations=[("fake.py", n) for n in range(1, 30)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, width=None, omit_header=True)
    assert buf.getvalue().lower() == b"""\
#: fake.py:1 fake.py:2 fake.py:3 fake.py:4 fake.py:5 fake.py:6 fake.py:7
#: fake.py:8 fake.py:9 fake.py:10 fake.py:11 fake.py:12 fake.py:13 fake.py:14
#: fake.py:15 fake.py:16 fake.py:17 fake.py:18 fake.py:19 fake.py:20 fake.py:21
#: fake.py:22 fake.py:23 fake.py:24 fake.py:25 fake.py:26 fake.py:27 fake.py:28
#: fake.py:29
msgid "pretty dam long message id, which must really be big to test this wrap behaviour, if not it won't work."
msgstr ""

"""
    buf = BytesIO()
    pofile.write_po(buf, catalog, width=100, omit_header=True)
    assert buf.getvalue().lower() == b"""\
#: fake.py:1 fake.py:2 fake.py:3 fake.py:4 fake.py:5 fake.py:6 fake.py:7 fake.py:8 fake.py:9 fake.py:10
#: fake.py:11 fake.py:12 fake.py:13 fake.py:14 fake.py:15 fake.py:16 fake.py:17 fake.py:18 fake.py:19
#: fake.py:20 fake.py:21 fake.py:22 fake.py:23 fake.py:24 fake.py:25 fake.py:26 fake.py:27 fake.py:28
#: fake.py:29
msgid ""
"pretty dam long message id, which must really be big to test this wrap behaviour, if not it won't"
" work."
msgstr ""

"""


def test_pot_with_translator_comments():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)],
                auto_comments=['Comment About `foo`'])
    catalog.add('bar', locations=[('utils.py', 3)],
                user_comments=['Comment About `bar` with',
                               'multiple lines.'])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#. Comment About `foo`
#: main.py:1
msgid "foo"
msgstr ""

# Comment About `bar` with
# multiple lines.
#: utils.py:3
msgid "bar"
msgstr ""'''


def test_po_with_obsolete_message():
    catalog = Catalog()
    catalog.add('foo', 'Voh', locations=[('main.py', 1)])
    catalog.obsolete['bar'] = Message('bar', 'Bahr',
                                      locations=[('utils.py', 3)],
                                      user_comments=['User comment'])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#: main.py:1
msgid "foo"
msgstr "Voh"

# User comment
#~ msgid "bar"
#~ msgstr "Bahr"'''


def test_po_with_multiline_obsolete_message():
    catalog = Catalog()
    catalog.add('foo', 'Voh', locations=[('main.py', 1)])
    msgid = r"""Here's a message that covers
multiple lines, and should still be handled
correctly.
"""
    msgstr = r"""Here's a message that covers
multiple lines, and should still be handled
correctly.
"""
    catalog.obsolete[msgid] = Message(msgid, msgstr,
                                      locations=[('utils.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True)
    assert buf.getvalue().strip() == b'''#: main.py:1
msgid "foo"
msgstr "Voh"

#~ msgid ""
#~ "Here's a message that covers\\n"
#~ "multiple lines, and should still be handled\\n"
#~ "correctly.\\n"
#~ msgstr ""
#~ "Here's a message that covers\\n"
#~ "multiple lines, and should still be handled\\n"
#~ "correctly.\\n"'''


def test_po_with_obsolete_message_ignored():
    catalog = Catalog()
    catalog.add('foo', 'Voh', locations=[('main.py', 1)])
    catalog.obsolete['bar'] = Message('bar', 'Bahr',
                                      locations=[('utils.py', 3)],
                                      user_comments=['User comment'])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, ignore_obsolete=True)
    assert buf.getvalue().strip() == b'''#: main.py:1
msgid "foo"
msgstr "Voh"'''


def test_po_with_previous_msgid():
    catalog = Catalog()
    catalog.add('foo', 'Voh', locations=[('main.py', 1)],
                previous_id='fo')
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_previous=True)
    assert buf.getvalue().strip() == b'''#: main.py:1
#| msgid "fo"
msgid "foo"
msgstr "Voh"'''


def test_po_with_previous_msgid_plural():
    catalog = Catalog()
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'),
                locations=[('main.py', 1)], previous_id=('fo', 'fos'))
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_previous=True)
    assert buf.getvalue().strip() == b'''#: main.py:1
#| msgid "fo"
#| msgid_plural "fos"
msgid "foo"
msgid_plural "foos"
msgstr[0] "Voh"
msgstr[1] "Voeh"'''


def test_sorted_po():
    catalog = Catalog()
    catalog.add('bar', locations=[('utils.py', 3)],
                user_comments=['Comment About `bar` with',
                               'multiple lines.'])
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'),
                locations=[('main.py', 1)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, sort_output=True)
    value = buf.getvalue().strip()
    assert b'''\
# Comment About `bar` with
# multiple lines.
#: utils.py:3
msgid "bar"
msgstr ""

#: main.py:1
msgid "foo"
msgid_plural "foos"
msgstr[0] "Voh"
msgstr[1] "Voeh"''' in value
    assert value.find(b'msgid ""') < value.find(b'msgid "bar"') < value.find(b'msgid "foo"')


def test_sorted_po_context():
    catalog = Catalog()
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'),
                locations=[('main.py', 1)],
                context='there')
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'),
                locations=[('main.py', 1)])
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'),
                locations=[('main.py', 1)],
                context='here')
    buf = BytesIO()
    pofile.write_po(buf, catalog, sort_output=True)
    value = buf.getvalue().strip()
    # We expect the foo without ctx, followed by "here" foo and "there" foo
    assert b'''\
#: main.py:1
msgid "foo"
msgid_plural "foos"
msgstr[0] "Voh"
msgstr[1] "Voeh"

#: main.py:1
msgctxt "here"
msgid "foo"
msgid_plural "foos"
msgstr[0] "Voh"
msgstr[1] "Voeh"

#: main.py:1
msgctxt "there"
msgid "foo"
msgid_plural "foos"
msgstr[0] "Voh"
msgstr[1] "Voeh"''' in value


def test_file_sorted_po():
    catalog = Catalog()
    catalog.add('bar', locations=[('utils.py', 3)])
    catalog.add(('foo', 'foos'), ('Voh', 'Voeh'), locations=[('main.py', 1)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, sort_by_file=True)
    value = buf.getvalue().strip()
    assert value.find(b'main.py') < value.find(b'utils.py')


def test_file_with_no_lineno():
    catalog = Catalog()
    catalog.add('bar', locations=[('utils.py', None)],
                user_comments=['Comment About `bar` with',
                               'multiple lines.'])
    buf = BytesIO()
    pofile.write_po(buf, catalog, sort_output=True)
    value = buf.getvalue().strip()
    assert b'''\
# Comment About `bar` with
# multiple lines.
#: utils.py
msgid "bar"
msgstr ""''' in value


def test_silent_location_fallback():
    buf = BytesIO(b'''\
#: broken_file.py
msgid "missing line number"
msgstr ""

#: broken_file.py:broken_line_number
msgid "broken line number"
msgstr ""''')
    catalog = pofile.read_po(buf)
    assert catalog['missing line number'].locations == [('broken_file.py', None)]
    assert catalog['broken line number'].locations == []


def test_include_lineno():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('utils.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 utils.py:3
msgid "foo"
msgstr ""'''


def test_no_include_lineno():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('main.py', 2)])
    catalog.add('foo', locations=[('utils.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=False)
    assert buf.getvalue().strip() == b'''#: main.py utils.py
msgid "foo"
msgstr ""'''


def test_white_space_in_location():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('utils b.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 \xe2\x81\xa8utils b.py\xe2\x81\xa9:3
msgid "foo"
msgstr ""'''


def test_white_space_in_location_already_enclosed():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('\u2068utils b.py\u2069', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 \xe2\x81\xa8utils b.py\xe2\x81\xa9:3
msgid "foo"
msgstr ""'''


def test_tab_in_location():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('utils\tb.py', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 \xe2\x81\xa8utils        b.py\xe2\x81\xa9:3
msgid "foo"
msgstr ""'''


def test_tab_in_location_already_enclosed():
    catalog = Catalog()
    catalog.add('foo', locations=[('main.py', 1)])
    catalog.add('foo', locations=[('\u2068utils\tb.py\u2069', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True)
    assert buf.getvalue().strip() == b'''#: main.py:1 \xe2\x81\xa8utils        b.py\xe2\x81\xa9:3
msgid "foo"
msgstr ""'''


def test_wrap_with_enclosed_file_locations():
    # Ensure that file names containing white space are not wrapped regardless of the --width parameter
    catalog = Catalog()
    catalog.add('foo', locations=[('\u2068test utils.py\u2069', 1)])
    catalog.add('foo', locations=[('\u2068test utils.py\u2069', 3)])
    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, include_lineno=True, width=1)
    assert buf.getvalue().strip() == b'''#: \xe2\x81\xa8test utils.py\xe2\x81\xa9:1
#: \xe2\x81\xa8test utils.py\xe2\x81\xa9:3
msgid "foo"
msgstr ""'''


def test_explicit_plural_forms_survive_without_a_locale():
    """Plural forms declared in the header must not need a locale to survive."""
    catalog = pofile.read_po(StringIO(
        'msgid ""\n'
        'msgstr ""\n'
        '"Content-Type: text/plain; charset=utf-8\\n"\n'
        '"Plural-Forms: nplurals=3; plural=(n % 9 == 2 ? 2 : n % 21 == 4 ? 0 : 1)\\n"\n'
        '\n'
        'msgid "file"\n'
        'msgid_plural "files"\n'
        'msgstr[0] "flerb"\n'
        'msgstr[1] "flöäarb"\n'
        'msgstr[2] "flirblurb"\n',
    ))
    assert catalog.locale is None
    assert catalog.num_plurals == 3

    buf = BytesIO()
    pofile.write_po(buf, catalog)
    content = buf.getvalue().decode()
    assert 'Plural-Forms: nplurals=3' in content
    assert 'msgstr[2] "flirblurb"' in content
    assert pofile.read_po(StringIO(content)).num_plurals == 3  # roundtrip test


def test_a_template_declares_no_plural_forms():
    """Reading `num_plurals` must not make a locale-less catalog claim plural forms."""
    catalog = Catalog()
    catalog.add(('file', 'files'))
    assert catalog.num_plurals == 2

    buf = BytesIO()
    pofile.write_po(buf, catalog)
    assert 'Plural-Forms' not in buf.getvalue().decode()


def test_generate_po_without_conflict_support():
    """`generate_po` accepts catalog-like objects that predate conflict tracking."""
    catalog = Catalog(locale='de')
    catalog.add('hello', string='Hallo')
    del catalog._conflicts

    buf = BytesIO()
    pofile.write_po(buf, catalog)
    assert 'msgstr "Hallo"' in buf.getvalue().decode()


@pytest.mark.parametrize(
    ('width', 'msgstr'),
    [
        (120, 'word ' * 22 + '12345'),
        (76, 'word ' * 13 + '123456'),
    ],
)
def test_wrap_long_msgstr_accounting_for_keyword_prefix(width, msgstr):
    """Single-line msgstr exceeding width only with 'msgstr ' must wrap (#1266)."""
    assert len(pofile.escape(msgstr)) <= width
    assert len('msgstr ') + len(pofile.escape(msgstr)) > width

    catalog = Catalog()
    catalog.add('short key', msgstr)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    assert 'msgstr ""\n"' in text
    for line in text.splitlines():
        assert len(line) <= width

    restored = pofile.read_po(StringIO(text))
    assert restored['short key'].string == msgstr


@pytest.mark.parametrize('width', [76, 120])
def test_wrap_msgstr_exact_width_boundary(width):
    prefix_overhead = len('msgstr ') + 2  # keyword + space + surrounding quotes
    fitting = 'a' * (width - prefix_overhead)
    overflowing = 'a' * (width - prefix_overhead + 1)

    catalog = Catalog()
    catalog.add('fit', fitting)
    catalog.add('overflow', overflowing)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    assert f'msgstr "{fitting}"\n' in text
    assert f'msgstr ""\n"{overflowing}"\n' in text

    restored = pofile.read_po(StringIO(text))
    assert restored['fit'].string == fitting
    assert restored['overflow'].string == overflowing


def test_wrap_accounts_for_all_keywords_and_obsolete_entries():
    width = 76
    catalog = Catalog(locale='en')

    # Exact-overflow content for each keyword: len(prefix) + 2 + len(val) == width + 1
    ctx_val = 'c' * (width - len('msgctxt ') - 2 + 1)
    id_val = 'i' * (width - len('msgid ') - 2 + 1)
    plural_val = 'p' * (width - len('msgid_plural ') - 2 + 1)
    str0_val = '0' * (width - len('msgstr[0] ') - 2 + 1)
    str1_val = '1' * (width - len('msgstr[1] ') - 2 + 1)
    catalog.add((id_val, plural_val), (str0_val, str1_val), context=ctx_val)

    obs_ctx = 'x' * (width - len('#~ msgctxt ') - 2 + 1)
    obs_id = 'y' * (width - len('#~ msgid ') - 2 + 1)
    obs_str = 'z' * (width - len('#~ msgstr ') - 2 + 1)
    catalog.obsolete[catalog._key_for(obs_id, obs_ctx)] = Message(
        obs_id,
        obs_str,
        context=obs_ctx,
    )

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    assert f'msgctxt ""\n"{ctx_val}"\n' in text
    assert f'msgid ""\n"{id_val}"\n' in text
    assert f'msgid_plural ""\n"{plural_val}"\n' in text
    assert f'msgstr[0] ""\n"{str0_val}"\n' in text
    assert f'msgstr[1] ""\n"{str1_val}"\n' in text

    assert f'#~ msgctxt ""\n#~ "{obs_ctx}"\n' in text
    assert f'#~ msgid ""\n#~ "{obs_id}"\n' in text
    assert f'#~ msgstr ""\n#~ "{obs_str}"\n' in text

    for line in text.splitlines():
        assert len(line) <= width

    restored = pofile.read_po(StringIO(text), locale='en')
    assert restored.get((id_val, plural_val), context=ctx_val).string == (str0_val, str1_val)
    obs_msg = restored.obsolete[restored._key_for(obs_id, obs_ctx)]
    assert obs_msg.id == obs_id
    assert obs_msg.string == obs_str
    assert obs_msg.context == obs_ctx


def test_wrap_obsolete_multiline_counts_prefix_once_per_line():
    width = 40
    catalog = Catalog()
    # Words are short enough that 5 words fit on one '#~ "..."' line (5 + 31 = 36 < 40)
    # when prefixlen=3 is counted once per line rather than once per chunk.
    obs_text = 'alpha beta gamma delta epsilon zeta eta theta'
    catalog.obsolete['obs'] = Message('obs', obs_text)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    lines = text.strip().splitlines()
    for line in lines:
        assert line.startswith('#~ ')
        assert len(line) <= width

    assert '#~ "alpha beta gamma delta epsilon "\n' in text

    restored = pofile.read_po(StringIO(text))
    assert restored.obsolete['obs'].string == obs_text


def test_wrap_conflict_entries_at_custom_width():
    width = 50
    catalog = Catalog(locale='en')
    long_id = 'c' * 45  # len('msgid ') + 2 + 45 = 53 > 50
    msg1 = catalog.add(long_id, 'first translation with several words to wrap cleanly')
    msg2 = Message(long_id, 'second translation that also exceeds fifty chars')
    catalog.add_conflict(msg1, 'a.po', 'p', '1')
    catalog.add_conflict(msg2, 'b.po', 'p', '2')

    plural_id = ('one item', 'many items')
    pmsg1 = catalog.add(
        plural_id,
        (
            'one first item translation with enough words to wrap',
            'many first items translation with enough words to wrap',
        ),
    )
    pmsg2 = Message(
        plural_id,
        (
            'one second item translation with enough words to wrap',
            'many second items translation with enough words to wrap',
        ),
    )
    catalog.add_conflict(pmsg1, 'a.po', 'p', '1')
    catalog.add_conflict(pmsg2, 'b.po', 'p', '2')

    text = ''.join(pofile.generate_po(catalog, omit_header=True, width=width))
    assert pofile.CONFLICT_MARKER in text
    assert f'msgid ""\n"{long_id}"\n' in text
    for line in text.splitlines():
        if line:
            assert len(line) <= width


@pytest.mark.parametrize('width', [None, 0, -1])
def test_disable_wrapping_with_non_positive_or_none_width(width):
    catalog = Catalog()
    long_id = 'i' * 120
    long_str = 's' * 120
    first_part = 'first ' * 20
    second_part = 'second ' * 20
    multiline = f'{first_part}\n{second_part}'
    catalog.add(long_id, long_str)
    catalog.add('multi', multiline)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    assert f'msgid "{long_id}"\n' in text
    assert f'msgstr "{long_str}"\n' in text
    assert f'"{first_part}\\n"\n' in text
    assert f'"{second_part}"\n' in text

    restored = pofile.read_po(StringIO(text))
    assert restored[long_id].string == long_str
    assert restored['multi'].string == multiline


@pytest.mark.parametrize('width', [10, 15])
def test_wrap_small_width_with_spaces_and_long_words(width):
    catalog = Catalog()
    spaced = 'one two three four five six'
    unbreakable = 'supercalifragilisticexpialidocious'
    catalog.add('spaced', spaced)
    catalog.add('u', unbreakable)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    assert f'msgstr ""\n"{unbreakable}"\n' in text
    for line in text.splitlines():
        if unbreakable not in line:
            assert len(line) <= width

    restored = pofile.read_po(StringIO(text))
    assert restored['spaced'].string == spaced
    assert restored['u'].string == unbreakable


def test_wrap_escaped_characters_near_width_boundary():
    width = 76
    catalog = Catalog()
    # 65 raw chars + '\t' (escaped as 2 chars) = 67 escaped content chars -> 7 + 2 + 67 == 76
    fits_tab = 'a' * 65 + '\t'
    # 66 raw chars + '"' (escaped as 2 chars) = 68 escaped content chars -> 7 + 2 + 68 == 77
    wraps_quote = 'a' * 66 + '"'
    # 66 raw chars + '\\' (escaped as 2 chars) = 68 escaped content chars -> 7 + 2 + 68 == 77
    wraps_backslash = 'a' * 66 + '\\'
    # Trailing newline at boundary: 65 + '\n' -> 76 (fits); 66 + '\n' -> 77 (wraps cleanly)
    fits_nl = 'a' * 65 + '\n'
    wraps_nl = 'a' * 66 + '\n'

    catalog.add('fits_tab', fits_tab)
    catalog.add('wraps_quote', wraps_quote)
    catalog.add('wraps_backslash', wraps_backslash)
    catalog.add('fits_nl', fits_nl)
    catalog.add('wraps_nl', wraps_nl)

    buf = BytesIO()
    pofile.write_po(buf, catalog, omit_header=True, width=width)
    text = buf.getvalue().decode('utf-8')

    fits_tab_escaped = 'a' * 65 + '\\t'
    wraps_quote_escaped = 'a' * 66 + '\\"'
    wraps_backslash_escaped = 'a' * 66 + '\\\\'
    fits_nl_escaped = 'a' * 65 + '\\n'
    wraps_nl_escaped = 'a' * 66 + '\\n'

    assert f'msgstr "{fits_tab_escaped}"\n' in text
    assert f'msgstr ""\n"{wraps_quote_escaped}"\n' in text
    assert f'msgstr ""\n"{wraps_backslash_escaped}"\n' in text
    assert f'msgstr "{fits_nl_escaped}"\n' in text
    assert f'msgstr ""\n"{wraps_nl_escaped}"\n' in text

    for line in text.splitlines():
        assert len(line) <= width

    restored = pofile.read_po(StringIO(text))
    assert restored['fits_tab'].string == fits_tab
    assert restored['wraps_quote'].string == wraps_quote
    assert restored['wraps_backslash'].string == wraps_backslash
    assert restored['fits_nl'].string == fits_nl
    assert restored['wraps_nl'].string == wraps_nl


def test_cli_width_wraps_long_msgstr(tmp_path, monkeypatch):
    pot_path = tmp_path / 'messages.pot'
    po_path = tmp_path / 'en.po'
    long_msgstr = 'word ' * 22 + '12345'  # 115 chars: fits in 120 alone, exceeds with 'msgstr '

    pot_catalog = Catalog()
    pot_catalog.add('greeting', '')
    pot_path.write_bytes(b''.join(
        line.encode('utf-8') for line in pofile.generate_po(pot_catalog)
    ))

    po_catalog = Catalog(locale='en')
    po_catalog.add('greeting', long_msgstr)
    po_path.write_bytes(b''.join(
        line.encode('utf-8') for line in pofile.generate_po(po_catalog, width=None)
    ))

    log = logging.getLogger('babel')
    old_handlers = log.handlers[:]
    monkeypatch.setattr(sys, 'argv', ['pybabel'])
    try:
        frontend.CommandLineInterface().run([
            'pybabel',
            'update',
            '--width',
            '120',
            '-l',
            'en',
            '-o',
            str(po_path),
            '-i',
            str(pot_path),
        ])
    finally:
        log.handlers[:] = old_handlers

    updated_text = po_path.read_text(encoding='utf-8')
    assert 'msgstr ""\n"' in updated_text
    for line in updated_text.splitlines():
        if line.startswith(('msgid ', 'msgstr ', '"')):
            assert len(line) <= 120

    restored = pofile.read_po(StringIO(updated_text), locale='en')
    assert restored['greeting'].string == long_msgstr
