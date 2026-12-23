"""
babel.messages.jslexer
~~~~~~~~~~~~~~~~~~~~~~

A JavaScript/JSX scanner for the JavaScript message extractor.
This module is an implementation detail of the extractor, not a public API.

It is not a parser: whether a ``/`` starts a regular expression and
whether a ``<`` starts a JSX element is decided by tracking the previous
token and a stack of open brackets, much like the tokenizers of JavaScript
parsers do.

:copyright: (c) 2013-2026 by the Babel Team.
:license: BSD, see LICENSE for more details.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

_LT = r'\n\r\u2028\u2029'  # ECMAScript LineTerminator
_line_re = re.compile(rf'\r\n|[{_LT}]')

_NAME = r'\#?(?:[\w$\u200c\u200d]|\\u[\da-fA-F]{4}|\\u\{[\da-fA-F]+\})+'
_token_re_match = re.compile(
    rf'''[ \t]*(?:
      (?P<ws>[\s\ufeff]+ | (?:<!--|\A\#!)[^{_LT}]*)
    | (?P<linecomment>//[^{_LT}]*)
    | (?P<multilinecomment>/\*[\s\S]*?(?:\*/|\Z))
    | (?P<number>
        0[xX][\da-fA-F_]+n? | 0[oO][0-7_]+n? | 0[bB][01_]+n?
      | (?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][-+]?\d[\d_]*)?n?)
    | (?P<name>{_NAME}(?:\.(?!\d){_NAME})*)
    | (?P<string>
        '[^'\\\n\r]*(?:\\(?:\r\n|[\s\S])[^'\\\n\r]*)*'
      | "[^"\\\n\r]*(?:\\(?:\r\n|[\s\S])[^"\\\n\r]*)*")
    | (?P<operator>
        >>>= | \.\.\. | === | !== | \*\*= | <<= | >>= | >>> | &&= | \|\|= | \?\?=
      | => | == | != | <= | >= | && | \|\| | \?\? | \?\.(?!\d) | \+\+ | -- | << | >> | \*\*
      | [-+*%&|^]= | [-+*%&|^!~?:;,.<>=(){{}}\[\]])
    )''',
    re.VERBOSE,
).match
_regex_re = re.compile(
    rf'/(?![*/])(?:[^/\\\[{_LT}]|\\[^{_LT}]|\[(?:[^\]\\{_LT}]|\\[^{_LT}])*\])+/[\w$]*',
)
# Literal template text, up to and including the next "${" or the closing backtick,
# which is captured (a dangling backslash at EOF also ends the text).  Runs of plain
# text are separated by escapes or literal dollars to avoid backtracking.
_template_re = re.compile(r'[^`\\$]*(?:(?:\\[\s\S]|\$(?!\{))[^`\\$]*)*(`|\$\{|\\?\Z)')
_jsx_start_re = re.compile(r'<(?:[^\W\d][\w$.:-]*(?=[\s/>])|(?=>))')
_jsx_tag_re = re.compile(r'</?[\w$.:-]*')
_jsx_text_re = re.compile(r'[^{<]*')
_jsx_closing_re = re.compile(r'</(?:[\w$.:-]+|>)')
_jsx_attr_re = re.compile(
    rf'''(?P<skip>[\s\w$:=-]+|"[^"]*"|'[^']*')
      | (?P<linecomment>//[^{_LT}]*)
      | (?P<multilinecomment>/\*[\s\S]*?(?:\*/|\Z))
      | (?P<end>/?>) | (?P<open>\{{)''',
    re.VERBOSE,
)

# Keywords after which an expression (and thus a regex literal or JSX) may start.
# `await` and `yield` aren't here, since they are identifiers outside of async functions
# and generators: a slash after them is read as a division.
_expr_keywords = frozenset(
    (
        'case',
        'default',
        'delete',
        'do',
        'else',
        'in',
        'instanceof',
        'new',
        'return',
        'throw',
        'typeof',
        'void',
    ),
)
# Keywords whose parenthesized head is followed by a statement
_paren_keywords = frozenset(('if', 'for', 'while', 'with'))
# Keywords and operators directly followed by a block rather than an object literal
_block_starters = frozenset(('do', 'else', 'finally', 'try', ';', ')', '=>', '}'))
_emitted_operators = frozenset('([{)]},+')
_JSX_STATES = frozenset(('>', '<', '</'))
_JSX_END = '</>'  # stands for the end of a JSX element as the previous token

_escapes: dict[str, str] = {'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t', 'v': '\v'}
_escape_re = re.compile(
    rf'''\\(?:
        (?P<eol>\r\n|[{_LT}]) | u\{{(?P<cp>[\da-fA-F]+)\}} | u(?P<u>[\da-fA-F]{{4}})
      | x(?P<x>[\da-fA-F]{{2}}) | (?P<oct>[0-3][0-7]{{0,2}}|[4-7][0-7]?) | (?P<ch>[\s\S])
    )''',
    re.VERBOSE,
)


def _unescape(match: re.Match[str]) -> str:
    kind = match.lastgroup
    value = match.group(kind)
    if kind == 'eol':  # line continuation
        return ''
    if kind == 'ch':
        return _escapes.get(value, value)
    code = int(value, 8 if kind == 'oct' else 16)
    return chr(code) if code <= 0x10FFFF else match.group()[1:]


def _unquote_string(string: str) -> str:
    """Unquote a string with JavaScript rules.  The string has to start with
    string delimiters (``'``, ``"`` or the back-tick/grave accent (for template strings).)
    """
    assert string and string[0] == string[-1] and string[0] in '"\'`', (
        'string provided is not properly delimited'
    )
    body = string[1:-1]
    if string[0] == '`' and '\r' in body:  # template literals normalize physical line endings
        body = body.replace('\r\n', '\n').replace('\r', '\n')
    if '\\' not in body:
        return body
    unquoted = _escape_re.sub(_unescape, body)
    return _join_surrogates(unquoted) if '\\u' in body else unquoted


def _join_surrogates(string: str) -> str:
    """Combine UTF-16 surrogate pairs (written as escapes) into the characters they encode."""
    return string.encode('utf-16', 'surrogatepass').decode('utf-16', 'surrogatepass')


def _scan(
    source: str,
    jsx: bool = True,
    template_string: bool = True,
    lineno: int = 1,
) -> Iterator[tuple[str, str, int, str | None]]:
    """
    Scan JavaScript/JSX source for the parts of it that matter for message extraction.

    Yields ``(kind, value, lineno, name)`` tuples, where the kind is

    * ``linecomment``, ``multilinecomment``, ``string`` or ``template_string``,
      with the source text of the comment or literal as the value, or
    * ``operator``, with one of ``(``, ``[``, ``{``, ``${``, ``)``, ``]``, ``}``,
      ``,`` or ``+`` as the value.

    For a ``(`` and a template string, the name is the (dotted) name directly
    preceding it, if there is one that is not being defined as a function.

    A template string comes after the contents of its substitutions, which are
    between ``${`` and ``}`` operators.  String literals in JSX attributes
    and unterminated literals are left out.

    :param source: The JavaScript source to scan.
    :param jsx: Enable JSX parsing.
    :param template_string: Support ES6 template strings
    :param lineno: starting line number (optional)
    """
    # Stack of open contexts (with a bottom sentinel); entries are one of
    #   ('(', regex_ok_after)  ('{', regex_ok_after)
    #   ('`', start_pos, start_lineno, name)          -- in a template's `${ ... }`
    #   ('<', closing_tag)  ('</',)  ('>',)           -- JSX open tag/close tag/children
    # (the closing tag to expect is only set for the outermost element)
    stack: list[tuple] = [('',)]
    pos = 0
    end = len(source)
    # Whether an expression may start here (the ECMAScript "InputElementRegExp" goal):
    # if so, a `/` starts a regex rather than a division and a `<` may start JSX.
    regex_ok = True
    # The last token that wasn't a comment: its text if it was an operator or a name
    # (other than a member name, which is never a keyword), otherwise its kind
    prev: str | None = None
    name: str | None = None  # the dotted name ending at the last token (or before `.`/`?.`)
    in_function_definition = False
    # Where each JSX closing tag last occurs
    closing_tags = (
        {m.group(): m.start() for m in _jsx_closing_re.finditer(source)}
        if jsx and '</' in source
        else {}
    )
    line_pos = 0
    special_eol = '\r' in source or '\u2028' in source or '\u2029' in source

    def line_at(p: int) -> int:
        nonlocal lineno, line_pos
        if special_eol:
            lineno += len(_line_re.findall(source, line_pos, p))
        else:
            lineno += source.count('\n', line_pos, p)
        line_pos = p
        return lineno

    while pos < end:
        top = stack[-1]

        if top[0] in _JSX_STATES:
            if top[0] == '>':  # JSX children: skip text up to the next `{` or tag
                pos = _jsx_text_re.match(source, pos).end()
                if pos >= end:
                    continue
                if source[pos] == '<':
                    is_closing = source.startswith('</', pos)
                    pos = _jsx_tag_re.match(source, pos).end()
                    stack.append(('</',) if is_closing else ('<', None))
                    continue
                pos += 1
            else:  # inside a JSX tag
                match = _jsx_attr_re.match(source, pos)
                if not match:  # invalid syntax; jump one char ahead and try again
                    pos += 1
                    continue
                start = pos
                pos = match.end()
                kind = match.lastgroup
                if kind == 'skip':
                    continue
                if kind == 'end':
                    stack.pop()
                    if match.group() == '>' and top[0] == '<':
                        if top[1] and closing_tags.get(top[1], -1) < pos:
                            # No closing tag, so this wasn't JSX after all (but e.g. a
                            # TypeScript type assertion); carry on as if after a `>` operator.
                            regex_ok = True
                            name, prev = None, '>'
                        else:
                            stack.append(('>',))
                        continue
                    if top[0] == '</' and stack[-1][0] == '>':
                        stack.pop()
                    regex_ok = False
                    name, prev = None, _JSX_END
                    continue
                if kind != 'open':  # comment
                    yield (kind, match.group(), line_at(start), None)
                    continue
            # start of a JSX expression (`{`)
            yield ('operator', '{', line_at(pos), None)
            stack.append(('{', False))
            regex_ok = True
            name, prev = None, '{'
            continue

        in_template = False

        if match := _token_re_match(source, pos):
            kind = match.lastgroup
            value = match[kind]
            start = pos
            pos = match.end()
            if kind == 'name':
                after_dot = prev in ('.', '?.')
                regex_ok = not after_dot and (
                    value in _expr_keywords
                    or (value == 'of' and top[0] == '(' and top[1])  # for (... of ...)
                )
                if value == 'function' and not after_dot:
                    in_function_definition = True
                name = f'{name}.{value}' if after_dot and name else value
                prev = kind if after_dot else value
                continue
            if kind == 'ws':
                continue
            if kind == 'operator':
                called = None
                if in_function_definition and value not in ('(', '*'):
                    in_function_definition = False  # e.g. a property named `function`
                if value == '(':
                    stack.append(('(', prev in _paren_keywords))
                    if not in_function_definition:
                        called = None if prev == '.' else name
                    in_function_definition = False
                    regex_ok = True
                elif value == '{':
                    is_block = (
                        prev is None
                        or prev in _block_starters
                        or (prev in ('{', ':') and top[0] == '{' and top[1])
                    )
                    stack.append(('{', is_block))
                    regex_ok = True
                elif value == ')':
                    regex_ok = stack.pop()[1] if top[0] == '(' else False
                elif value == '}':
                    if top[0] == '{':
                        regex_ok = stack.pop()[1]
                    else:
                        regex_ok = False
                        in_template = top[0] == '`'  # end of `${ ... }`
                elif (
                    value == '<' and jsx and (regex_ok or prev is _JSX_END)
                    and (match := _jsx_start_re.match(source, pos - 1))
                ):  # fmt: skip
                    stack.append(('<', '</' + (match.group()[1:] or '>')))
                    pos = match.end()
                    continue
                elif value not in ('++', '--'):
                    regex_ok = value != ']'
                if value in _emitted_operators:
                    yield (kind, value, line_at(pos), called)
                if value not in ('.', '?.'):
                    name = None
                prev = value
            else:
                if kind != 'number':
                    yield (kind, value, line_at(start), None)
                    if kind != 'string':
                        continue
                regex_ok = False
                name, prev = None, kind
        elif source[pos] == '/':
            if regex_ok and (match := _regex_re.match(source, pos)):
                pos = match.end()
                regex_ok = False
                prev = 'regexp'
            else:
                pos += 2 if source.startswith('/=', pos) else 1
                regex_ok = True
                prev = '/'
            name = None
        elif source[pos] == '`' and template_string:
            stack.append(top := ('`', pos, line_at(pos), name))
            pos += 1
            in_template = True
        else:  # invalid syntax; jump one char ahead and try again
            pos += 1

        if in_template:
            match = _template_re.match(source, pos)
            pos = match.end()
            regex_ok = match[1] == '${'
            if regex_ok:
                yield ('operator', '${', line_at(pos), None)
            else:
                stack.pop()
                if match[1] == '`':
                    yield ('template_string', source[top[1] : pos], top[2], top[3])
            name, prev = None, '${' if regex_ok else 'template_string'
