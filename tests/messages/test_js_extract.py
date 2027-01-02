from io import BytesIO

import pytest

from babel.messages import extract


def test_simple_extract():
    buf = BytesIO(b"""\
msg1 = _('simple')
msg2 = gettext('simple')
msg3 = ngettext('s', 'p', 42)
msg4 = gettext('before\\vafter')
    """)
    messages = \
        list(extract.extract('javascript', buf, extract.DEFAULT_KEYWORDS,
                             [], {}))

    assert messages == [(1, 'simple', [], None),
                        (2, 'simple', [], None),
                        (3, ('s', 'p'), [], None),
                        (4, 'before\vafter', [], None)]


def test_various_calls():
    buf = BytesIO(b"""\
msg1 = _(i18n_arg.replace(/"/, '"'))
msg2 = ungettext(i18n_arg.replace(/"/, '"'), multi_arg.replace(/"/, '"'), 2)
msg3 = ungettext("Babel", multi_arg.replace(/"/, '"'), 2)
msg4 = ungettext(i18n_arg.replace(/"/, '"'), "Babels", 2)
msg5 = ungettext('bunny', 'bunnies', parseInt(Math.random() * 2 + 1))
msg6 = ungettext(arg0, 'bunnies', rparseInt(Math.random() * 2 + 1))
msg7 = _(hello.there)
msg8 = gettext('Rabbit')
msg9 = dgettext('wiki', model.addPage())
msg10 = dngettext(domain, 'Page', 'Pages', 3)
""")
    messages = list(extract.extract('javascript', buf, extract.DEFAULT_KEYWORDS, [], {}))
    assert messages == [
        (5, ('bunny', 'bunnies'), [], None),
        (8, 'Rabbit', [], None),
        (10, ('Page', 'Pages'), [], None),
    ]


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_message_with_line_comment(newline):
    buf = BytesIO(newline.join([
        "<!-- ignored",
        "// NOTE: hello",
        "msg = _('Bonjour à tous')",
        "",
    ]).encode('utf-8'))
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages == [(3, '_', 'Bonjour à tous', ['NOTE: hello'])]


@pytest.mark.parametrize(
    'newline',
    ['\n', '\r\n', '\r', '\N{LINE SEPARATOR}', '\N{PARAGRAPH SEPARATOR}'],
)
def test_message_with_multiline_comment(newline):
    buf = BytesIO(newline.join([
        "/* NOTE: hello",
        "and bonjour",
        "  and servus */",
        "msg = _('Bonjour à tous')",
        "",
    ]).encode('utf-8'))
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages == [
        (4, '_', 'Bonjour à tous', ['NOTE: hello', 'and bonjour', '  and servus']),
    ]


def test_ignore_function_definitions():
    buf = BytesIO(b"""\
function gettext(value) {
return translations[language][value] || value;
}""")

    messages = list(extract.extract_javascript(buf, ('gettext',), [], {}))
    assert not messages


def test_misplaced_comments():
    buf = BytesIO(b"""\
/* NOTE: this won't show up */
foo()

/* NOTE: this will */
msg = _('Something')

// NOTE: this will show up
// too.
msg = _('Something else')

// NOTE: but this won't
bar()

_('no comment here')
""")
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages[0][2] == 'Something'
    assert messages[0][3] == ['NOTE: this will']
    assert messages[1][2] == 'Something else'
    assert messages[1][3] == ['NOTE: this will show up', 'too.']
    assert messages[2][2] == 'no comment here'
    assert messages[2][3] == []


JSX_SOURCE = b"""
class Foo {
    render() {
        const value = gettext("hello");
        return (
            <option value="val1">{ i18n._('String1') }</option>
            <option value="val2">{ i18n._('String 2') }</option>
            <option value="val3">{ i18n._('String 3') }</option>
            <option value="val4">{ _('String 4') }</option>
            <option>{ _('String 5') }</option>
        );
    }
"""
EXPECTED_JSX_MESSAGES = ["hello", "String1", "String 2", "String 3", "String 4", "String 5"]


@pytest.mark.parametrize("jsx_enabled", [False, True])
def test_jsx_extraction(jsx_enabled):
    buf = BytesIO(JSX_SOURCE)
    messages = [m[2] for m in extract.extract_javascript(buf, ('_', 'gettext'), [], {"jsx": jsx_enabled})]
    # This source happens to be lexable even without JSX support.
    assert messages == EXPECTED_JSX_MESSAGES


def test_dotted_keyword_extract():
    buf = BytesIO(b"msg1 = com.corporate.i18n.formatMessage('Insert coin to continue')")
    messages = list(
        extract.extract('javascript', buf, {"com.corporate.i18n.formatMessage": None}, [], {}),
    )

    assert messages == [(1, 'Insert coin to continue', [], None)]


def test_template_string_standard_usage():
    buf = BytesIO(b"msg1 = gettext(`Very template, wow`)")
    messages = list(
        extract.extract('javascript', buf, {"gettext": None}, [], {}),
    )

    assert messages == [(1, 'Very template, wow', [], None)]


