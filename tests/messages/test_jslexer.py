import pytest

from babel.messages import jslexer


def test_unquote():
    assert jslexer._unquote_string('""') == ''
    assert jslexer._unquote_string(r'"h\u00ebllo"') == "hëllo"
    assert jslexer._unquote_string(r'"h\xebllo"') == "hëllo"
    assert jslexer._unquote_string(r'"\xebb"') == "ëb"
    assert jslexer._unquote_string(r'"a\vb"') == "a\vb"
    assert jslexer._unquote_string(r'"\\v"') == r"\v"


@pytest.mark.parametrize(('source', 'expected'), [
    (r'"\U0041 \X42"', 'U0041 X42'),  # only lowercase u/x introduce escapes
    (r'"\u{1F600}\u{41}"', '\U0001F600A'),
    (r'"\uD83D\uDE00"', '\U0001F600'),  # surrogate pair
    (r'"\uD83D"', '\ud83d'),  # lone surrogate
    (r'"a\0b\101"', 'a\x00bA'),
    (r'"\u12 \q"', 'u12 q'),
    # line continuations (https://github.com/python-babel/babel/issues/1056)
    ('"a\\\nb\\\r\nc\\\u2028d"', 'abcd'),
    ('"a\\\\\nb"', 'a\\\nb'),
    ('`a\r\nb\rc\\r`', 'a\nb\nc\r'),  # templates normalize physical line endings
])  # fmt: skip
def test_unquote_escapes(source, expected):
    assert jslexer._unquote_string(source) == expected


def scan(source, **kwargs):
    return [(kind, value) for kind, value, _, _ in jslexer._scan(source, **kwargs)]


def literals(source, **kwargs):
    kinds = ('string', 'template_string')
    return [value for kind, value in scan(source, **kwargs) if kind in kinds]


def test_scan():
    source = """\
// one
foo.bar(1, 'a' + "b") /* two
*/ function baz(x) { return [x.y `c`, d
  . e()] }
"""
    assert list(jslexer._scan(source)) == [
        ('linecomment', '// one', 1, None),
        ('operator', '(', 2, 'foo.bar'),
        ('operator', ',', 2, None),
        ('string', "'a'", 2, None),
        ('operator', '+', 2, None),
        ('string', '"b"', 2, None),
        ('operator', ')', 2, None),
        ('multilinecomment', '/* two\n*/', 2, None),
        ('operator', '(', 3, None),  # a function definition, not a call
        ('operator', ')', 3, None),
        ('operator', '{', 3, None),
        ('operator', '[', 3, None),
        ('template_string', '`c`', 3, 'x.y'),
        ('operator', ',', 3, None),
        ('operator', '(', 4, 'd.e'),
        ('operator', ')', 4, None),
        ('operator', ']', 4, None),
        ('operator', '}', 4, None),
    ]


def test_template_string_substitutions():
    assert list(jslexer._scan("tag`a${ b + `c${d}` }\ne` + 'f'")) == [
        ('operator', '${', 1, None),
        ('operator', '+', 1, None),
        ('operator', '${', 1, None),
        ('operator', '}', 1, None),
        ('template_string', '`c${d}`', 1, None),
        ('operator', '}', 1, None),
        ('template_string', '`a${ b + `c${d}` }\ne`', 1, 'tag'),
        ('operator', '+', 2, None),
        ('string', "'f'", 2, None),
    ]


def test_template_string_braces():
    source = "`{a} $ \\${b} \\` ${ {c: '}'} }`"
    assert literals(source) == ["'}'", source]


def test_template_string_disabled():
    assert literals("`a` 'b'", template_string=False) == ["'b'"]


@pytest.mark.parametrize('source', [
    "x = />'/g; 'a'",  # https://github.com/python-babel/babel/issues/616, #640
    "x = /[/]'/; 'a'",
    "if (x) /'/.test(y); 'a'",
    "return /'/.test(y), 'a'",
    "for (x of /'/.exec(y)) z; 'a'",
    "{} /'/.test(y); 'a'",
    "`${/'/}`; 'a'",
    "x = 1 + /'/ + .5; 'a'",
])  # fmt: skip
def test_regexp(source):
    assert literals(source)[-1] == "'a'"
    assert len(literals(source)) <= 2


