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

import sys
from io import BytesIO, StringIO

import pytest

from babel.messages import extract


def test_invalid_filter():
    buf = BytesIO(b"""\
msg1 = _(i18n_arg.replace(r'\"', '"'))
msg2 = ungettext(i18n_arg.replace(r'\"', '"'), multi_arg.replace(r'\"', '"'), 2)
msg3 = ungettext("Babel", multi_arg.replace(r'\"', '"'), 2)
msg4 = ungettext(i18n_arg.replace(r'\"', '"'), "Babels", 2)
msg5 = ungettext('bunny', 'bunnies', random.randint(1, 2))
msg6 = ungettext(arg0, 'bunnies', random.randint(1, 2))
msg7 = _(hello.there)
msg8 = gettext('Rabbit')
msg9 = gettext(dict['key'])
msg10 = gettext(dict['key1']['key2'])
msg11 = [_('text')]
msg12 = dgettext('wiki', model.addPage())
msg13 = dngettext(domain, 'Page', 'Pages', 3)
""")
    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert messages == [
        (5, ('bunny', 'bunnies'), [], None),
        (8, 'Rabbit', [], None),
        (11, 'text', [], None),
        (13, ('Page', 'Pages'), [], None),
    ]


def test_invalid_extract_method():
    buf = BytesIO(b'')
    with pytest.raises(ValueError):
        list(extract.extract('spam', buf))


def test_different_signatures():
    buf = BytesIO(b"""
foo = _('foo', 'bar')
n = ngettext('hello', 'there', n=3)
n = ngettext(n=3, 'hello', 'there')
n = ngettext(n=3, *messages)
n = ngettext()
n = ngettext('foo')
""")
    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert len(messages) == 2
    assert messages[0][1] == 'foo'
    assert messages[1][1] == ('hello', 'there')


def test_empty_string_msgid():
    buf = BytesIO(b"""\
msg = _('')
""")
    stderr = sys.stderr
    sys.stderr = StringIO()
    try:
        messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
        assert messages == []
        assert 'warning: Empty msgid.' in sys.stderr.getvalue()
    finally:
        sys.stderr = stderr


def test_warn_if_empty_string_msgid_found_in_context_aware_extraction_method():
    buf = BytesIO(b"\nmsg = pgettext('ctxt', '')\n")
    stderr = sys.stderr
    sys.stderr = StringIO()
    try:
        messages = extract.extract('python', buf)
        assert list(messages) == []
        assert 'warning: Empty msgid.' in sys.stderr.getvalue()
    finally:
        sys.stderr = stderr


def test_extract_allows_callable():
    def arbitrary_extractor(fileobj, keywords, comment_tags, options):
        return [(1, None, (), ())]

    for x in extract.extract(arbitrary_extractor, BytesIO(b"")):
        assert x[0] == 1


def test_future():
    buf = BytesIO(rb"""
# -*- coding: utf-8 -*-
from __future__ import unicode_literals
nbsp = _('\xa0')
""")
    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert messages[0][1] == '\xa0'


def test_f_strings():
    buf = BytesIO(rb"""
t1 = _('foobar')
t2 = _(f'spameggs' f'feast')  # should be extracted; constant parts only
t2 = _(f'spameggs' 'kerroshampurilainen')  # should be extracted (mixing f with no f)
t3 = _(f'''whoa! a '''  # should be extracted (continues on following lines)
f'flying shark'
'... hello'
)
t4 = _(f'spameggs {t1}')  # should not be extracted
""")
    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert len(messages) == 4
    assert messages[0][1] == 'foobar'
    assert messages[1][1] == 'spameggsfeast'
    assert messages[2][1] == 'spameggskerroshampurilainen'
    assert messages[3][1] == 'whoa! a flying shark... hello'


def test_f_strings_non_utf8():
    buf = BytesIO(b"""
# -- coding: latin-1 --
t2 = _(f'\xe5\xe4\xf6' f'\xc5\xc4\xd6')
""")
    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert len(messages) == 1
    assert messages[0][1] == 'åäöÅÄÖ'


def test_warn_if_f_string_with_substitutions_is_skipped(capsys):
    """An f-string that interpolates values cannot be translated, so it is
    skipped. Skipping it silently loses the message, so warn about it.
    """
    buf = BytesIO(b"\nmsg = _(f'Hello {name}')\n")

    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))

    assert messages == []
    assert 'warning: Skipping f-string with substitutions' in capsys.readouterr().err


def test_no_warning_for_f_string_without_substitutions(capsys):
    """A constant f-string is extracted as usual and must not warn."""
    buf = BytesIO(b"\nmsg = _(f'spam' f'eggs')\n")

    messages = list(extract.extract('python', buf, extract.DEFAULT_KEYWORDS, [], {}))

    assert [message[1] for message in messages] == ['spameggs']
    assert 'Skipping f-string' not in capsys.readouterr().err


def test_issue_1195():
    buf = BytesIO(b"""
foof = {
    'test_string': StringWithMeta(
        # NOTE: Text describing a test string
        string=_(
            'Text string that is on a new line'
        ),
    ),
}
""")
    messages = list(extract.extract('python', buf, {'_': None}, ["NOTE"], {}))
    message = messages[0]
    assert message[0] in (5, 6)  # Depends on whether #1126 is in
    assert message[1] == 'Text string that is on a new line'
    assert message[2] == ['NOTE: Text describing a test string']


