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
        '(?:[^'\\\n\r]|\\(?:\r\n|[\s\S]))*'
      | "(?:[^"\\\n\r]|\\(?:\r\n|[\s\S]))*")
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
_division_re = re.compile(r'/=?')
# Literal template text, up to and including the next "${" or the closing backtick,
# which is captured (a dangling backslash at EOF also ends the text).  Runs of plain
# text are separated by escapes or literal dollars to avoid backtracking.
_template_re = re.compile(r'[^`\\$]*(?:(?:\\[\s\S]|\$(?!\{))[^`\\$]*)*(`|\$\{|\\?\Z)')
_jsx_start_re = re.compile(r'<(?:[^\W\d][\w$.:-]*)?(?=[\s/>])')
_jsx_tag_re = re.compile(r'</?[\w$.:-]*')
_jsx_text_re = re.compile(r'[^{<]*')
_jsx_attr_re = re.compile(
    rf'''(?P<ws>\s+) | (?P<linecomment>//[^{_LT}]*)
      | (?P<multilinecomment>/\*[\s\S]*?(?:\*/|\Z))
      | (?P<name>[\w$:-]+) | (?P<string>"[^"]*"|'[^']*')
      | (?P<end>/?>) | (?P<operator>[={{])''',
    re.VERBOSE,
)