def test_template_string_tag_usage():
    buf = BytesIO(b"function() { if(foo) msg1 = i18n`Tag template, wow`; }")
    messages = list(
        extract.extract('javascript', buf, {"i18n": None}, [], {}),
    )

    assert messages == [(1, 'Tag template, wow', [], None)]


def test_inside_template_string():
    buf = BytesIO(b"const msg = `${gettext('Hello')} ${user.name}`")
    messages = list(
        extract.extract('javascript', buf, {"gettext": None}, [], {'parse_template_string': True}),
    )

    assert messages == [(1, 'Hello', [], None)]


def test_inside_template_string_with_linebreaks():
    buf = BytesIO(b"""\
const userName = gettext('Username')
const msg = `${
gettext('Hello')
} ${userName} ${
gettext('Are you having a nice day?')
}`
const msg2 = `${
gettext('Howdy')
} ${userName} ${
gettext('Are you doing ok?')
}`
""")
    messages = list(
        extract.extract('javascript', buf, {"gettext": None}, [], {'parse_template_string': True}),
    )

    assert messages == [(1, 'Username', [], None), (3, 'Hello', [], None), (5, 'Are you having a nice day?', [], None), (8, 'Howdy', [], None), (10, 'Are you doing ok?', [], None)]


def test_inside_nested_template_string():
    buf = BytesIO(b"const msg = `${gettext('Greetings!')} ${ evening ? `${user.name}: ${gettext('This is a lovely evening.')}` : `${gettext('The day is really nice!')} ${user.name}`}`")
    messages = list(
        extract.extract('javascript', buf, {"gettext": None}, [], {'parse_template_string': True}),
    )

    assert messages == [(1, 'Greetings!', [], None), (1, 'This is a lovely evening.', [], None), (1, 'The day is really nice!', [], None)]


def test_template_string_with_parameters() -> None:
    buf = BytesIO(
        b'`${gettext("text %(param)s", { param: myVar })}`;',
    )
    messages = list(extract.extract("javascript", buf, {"gettext": None}, [], {"parse_template_string": True}))
    assert messages == [
        (1, "text %(param)s", [], None),
    ]


def test_template_string_with_literal_braces() -> None:
    buf = BytesIO(
        b'hello(`there is {nothing} to worry about`);',
    )
    messages = list(extract.extract("javascript", buf, {"gettext": None}, [], {"parse_template_string": True}))
    assert messages == []


@pytest.mark.parametrize('encoding', ['utf-8', 'latin-1', 'utf-16-le'])
def test_template_string_respects_source_encoding(encoding):
    source = "gettext('café');\nconst msg = `${gettext('café')}`;"
    messages = list(
        extract.extract(
            'javascript',
            BytesIO(source.encode(encoding)),
            {'gettext': None},
            [],
            {'encoding': encoding, 'parse_template_string': True},
        ),
    )

    assert messages == [(1, 'café', [], None), (2, 'café', [], None)]


def extract_js(source, keywords=('_', 'gettext', 'ngettext'), options=None, comment_tags=()):
    buf = BytesIO(source.encode())
    return [
        (lineno, message)
        for lineno, _, message, _ in extract.extract_javascript(buf, keywords, comment_tags, options or {})
    ]


def test_regexp_does_not_swallow_messages():
    # https://github.com/python-babel/babel/issues/616, #640
    assert extract_js("""\
x = _('string1');
p.replace(/>/g, '&gt;').replace('/', '');
var expr2 = /'/g;
z = _('string2');
""") == [(1, 'string1'), (4, 'string2')]


def test_line_numbers_after_multiline_jsx_tag():
    assert extract_js("""\
x = <a
  title={_('t')}
  alt="
">
  {_('c')}
</a>;
_('after')
""") == [(2, 't'), (5, 'c'), (7, 'after')]


def test_inside_template_string_with_quotes():
    # https://github.com/python-babel/babel/issues/989
    assert extract_js("""\
`<label>${_('AA0')}</label>
<select data-placeholder="${_('AA1')}">${_('AA2')}</select>
<select data-placeholder="` + _('AA3') + `">${_('AA4')}</select>
<select data-placeholder="">${_('AA5')}</select>
<select data-placeholder="">` + _('AA6') + `</select>`
""") == [
        (1, 'AA0'), (2, 'AA1'), (2, 'AA2'), (3, 'AA3'), (3, 'AA4'), (4, 'AA5'), (5, 'AA6'),
    ]  # fmt: skip


def test_template_string_with_substitution_as_message():
    assert extract_js("_(`hi ${name}`); gettext`yo ${_('inner')}`") == [
        (1, 'hi ${name}'),
        (1, 'inner'),
        (1, "yo ${_('inner')}"),
    ]


def test_parse_template_string_function():
    messages = list(extract.parse_template_string("`a ${_('b')}\n${_('c')}`", ('_',), [], {}, 5))
    assert [(m[0], m[2]) for m in messages] == [(5, 'b'), (6, 'c')]