@pytest.mark.parametrize('source', [
    "a / 2; 'x' / 3",
    "(a) / 2; 'x' / 3",
    "a[0] / 2; 'x' / 3",
    "a++ / 2; 'x' / 3",
    "x = {} / 2; 'x' / 3",
    "`1` / 2; 'x' / 3",
    "'1' / 2; 'x' / 3",
    "1. / 2; 'x' / 3",
    "this.return / 2; 'x' / 3",
    "a?.if(b) / 2; 'x' / 3",
    "a . while(b) / 2; 'x' / 3",
    "x = of / 2; 'x' / 3",
    "x = yield / 2; 'x' / 3",  # `yield` and `await` may be identifiers
    "x = await / 2; 'x' / 3",
    "x = <a/> / 2; 'x' / 3",
    "x = <a></a> / 2; 'x' / 3",
])  # fmt: skip
def test_division(source):
    assert literals(source)[-1] == "'x'"


@pytest.mark.parametrize(
    'terminator',
    ['\n', '\r', '\r\n', '\N{LINE SEPARATOR}', '\N{PARAGRAPH SEPARATOR}'],
)
def test_line_terminators(terminator):
    source = f"// a{terminator}'b' /* {terminator} */ 'c' `{terminator}` 'd'"
    assert list(jslexer._scan(source)) == [
        ('linecomment', '// a', 1, None),
        ('string', "'b'", 2, None),
        ('multilinecomment', f'/* {terminator} */', 2, None),
        ('string', "'c'", 3, None),
        ('template_string', f'`{terminator}`', 3, None),
        ('string', "'d'", 4, None),
    ]


def test_unterminated_literals():
    assert literals("x = 'abc\ny = 'd'; `e") == ["'d'"]


@pytest.mark.parametrize('ending', ['\\', '\\`', '\\${'])
def test_unterminated_template_escape(ending):
    assert scan('`' + 'a' * 1000 + ending) == []


def test_jsx():
    source = """\
x = <a title="C:\\" data-x='"' {...y}>
  Don't {z('b')} <b>it's</b> <c d={<e f={'g'} />} />
</a>; 'h'
"""
    assert scan(source) == [
        ('operator', '{'), ('operator', '}'),
        ('operator', '{'), ('operator', '('), ('string', "'b'"), ('operator', ')'), ('operator', '}'),
        ('operator', '{'), ('operator', '{'), ('string', "'g'"), ('operator', '}'), ('operator', '}'),
        ('string', "'h'"),
    ]  # fmt: skip
    assert list(jslexer._scan(source))[-1][2] == 3


def test_adjacent_jsx_elements():
    assert literals("<a>{'b'}</a>\n<c>it's</c>\n<d e={'f'} />\n<g>{'h'}</g>") == ["'b'", "'f'", "'h'"]


def test_jsx_tag_comments():
    source = """\
x = <a
  // don't break on a quote or >
  /* nor
     here */
  b={_('c')}
>{_('d')}</a // or here
>; 'e'
"""
    assert [event[:3] for event in jslexer._scan(source) if event[0] != 'operator'] == [
        ('linecomment', "// don't break on a quote or >", 2),
        ('multilinecomment', '/* nor\n     here */', 3),
        ('string', "'c'", 5),
        ('string', "'d'", 6),
        ('linecomment', '// or here', 6),
        ('string', "'e'", 7),
    ]


@pytest.mark.parametrize('source', [
    "x = foo<Bar>(y); 'e'",
    "x = <Foo>bar; 'e'",  # TypeScript type assertion
    "x = <T,>(y: T) => y; 'e'",
    "x = a << b; 'e'",
])  # fmt: skip
def test_not_jsx(source):
    assert literals(source) == ["'e'"]
    assert literals(source, jsx=False) == ["'e'"]


@pytest.mark.parametrize('source', [
    "x = a! < b ? 'c' : 'd'; y = <>{'e'}</>",  # after a TypeScript non-null assertion
    "x = < T, >( y: T ) => 'c'; 'd'; y = <>{'e'}</>",
])  # fmt: skip
def test_less_than_before_whitespace_is_not_jsx(source):
    assert literals(source) == ["'c'", "'d'", "'e'"]


def test_type_assertion_with_similarly_named_closing_tag():
    # `</Table>` doesn't close `<T>`, so that is a TypeScript type assertion
    source = "x = <T>y; 'a'; z = <Table>{'b'}</Table>; 'c'"
    assert literals(source) == ["'a'", "'b'", "'c'"]


def test_misc_syntax():
    source = "#!/usr/bin/env node\n<!-- comment\na?.b ?? c ** d >>>= #e => 0x1F / 1_000n; 'f'"
    assert scan(source) == [('string', "'f'")]