# Keywords after which an expression (and thus a regex literal or JSX) may start
_expr_keywords = frozenset(
    (
        'await',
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
        'yield',
    ),
)
# Keywords whose parenthesized head is followed by a statement
_paren_keywords = frozenset(('if', 'for', 'while', 'with'))
# Keywords and operators directly followed by a block rather than an object literal
_block_starters = frozenset(('do', 'else', 'finally', 'try', ';', ')', '=>', '}'))
_emitted_operators = frozenset('([{)]},+')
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
    if string[0] == '`':  # template literals normalize physical line endings
        string = string.replace('\r\n', '\n').replace('\r', '\n')
    unquoted = _escape_re.sub(_unescape, string[1:-1])
    return _join_surrogates(unquoted) if '\\u' in string else unquoted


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
    # Stack of open contexts; entries are one of
    #   ('(', regex_ok_after)  ('{', regex_ok_after)
    #   ('`', start_pos, start_lineno, name)          -- in a template's `${ ... }`
    #   ('<', closing_tag)  ('</',)  ('>',)           -- JSX open tag/close tag/children
    # (the closing tag to expect is only set for the outermost element)
    stack: list[tuple] = []
    pos = 0
    end = len(source)
    # Whether an expression may start here (the ECMAScript "InputElementRegExp" goal):
    # if so, a `/` starts a regex rather than a division and a `<` may start JSX.
    regex_ok = True
    # The last token that wasn't a comment: its text if it was an operator or a name
    # (other than a member name, which is never a keyword), otherwise its kind
    prev: str | None = None
    name: str | None = None  # the dotted name ending at the last token, if it was a name
    dot_name: str | None = None  # the dotted name before the last `.`
    in_function_definition = False

    while pos < end:
        top = stack[-1] if stack else ('',)
        in_template = False

        if top[0] == '>':  # JSX children: skip text up to the next `{` or tag
            match = _jsx_text_re.match(source, pos)
            lineno += len(_line_re.findall(match.group()))
            pos = match.end()
            if pos >= end:
                continue
            if source[pos] == '<':
                is_closing = source.startswith('</', pos)
                pos = _jsx_tag_re.match(source, pos).end()
                stack.append(('</',) if is_closing else ('<', None))
                continue
            pos += 1
            value = '{'
        elif top[0] in ('<', '</'):  # inside a JSX tag
            match = _jsx_attr_re.match(source, pos)
            if not match:  # invalid syntax; jump one char ahead and try again
                pos += 1
                continue
            pos = match.end()
            kind, value = match.lastgroup, match.group()
            if kind == 'end':
                stack.pop()
                if value == '>' and top[0] == '<':
                    if top[1] and source.find(top[1], pos) < 0:
                        # No closing tag, so this wasn't JSX after all (but e.g. a
                        # TypeScript type assertion); carry on as if after a `>` operator.
                        regex_ok = True
                        name, prev = None, value
                    else:
                        stack.append(('>',))
                    continue
                if top[0] == '</' and stack and stack[-1][0] == '>':
                    stack.pop()
                regex_ok = False
                name, prev = None, _JSX_END
            elif kind != 'operator':
                if kind.endswith('comment'):
                    yield (kind, value, lineno, None)
                lineno += len(_line_re.findall(value))
            if value != '{':
                continue
        else:
            value = None

        if value == '{':  # start of a JSX expression
            yield ('operator', '{', lineno, None)
            stack.append(('{', False))
            regex_ok = True
            name, prev = None, '{'
            continue

        if match := _token_re_match(source, pos):
            kind = match.lastgroup
            value = match[kind]
            pos = match.end()
            if kind == 'name':
                after_dot = prev in ('.', '?.')
                regex_ok = value in _expr_keywords and not after_dot
                if value == 'function' and not after_dot:
                    in_function_definition = True
                name = f'{dot_name}.{value}' if after_dot and dot_name else value
                prev = kind if after_dot else value
                continue
            if kind == 'ws':
                lineno += len(_line_re.findall(value))
                continue
            if kind == 'operator':
                called = None
                if in_function_definition and value not in ('(', '*'):
                    in_function_definition = False  # e.g. a property named `function`
                if value == '(':
                    stack.append(('(', prev in _paren_keywords))
                    if not in_function_definition:
                        called = name
                    in_function_definition = False
                elif value == '{':
                    is_block = (
                        prev is None
                        or prev in _block_starters
                        or (prev in ('{', ':') and top[0] == '{' and top[1])
                    )
                    stack.append(('{', is_block))
                elif value in ('.', '?.'):
                    dot_name = name
                elif (
                    value == '<' and jsx and (regex_ok or prev is _JSX_END)
                    and (match := _jsx_start_re.match(source, pos - 1))
                ):  # fmt: skip
                    stack.append(('<', '</' + (match.group()[1:] or '>')))
                    pos = match.end()
                    continue
                if value in (')', '}') and top[0] == ('{' if value == '}' else '('):
                    regex_ok = stack.pop()[1]
                elif value not in ('++', '--'):
                    regex_ok = value not in (')', ']', '}')
                if value in _emitted_operators:
                    yield (kind, value, lineno, called)
                    in_template = value == '}' and top[0] == '`'  # end of `${ ... }`
                name, prev = None, value
            else:
                if kind == 'linecomment':
                    yield (kind, value, lineno, None)
                    continue
                if kind != 'number':
                    yield (kind, value, lineno, None)
                    lineno += len(_line_re.findall(value))
                    if kind == 'multilinecomment':
                        continue
                regex_ok = False
                name, prev = None, kind
        elif source[pos] == '/':
            match = regex_ok and _regex_re.match(source, pos)
            pos = (match or _division_re.match(source, pos)).end()
            regex_ok = not match
            name, prev = None, 'regexp' if match else '/'
        elif source[pos] == '`' and template_string:
            stack.append(top := ('`', pos, lineno, name))
            pos += 1
            in_template = True
        else:  # invalid syntax; jump one char ahead and try again
            pos += 1

        if in_template:
            match = _template_re.match(source, pos)
            pos = match.end()
            lineno += len(_line_re.findall(match.group()))
            regex_ok = match[1] == '${'
            if regex_ok:
                yield ('operator', '${', lineno, None)
            else:
                stack.pop()
                if match[1] == '`':
                    yield ('template_string', source[top[1] : pos], top[2], top[3])
            name, prev = None, '${' if regex_ok else 'template_string'