def test_issue_1195_2():
    buf = BytesIO(b"""
# NOTE: This should still be considered, even if
#       the text is far away
foof = _(









            'Hey! Down here!')
""")
    messages = list(extract.extract('python', buf, {'_': None}, ["NOTE"], {}))
    message = messages[0]
    assert message[1] == 'Hey! Down here!'
    assert message[2] == [
        'NOTE: This should still be considered, even if',
        'the text is far away',
    ]


def test_extract_byte_string_does_not_crash():
    """Byte strings like _(b'foo') should be skipped without crashing."""
    buf = BytesIO(b"""\
_(b'foo')
_('hello')
_(b"bar")
_('world')
""")
    messages = list(extract.extract('python', buf, {'_': None}, [], {}))
    assert len(messages) == 2
    assert messages[0][1] == 'hello'
    assert messages[1][1] == 'world'


@pytest.mark.parametrize(
    ('method', 'source', 'expected'),
    [
        (
            'python',
            b"""\
dpgettext('domain')
dnpgettext('domain')
obj.dpgettext(*args)
dpgettext('domain', 'ctx')
dpgettext('domain', 'ctx', 'hello')
dnpgettext('domain', 'ctx', 'one', 'many', n)
""",
            [
                (5, 'hello', [], 'ctx'),
                (6, ('one', 'many'), [], 'ctx'),
            ],
        ),
        (
            'javascript',
            b"""\
dpgettext('domain');
dnpgettext('domain');
dpgettext('domain', 'ctx');
dpgettext('domain', 'ctx', 'hello');
""",
            [
                (4, 'hello', [], 'ctx'),
            ],
        ),
    ],
)
def test_extract_context_keyword_with_too_few_arguments(method, source, expected):
    """Context-aware keywords with fewer arguments than the context index are skipped."""
    messages = list(extract.extract(method, BytesIO(source), extract.DEFAULT_KEYWORDS, [], {}))
    assert messages == expected


def test_extract_custom_context_after_message_with_too_few_arguments(capsys):
    """A trailing context index out of bounds skips the call without warning or crashing."""
    source = b"""\
tr('only_one')
tr('')
tr('', 'ctx')
tr('hello', 'ctx')
"""
    messages = list(extract.extract('python', BytesIO(source), {'tr': (1, (2, 'c'))}, [], {}))
    assert messages == [(4, 'hello', [], 'ctx')]
    err = capsys.readouterr().err
    assert ':3: warning: Empty msgid.' in err
    assert ':2: warning: Empty msgid.' not in err


def test_extract_keyword_spec_without_message_indices():
    """Keyword specs with only context or arity entries do not crash extraction."""
    keywords = {
        'polymorphic': {None: (1,), 2: (2,), 3: ((3, 'c'),)},
        'arity_only': {2: ()},
    }
    source = b"""\
polymorphic('a', 'b', 'c')
arity_only('x', 'y')
"""
    messages = list(extract.extract('python', BytesIO(source), keywords, [], {}))
    assert messages == [(1, 'a', [], None)]


def test_extract_multiple_context_indices_in_spec(capsys):
    """Empty-msgid checks inspect the extracted message rather than assuming spec[1] is an int."""
    source = b"""\
tr('c1', 'c2', 'hello')
tr('c1', 'c2', '')
"""
    keywords = {'tr': ((1, 'c'), (2, 'c'), 3)}
    messages = list(extract.extract('python', BytesIO(source), keywords, [], {}))
    assert messages == [(1, 'hello', [], 'c2')]
    assert ':2: warning: Empty msgid.' in capsys.readouterr().err


@pytest.mark.parametrize(
    ('method', 'source', 'expected'),
    [
        (
            'python',
            b"""\
pgettext(ctx, 'hello')
dpgettext('domain', ctx, 'hello')
dpgettext('domain', None, 'hello')
npgettext(ctx, 'one', 'many', n)
dnpgettext('domain', ctx, 'one', 'many', n)
pgettext(b'ctx', 'hello')
dpgettext(domain, 'ctx', 'hello')
pgettext('', 'empty_ctx')
""",
            [
                (7, 'hello', [], 'ctx'),
                (8, 'empty_ctx', [], ''),
            ],
        ),
        (
            'javascript',
            b"""\
pgettext(ctx, 'hello');
dpgettext('domain', ctx, 'hello');
npgettext(ctx, 'one', 'many', n);
dnpgettext('domain', ctx, 'one', 'many', n);
dpgettext(domain, 'ctx', 'hello');
pgettext('', 'empty_ctx');
""",
            [
                (5, 'hello', [], 'ctx'),
                (6, 'empty_ctx', [], ''),
            ],
        ),
    ],
)
def test_extract_context_keyword_with_non_literal_context(method, source, expected):
    """Context-aware keywords with non-literal (None) contexts are skipped rather than extracted contextless."""
    messages = list(extract.extract(method, BytesIO(source), extract.DEFAULT_KEYWORDS, [], {}))
    assert messages == expected


def test_extract_custom_non_literal_context_after_message_skips_warning(capsys):
    """A trailing non-literal context skips the call without emitting an empty-msgid warning."""
    source = b"""\
tr('', ctx)
tr('', 'ctx')
tr('hello', ctx)
tr('hello', 'ctx')
"""
    messages = list(extract.extract('python', BytesIO(source), {'tr': (1, (2, 'c'))}, [], {}))
    assert messages == [(4, 'hello', [], 'ctx')]
    err = capsys.readouterr().err
    assert ':2: warning: Empty msgid.' in err
    assert ':1: warning: Empty msgid.' not in err