def test_nested_calls():
    assert extract_js("""\
_('Hello %s', _('Person'));
_('a',
  f([_('b'), gettext('c')]));
""") == [(1, 'Hello %s'), (1, 'Person'), (2, 'a'), (3, 'b'), (3, 'c')]


def test_nested_brackets_are_not_arguments():
    assert extract_js("ngettext('a', 'b', {n: 1, s: 'x'}.n, ['y'], f('z'))") == [
        (1, ('a', 'b', None, None)),
    ]


@pytest.mark.parametrize('source', [
    "function* gettext(v = 'def') {}",
    "function /* c */ gettext(v = 'def') {}",
])  # fmt: skip
def test_ignore_function_definition_variants(source):
    assert extract_js(source + " gettext('call')") == [(1, 'call')]


@pytest.mark.parametrize('source', [
    "x = obj. function * gettext('a')",
    "x = 1..function * gettext('a')",
    "x = { function: gettext('a') }",
    "x = { function, y: gettext('a') }",
])  # fmt: skip
def test_property_named_function_is_not_a_definition(source):
    assert extract_js(source) == [(1, 'a')]


@pytest.mark.parametrize('source', ["_()", "_(foo)", "_(foo, bar)", "_(foo(), [bar])"])
def test_calls_without_literal_arguments_are_skipped(source):
    assert extract_js(source) == []


def test_surrogate_pair_across_concatenated_strings():
    assert extract_js(r"_('\uD83D' + '\uDE00')") == [(1, '\U0001F600')]


def test_dotted_keywords_match_suffix():
    messages = extract_js("this.i18n._('a'); i18n\n  ._('b'); foo._('c'); i18n.foo('d')", ('i18n._',))
    assert messages == [(1, 'a'), (2, 'b')]
    assert extract_js("foo._('c'); i18n?._('d')", ('_',)) == [(1, 'c'), (1, 'd')]
    assert extract_js("i18n?._('e'); this?.i18n . _('f')", ('i18n._',)) == [(1, 'e'), (1, 'f')]
    assert extract_js("this.#_('g'); this.#i18n._('h')", ('_',)) == [(1, 'g'), (1, 'h')]


def test_optional_calls():
    assert extract_js("_?.('a'); i18n._?.('b'); f()?.('c'); a?.[_('d')]") == [(1, 'a'), (1, 'b'), (1, 'd')]
    assert extract_js("this.i18n._?.('a'); _?.('b')", ('i18n._',)) == [(1, 'a')]


@pytest.mark.parametrize(('filename', 'source', 'expected'), [
    # `<string>` is a type assertion in TypeScript, but would be an element in TSX
    ('a.ts', 'const value = <string>input; _("</string>");', ['</string>']),
    ('a.tsx', 'const value = <string>input; _("</string>");', []),
    ('a.tsx', "const value = <b>it's</b>; _('a');", ['a']),
    ('a.jsx', "const value = <b>it's</b>; _('a');", ['a']),
    ('a.js', "const value = <b>it's</b>; _('a');", ['a']),
    ('A.TS', 'const value = <string>input; _("</string>");', ['</string>']),
])  # fmt: skip
def test_jsx_default_goes_by_file_extension(tmp_path, filename, source, expected):
    path = tmp_path / filename
    path.write_text(source)
    messages = extract.extract_from_file('javascript', path, keywords={'_': None})
    assert [message for _, message, _, _ in messages] == expected


def test_jsx_option_overrides_file_name(tmp_path):
    path = tmp_path / 'a.tsx'
    path.write_text('const value = <string>input; _("</string>");')
    messages = extract.extract_from_file(
        'javascript', path, keywords={'_': None}, options={'jsx': False},
    )
    assert [message for _, message, _, _ in messages] == ['</string>']


def test_comment_before_nested_call():
    buf = BytesIO(b"// NOTE: hello\n_('a', _('b'))")
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages == [(2, '_', 'a', ['NOTE: hello']), (2, '_', 'b', [])]


@pytest.mark.parametrize('comment', ['// NOTE: inner', '/* NOTE: inner */'])
def test_comment_within_call(comment):
    buf = BytesIO(f"_('a',\n{comment}\n_('b'))\n_(\n{comment}\n'c')".encode())
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages == [
        (1, '_', 'a', []),
        (3, '_', 'b', ['NOTE: inner']),
        (4, '_', 'c', ['NOTE: inner']),
    ]


def test_translator_comments_in_jsx_tag():
    buf = BytesIO(b"""\
x = <a
  // NOTE: the title
  title={_('t')}
  /* NOTE: the
     label */
  label={_('l')}
/>
""")
    messages = list(extract.extract_javascript(buf, ('_',), ['NOTE:'], {}))
    assert messages == [(3, '_', 't', ['NOTE: the title']), (6, '_', 'l', ['NOTE: the', 'label'])]
