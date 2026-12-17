"""
babel.messages.frontend
~~~~~~~~~~~~~~~~~~~~~~~

Frontends for the message extraction functionality.

:copyright: (c) 2013-2026 by the Babel Team.
:license: BSD, see LICENSE for more details.
"""

from __future__ import annotations

import datetime
import fnmatch
import logging
import optparse
import os
import pathlib
import re
import shlex
import shutil
import sys
import tempfile
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterable
from configparser import RawConfigParser
from io import BytesIO, StringIO
from typing import TYPE_CHECKING, Any, BinaryIO, Literal

if TYPE_CHECKING:
    from babel.messages.catalog import _MessageID

from babel import Locale, localedata
from babel import __version__ as VERSION
from babel.core import UnknownLocaleError
from babel.messages.catalog import DEFAULT_HEADER, Catalog
from babel.messages.extract import (
    DEFAULT_KEYWORDS,
    DEFAULT_MAPPING,
    check_and_call_extract_file,
    extract_from_dir,
)
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po, write_po
from babel.util import LOCALTZ

log = logging.getLogger('babel')


def _parse_toml(
    fileobj: BinaryIO,
    *,
    style: Literal["standalone", "pyproject.toml"],
    filename: str = "(unknown)",
    allow_missing_sections: bool = False,
) -> dict[str, Any]:
    """Parse the Babel configuration from the given binary file object.

    :param fileobj: a readable file-like object containing the configuration text
                    to parse.
    :param style: whether the file is in the style of a `pyproject.toml` file,
                    i.e. whether to look for `tool.babel`.
    :param filename: the name of the file being parsed, for error messages.
    :param allow_missing_sections: decides if a missing ``[tool.babel]`` section
                    results in an empty dictionary being returned or a
                    ``ConfigurationError`` being raised.
    """
    try:
        import tomllib
    except ImportError:
        try:
            import tomli as tomllib
        except ImportError as ie:  # pragma: no cover
            raise ImportError(
                "tomli or tomllib is required to parse TOML files",
            ) from ie

    try:
        parsed_data = tomllib.load(fileobj)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigurationError(f"{filename}: Error parsing TOML file: {e}") from e

    if style == "pyproject.toml":
        try:
            babel_data = parsed_data["tool"]["babel"]
        except (TypeError, KeyError) as e:
            if not allow_missing_sections:
                raise ConfigurationError(
                    f"{filename}: No 'tool.babel' section found in file",
                ) from e
            else:
                return {}

        if not isinstance(babel_data, dict):
            raise ConfigurationError(
                f"{filename}: 'tool.babel' should be a table, got {type(babel_data).__name__}",
            )

    elif style == "standalone":
        babel_data = parsed_data
        if "babel" in babel_data:
            raise ConfigurationError(
                f"{filename}: 'babel' should not be present in a stand-alone configuration file",
            )
    else:  # pragma: no cover
        raise ValueError(f"Unknown TOML style {style!r}")

    return babel_data


def _find_pyproject_toml(path: pathlib.Path | None) -> pathlib.Path | None:
    """Find the "pyproject.toml" file to read configuration from.

    The directory hierarchy is presently deliberately *not* searched upwards,
    since relative paths in the configuration are resolved relative to the
    current working directory. This may change in a future version.

    :param path: A path to a file, or a directory containing a ``pyproject.toml``.
                 If set to ``None``, the current working directory will be used.
    """
    if path is None:
        path = pathlib.Path.cwd()

    if path.is_file():
        return path

    pyproject_file = path / "pyproject.toml"
    if pyproject_file.is_file():
        return pyproject_file

    return None


def _parse_pyproject_toml_config(path: pathlib.Path | None, table_name: str | None) -> dict:
    """Parse the Babel config from a "pyproject.toml" file at the specified path."""
    if table_name is None:
        return {}

    path = _find_pyproject_toml(path)
    if not path:
        return {}

    data = path.read_bytes()
    if b"babel" not in data:
        # Can't possibly contain a `tool.babel` table,
        # so don't bother parsing at all (or require a TOML library)
        return {}

    babel_data = _parse_toml(
        BytesIO(data),
        style="pyproject.toml",
        filename=str(path),
        allow_missing_sections=True,
    )

    table = babel_data.get(table_name, {})
    if not isinstance(table, dict):
        raise ConfigurationError(
            f"{path}: 'tool.babel.{table_name}' should be a table, got {type(table).__name__}",
        )
    # Allow spelling keys like the command line options, e.g. `output-file`
    return {key.replace("-", "_"): value for key, value in table.items()}


class BaseError(Exception):
    pass


class OptionError(BaseError):
    pass


class SetupError(BaseError):
    pass


class ConfigurationError(BaseError):
    """
    Raised for errors in configuration files.
    """


def listify_value(arg, split=None):
    """
    Make a list out of an argument.

    Values from `distutils` argument parsing are always single strings;
    values from `optparse` parsing may be lists of strings that may need
    to be further split.

    No matter the input, this function returns a flat list of whitespace-trimmed
    strings, with `None` values filtered out.

    >>> listify_value("foo bar")
    ['foo', 'bar']
    >>> listify_value(["foo bar"])
    ['foo', 'bar']
    >>> listify_value([["foo"], "bar"])
    ['foo', 'bar']
    >>> listify_value([["foo"], ["bar", None, "foo"]])
    ['foo', 'bar', 'foo']
    >>> listify_value("foo, bar, quux", ",")
    ['foo', 'bar', 'quux']

    :param arg: A string or a list of strings
    :param split: The argument to pass to `str.split()`.
    :return:
    """
    out = []

    if not isinstance(arg, (list, tuple)):
        arg = [arg]

    for val in arg:
        if val is None:
            continue
        if isinstance(val, (list, tuple)):
            out.extend(listify_value(val, split=split))
            continue
        out.extend(s.strip() for s in str(val).split(split))
    assert all(isinstance(val, str) for val in out)
    return out


class CommandMixin:
    # This class is a small shim between Distutils commands and
    # optparse option parsing in the frontend command line.

    #: Option name to be input as `args` on the script command line.
    as_args = None

    #: Options which allow multiple values.
    #: This is used by the `optparse` transmogrification code.
    multiple_value_options = ()

    #: Options which are booleans.
    #: This is used by the `optparse` transmogrification code.
    # (This is actually used by distutils code too, but is never
    # declared in the base class.)
    boolean_options = ()

    #: Option aliases, to retain standalone command compatibility.
    #: Distutils does not support option aliases, but optparse does.
    #: This maps the distutils argument name to an iterable of aliases
    #: that are usable with optparse.
    option_aliases = {}

    #: Choices for options that needed to be restricted to specific
    #: list of choices.
    option_choices = {}

    #: The name of the table containing the command's configuration in
    #: a TOML file.
    toml_config_table = None

    #: Log object. To allow replacement in the script command line runner.
    log = log

    no_wrap: bool
    width: int | None

    def __init__(self, dist=None):
        # A less strict version of distutils' `__init__`.
        self.distribution = dist
        self.initialize_options()
        self._dry_run = None
        self.verbose = False
        self.force = None
        self.help = 0
        self.finalized = 0

    def initialize_options(self):  # pragma: no cover
        pass

    def ensure_finalized(self):
        if not self.finalized:
            self.finalize_options()
        self.finalized = 1

    def finalize_options(self):  # pragma: no cover
        raise RuntimeError(
            f"abstract method -- subclass {self.__class__} must override",
        )

    def _finalize_width(self) -> None:
        """Validate and normalize the `--width` / `--no-wrap` pair."""
        if self.no_wrap and self.width:
            raise OptionError("'--no-wrap' and '--width' are mutually exclusive")
        if not self.no_wrap and not self.width:
            self.width = 76
        elif self.width is not None:
            self.width = int(self.width)


class CompileCatalog(CommandMixin):
    description = 'compile message catalogs to binary MO files'
    user_options = [
        ('domain=', 'D',
         "domains of PO files (space separated list, default 'messages')"),
        ('directory=', 'd',
         'path to base directory containing the catalogs'),
        ('input-file=', 'i',
         'name of the input file'),
        ('output-file=', 'o',
         "name of the output file (default "
         "'<output_dir>/<locale>/LC_MESSAGES/<domain>.mo')"),
        ('locale=', 'l',
         'locale of the catalog to compile'),
        ('use-fuzzy', 'f',
         'also include fuzzy translations'),
        ('statistics', None,
         'print statistics about translations'),
    ]  # fmt: skip
    boolean_options = ['use-fuzzy', 'statistics']
    toml_config_table = "compile_catalog"

    def initialize_options(self):
        self.domain = 'messages'
        self.directory = None
        self.input_file = None
        self.output_file = None
        self.locale = None
        self.use_fuzzy = False
        self.statistics = False

    def finalize_options(self):
        self.domain = listify_value(self.domain)
        if not self.input_file and not self.directory:
            raise OptionError('you must specify either the input file or the base directory')
        if not self.output_file and not self.directory:
            raise OptionError('you must specify either the output file or the base directory')

    def run(self):
        n_errors = 0
        for domain in self.domain:
            for errors in self._run_domain(domain).values():
                n_errors += len(errors)
        if n_errors:
            self.log.error('%d errors encountered.', n_errors)
        return 1 if n_errors else 0

    def _get_po_mo_triples(self, domain: str):
        if not self.input_file:
            dir_path = pathlib.Path(self.directory)
            if self.locale:
                lc_messages_path = dir_path / self.locale / "LC_MESSAGES"
                po_file = lc_messages_path / f"{domain}.po"
                yield self.locale, po_file, po_file.with_suffix(".mo")
            else:
                for locale_path in dir_path.iterdir():
                    po_file = locale_path / "LC_MESSAGES" / f"{domain}.po"
                    if po_file.exists():
                        yield locale_path.name, po_file, po_file.with_suffix(".mo")
        else:
            po_file = pathlib.Path(self.input_file)
            if self.output_file:
                mo_file = pathlib.Path(self.output_file)
            else:
                mo_file = (
                    pathlib.Path(self.directory) / self.locale / "LC_MESSAGES" / f"{domain}.mo"
                )
            yield self.locale, po_file, mo_file

    def _run_domain(self, domain):
        locale_po_mo_triples = list(self._get_po_mo_triples(domain))
        if not locale_po_mo_triples:
            raise OptionError(f'no message catalogs found for domain {domain!r}')

        catalogs_and_errors = {}

        for locale, po_file, mo_file in locale_po_mo_triples:
            with open(po_file, 'rb') as infile:
                catalog = read_po(infile, locale)

            if self.statistics:
                translated = 0
                for message in list(catalog)[1:]:
                    if message.string:
                        translated += 1
                percentage = 0
                if len(catalog):
                    percentage = translated * 100 // len(catalog)
                self.log.info(
                    '%d of %d messages (%d%%) translated in %s',
                    translated,
                    len(catalog),
                    percentage,
                    po_file,
                )

            if catalog.fuzzy and not self.use_fuzzy:
                self.log.info('catalog %s is marked as fuzzy, skipping', po_file)
                continue

            catalogs_and_errors[catalog] = catalog_errors = list(catalog.check())
            for message, errors in catalog_errors:
                for error in errors:
                    self.log.error('error: %s:%d: %s', po_file, message.lineno, error)

            self.log.info('compiling catalog %s to %s', po_file, mo_file)

            with open(mo_file, 'wb') as outfile:
                write_mo(outfile, catalog, use_fuzzy=self.use_fuzzy)

        return catalogs_and_errors


def _parse_ignore_dirs(arg):
    """
    Parse ``--ignore-dirs`` values into a flat list of patterns.

    Each value may contain multiple whitespace-separated patterns, so
    ``--ignore-dirs=".venv build"`` is equivalent to repeating the option.
    Patterns containing spaces (for directories such as ``Other Project``)
    can be protected with shell-style quoting or escaping, e.g.
    ``--ignore-dirs='"Other Project" build'`` or
    ``--ignore-dirs='Other\\ Project'``.  A value whose quoting is
    unbalanced falls back to plain whitespace splitting, preserving the
    previous behaviour for patterns containing stray quote characters.

    >>> _parse_ignore_dirs(".venv build")
    ['.venv', 'build']
    >>> _parse_ignore_dirs(['.venv', 'build'])
    ['.venv', 'build']
    >>> _parse_ignore_dirs('"Other Project" build')
    ['Other Project', 'build']
    >>> _parse_ignore_dirs([r"Other\\ Project"])
    ['Other Project']
    >>> _parse_ignore_dirs(None)
    []
    """
    out = []

    if arg is None:
        return out
    if not isinstance(arg, (list, tuple)):
        arg = [arg]

    for val in arg:
        if val is None:
            continue
        if isinstance(val, (list, tuple)):
            out.extend(_parse_ignore_dirs(val))
            continue
        text = str(val)
        try:
            out.extend(shlex.split(text))
        except ValueError:
            out.extend(text.split())
    return [pattern for pattern in out if pattern]


def _make_directory_filter(ignore_patterns):
    """
    Build a directory_filter function based on a list of ignore patterns.
    """

    def cli_directory_filter(dirname):
        basename = os.path.basename(dirname)
        return not any(
            fnmatch.fnmatch(basename, ignore_pattern) for ignore_pattern in ignore_patterns
        )

    return cli_directory_filter


class ExtractMessages(CommandMixin):
    description = 'extract localizable strings from the project code'
    user_options = [
        ('charset=', None,
         'charset to use in the output file (default "utf-8")'),
        ('keywords=', 'k',
         'space-separated list of keywords to look for in addition to the '
         'defaults (may be repeated multiple times)'),
        ('no-default-keywords', None,
         'do not include the default keywords'),
        ('mapping-file=', 'F',
         'path to the mapping configuration file'),
        ('no-location', None,
         'do not include location comments with filename and line number'),
        ('add-location=', None,
         'location lines format. If it is not given or "full", it generates '
         'the lines with both file name and line number. If it is "file", '
         'the line number part is omitted. If it is "never", it completely '
         'suppresses the lines (same as --no-location).'),
        ('omit-header', None,
         'do not include msgid "" entry in header'),
        ('output-file=', 'o',
         'name of the output file'),
        ('width=', 'w',
         'set output line width (default 76)'),
        ('no-wrap', None,
         'do not break long message lines, longer than the output line width, '
         'into several lines'),
        ('sort-output', None,
         'generate sorted output (default False)'),
        ('sort-by-file', None,
         'sort output by file location (default False)'),
        ('msgid-bugs-address=', None,
         'set report address for msgid'),
        ('copyright-holder=', None,
         'set copyright holder in output'),
        ('project=', None,
         'set project name in output'),
        ('version=', None,
         'set project version in output'),
        ('add-comments=', 'c',
         'place comment block with TAG (or those preceding keyword lines) in '
         'output file. Separate multiple TAGs with commas(,)'),  # TODO: Support repetition of this argument
        ('strip-comments', 's',
         'strip the comment TAGs from the comments.'),
        ('input-paths=', None,
         'files or directories that should be scanned for messages. Separate multiple '
         'files or directories with commas(,)'),  # TODO: Support repetition of this argument
        ('input-dirs=', None,  # TODO (3.x): Remove me.
         'alias for input-paths (does allow files as well as directories).'),
        ('ignore-dirs=', None,
         'Patterns for directories to ignore when scanning for messages. '
         'Separate multiple patterns with spaces, quote patterns containing '
         'spaces, or repeat the option (default ".* ._")'),
        ('header-comment=', None,
         'header comment for the catalog'),
        ('last-translator=', None,
         'set the name and email of the last translator in output'),
    ]  # fmt: skip
    boolean_options = [
        'no-default-keywords',
        'no-location',
        'omit-header',
        'no-wrap',
        'sort-output',
        'sort-by-file',
        'strip-comments',
    ]
    as_args = 'input-paths'
    multiple_value_options = (
        'add-comments',
        'keywords',
        'ignore-dirs',
    )
    option_aliases = {
        'keywords': ('--keyword',),
        'mapping-file': ('--mapping',),
        'output-file': ('--output',),
        'strip-comments': ('--strip-comment-tags',),
        'last-translator': ('--last-translator',),
    }
    option_choices = {
        'add-location': ('full', 'file', 'never'),
    }
    toml_config_table = "extract_messages"

    def initialize_options(self):
        self.charset = 'utf-8'
        self.keywords = None
        self.no_default_keywords = False
        self.mapping_file = None
        self.no_location = False
        self.add_location = None
        self.omit_header = False
        self.output_file = None
        self.input_dirs = None
        self.input_paths = None
        self.width = None
        self.no_wrap = False
        self.sort_output = False
        self.sort_by_file = False
        self.msgid_bugs_address = None
        self.copyright_holder = None
        self.project = None
        self.version = None
        self.add_comments = None
        self.strip_comments = False
        self.include_lineno = True
        self.ignore_dirs = None
        self.header_comment = None
        self.last_translator = None

    def finalize_options(self):
        if self.input_dirs:
            if not self.input_paths:
                self.input_paths = self.input_dirs
            else:
                raise OptionError(
                    'input-dirs and input-paths are mutually exclusive',
                )

        keywords = {} if self.no_default_keywords else DEFAULT_KEYWORDS.copy()

        keywords.update(parse_keywords(listify_value(self.keywords)))

        self.keywords = keywords

        if not self.keywords:
            raise OptionError(
                'you must specify new keywords if you disable the default ones',
            )

        if not self.output_file:
            raise OptionError('no output file specified')
        self._finalize_width()

        if self.sort_output and self.sort_by_file:
            raise OptionError(
                "'--sort-output' and '--sort-by-file' are mutually exclusive",
            )

        if self.input_paths:
            if isinstance(self.input_paths, str):
                self.input_paths = re.split(r',\s*', self.input_paths)
        elif self.distribution is not None:
            self.input_paths = list(
                {k.split('.', 1)[0] for k in (self.distribution.packages or ())},
            )
        else:
            self.input_paths = []

        if not self.input_paths:
            raise OptionError("no input files or directories specified")

        for path in self.input_paths:
            if not os.path.exists(path):
                raise OptionError(f"Input path: {path} does not exist")

        self.add_comments = listify_value(self.add_comments or (), ",")

        if self.distribution:
            if not self.project:
                self.project = self.distribution.get_name()
            if not self.version:
                self.version = self.distribution.get_version()

        if self.add_location == 'never':
            self.no_location = True
        elif self.add_location == 'file':
            self.include_lineno = False

        ignore_dirs = _parse_ignore_dirs(self.ignore_dirs)
        if ignore_dirs:
            self.directory_filter = _make_directory_filter(ignore_dirs)
        else:
            self.directory_filter = None

    def _build_callback(self, path: str):
        def callback(filename: str, method: str, options: dict):
            if method == 'ignore':
                return

            # If we explicitly provide a full filepath, just use that.
            # Otherwise, path will be the directory path and filename
            # is the relative path from that dir to the file.
            # So we can join those to get the full filepath.
            if os.path.isfile(path):
                filepath = path
            else:
                filepath = os.path.normpath(os.path.join(path, filename))

            optstr = ''
            if options:
                opt_values = ", ".join(f'{k}="{v}"' for k, v in options.items())
                optstr = f" ({opt_values})"
            self.log.info('extracting messages from %s%s', filepath, optstr)

        return callback

    def run(self):
        mappings = self._get_mappings()
        with open(self.output_file, 'wb') as outfile:
            catalog = Catalog(
                project=self.project,
                version=self.version,
                msgid_bugs_address=self.msgid_bugs_address,
                copyright_holder=self.copyright_holder,
                charset=self.charset,
                header_comment=(self.header_comment or DEFAULT_HEADER),
                last_translator=self.last_translator,
            )

            for path, method_map, options_map in mappings:
                callback = self._build_callback(path)
                if os.path.isfile(path):
                    current_dir = os.getcwd()
                    extracted = check_and_call_extract_file(
                        path,
                        method_map,
                        options_map,
                        callback=callback,
                        comment_tags=self.add_comments,
                        dirpath=current_dir,
                        keywords=self.keywords,
                        strip_comment_tags=self.strip_comments,
                    )
                else:
                    extracted = extract_from_dir(
                        path,
                        method_map,
                        options_map,
                        callback=callback,
                        comment_tags=self.add_comments,
                        directory_filter=self.directory_filter,
                        keywords=self.keywords,
                        strip_comment_tags=self.strip_comments,
                    )
                for filename, lineno, message, comments, context in extracted:
                    if os.path.isfile(path):
                        filepath = filename  # already normalized
                    else:
                        filepath = os.path.normpath(os.path.join(path, filename))

                    catalog.add(
                        message,
                        None,
                        [(filepath, lineno)],
                        auto_comments=comments,
                        context=context,
                    )

            self.log.info('writing PO template file to %s', self.output_file)
            write_po(
                outfile,
                catalog,
                include_lineno=self.include_lineno,
                no_location=self.no_location,
                omit_header=self.omit_header,
                sort_by_file=self.sort_by_file,
                sort_output=self.sort_output,
                width=self.width,
            )

    def _get_mappings(self):
        mappings = []

        if self.mapping_file:
            if self.mapping_file.endswith(".toml"):
                with open(self.mapping_file, "rb") as fileobj:
                    file_style = (
                        "pyproject.toml"
                        if os.path.basename(self.mapping_file) == "pyproject.toml"
                        else "standalone"
                    )
                    method_map, options_map = _parse_mappings_from_toml(
                        fileobj,
                        filename=self.mapping_file,
                        style=file_style,
                    )
            else:
                with open(self.mapping_file) as fileobj:
                    method_map, options_map = parse_mapping_cfg(
                        fileobj,
                        filename=self.mapping_file,
                    )
            for path in self.input_paths:
                mappings.append((path, method_map, options_map))

        elif getattr(self.distribution, 'message_extractors', None):
            message_extractors = self.distribution.message_extractors
            for path, mapping in message_extractors.items():
                if isinstance(mapping, str):
                    method_map, options_map = parse_mapping_cfg(StringIO(mapping))
                else:
                    method_map, options_map = [], {}
                    for pattern, method, options in mapping:
                        method_map.append((pattern, method))
                        options_map[pattern] = _parse_string_options(options or {})
                mappings.append((path, method_map, options_map))

        else:
            for path in self.input_paths:
                mappings.append((path, DEFAULT_MAPPING, {}))

        return mappings


def _init_catalog(*, input_file, output_file, locale: Locale, width: int) -> None:
    with open(input_file, 'rb') as infile:
        # Although reading from the catalog template, read_po must be fed
        # the locale in order to correctly calculate plurals
        catalog = read_po(infile, locale=locale)

    catalog.locale = locale
    catalog.revision_date = datetime.datetime.now(LOCALTZ)
    catalog.fuzzy = False

    if dirname := os.path.dirname(output_file):
        os.makedirs(dirname, exist_ok=True)

    with open(output_file, 'wb') as outfile:
        write_po(outfile, catalog, width=width)


class InitCatalog(CommandMixin):
    description = 'create a new catalog based on a POT file'
    user_options = [
        ('domain=', 'D',
         "domain of PO file (default 'messages')"),
        ('input-file=', 'i',
         'name of the input file'),
        ('output-dir=', 'd',
         'path to output directory'),
        ('output-file=', 'o',
         "name of the output file (default "
         "'<output_dir>/<locale>/LC_MESSAGES/<domain>.po')"),
        ('locale=', 'l',
         'locale for the new localized catalog'),
        ('width=', 'w',
         'set output line width (default 76)'),
        ('no-wrap', None,
         'do not break long message lines, longer than the output line width, '
         'into several lines'),
    ]  # fmt: skip
    boolean_options = ['no-wrap']
    toml_config_table = "init_catalog"

    def initialize_options(self):
        self.output_dir = None
        self.output_file = None
        self.input_file = None
        self.locale = None
        self.domain = 'messages'
        self.no_wrap = False
        self.width = None

    def finalize_options(self):
        if not self.input_file:
            raise OptionError('you must specify the input file')

        if not self.locale:
            raise OptionError('you must provide a locale for the new catalog')
        try:
            self._locale = Locale.parse(self.locale)
        except UnknownLocaleError as e:
            raise OptionError(e) from e

        if not self.output_file and not self.output_dir:
            raise OptionError('you must specify the output directory')
        if not self.output_file:
            lc_messages_path = pathlib.Path(self.output_dir) / self.locale / "LC_MESSAGES"
            self.output_file = str(lc_messages_path / f"{self.domain}.po")

        self._finalize_width()

    def run(self):
        self.log.info(
            'creating catalog %s based on %s',
            self.output_file,
            self.input_file,
        )
        _init_catalog(
            input_file=self.input_file,
            output_file=self.output_file,
            locale=self._locale,
            width=self.width,
        )


class UpdateCatalog(CommandMixin):
    description = 'update message catalogs from a POT file'
    user_options = [
        ('domain=', 'D',
         "domain of PO file (default 'messages')"),
        ('input-file=', 'i',
         'name of the input file'),
        ('output-dir=', 'd',
         'path to base directory containing the catalogs'),
        ('output-file=', 'o',
         "name of the output file (default "
         "'<output_dir>/<locale>/LC_MESSAGES/<domain>.po')"),
        ('omit-header', None,
         "do not include msgid "" entry in header"),
        ('locale=', 'l',
         'locale of the catalog to compile'),
        ('width=', 'w',
         'set output line width (default 76)'),
        ('no-wrap', None,
         'do not break long message lines, longer than the output line width, '
         'into several lines'),
        ('ignore-obsolete=', None,
         'whether to omit obsolete messages from the output'),
        ('init-missing=', None,
         'if any output files are missing, initialize them first'),
        ('no-fuzzy-matching', 'N',
         'do not use fuzzy matching'),
        ('update-header-comment', None,
         'update target header comment'),
        ('previous', None,
         'keep previous msgids of translated messages'),
        ('check=', None,
         'don\'t update the catalog, just return the status. Return code 0 '
         'means nothing would change. Return code 1 means that the catalog '
         'would be updated'),
        ('ignore-pot-creation-date=', None,
         'ignore changes to POT-Creation-Date when updating or checking'),
    ]  # fmt: skip
    boolean_options = [
        'omit-header',
        'no-wrap',
        'ignore-obsolete',
        'init-missing',
        'no-fuzzy-matching',
        'previous',
        'update-header-comment',
        'check',
        'ignore-pot-creation-date',
    ]
    toml_config_table = "update_catalog"

    def initialize_options(self):
        self.domain = 'messages'
        self.input_file = None
        self.output_dir = None
        self.output_file = None
        self.omit_header = False
        self.locale = None
        self.width = None
        self.no_wrap = False
        self.ignore_obsolete = False
        self.init_missing = False
        self.no_fuzzy_matching = False
        self.update_header_comment = False
        self.previous = False
        self.check = False
        self.ignore_pot_creation_date = False

    def finalize_options(self):
        if not self.input_file:
            raise OptionError('you must specify the input file')
        if not self.output_file and not self.output_dir:
            raise OptionError('you must specify the output file or directory')
        if self.output_file and not self.locale:
            raise OptionError('you must specify the locale')

        if self.init_missing:
            if not self.locale:
                raise OptionError(
                    'you must specify the locale for the init-missing option to work',
                )

            try:
                self._locale = Locale.parse(self.locale)
            except UnknownLocaleError as e:
                raise OptionError(e) from e
        else:
            self._locale = None

        self._finalize_width()
        if self.no_fuzzy_matching and self.previous:
            self.previous = False

    def _get_locale_po_file_tuples(self):
        if not self.output_file:
            output_path = pathlib.Path(self.output_dir)
            if self.locale:
                lc_messages_path = output_path / self.locale / "LC_MESSAGES"
                yield self.locale, str(lc_messages_path / f"{self.domain}.po")
            else:
                for locale_path in output_path.iterdir():
                    po_file = locale_path / "LC_MESSAGES" / f"{self.domain}.po"
                    if po_file.exists():
                        yield locale_path.stem, po_file
        else:
            yield self.locale, self.output_file

    def run(self):
        domain = self.domain
        if not domain:
            domain = os.path.splitext(os.path.basename(self.input_file))[0]

        check_status = {}
        locale_po_file_tuples = list(self._get_locale_po_file_tuples())

        if not locale_po_file_tuples:
            raise OptionError(f'no message catalogs found for domain {domain!r}')

        with open(self.input_file, 'rb') as infile:
            template = read_po(infile)

        for locale, filename in locale_po_file_tuples:
            if self.init_missing and not os.path.exists(filename):
                if self.check:
                    check_status[filename] = False
                    continue
                self.log.info(
                    'creating catalog %s based on %s',
                    filename,
                    self.input_file,
                )

                _init_catalog(
                    input_file=self.input_file,
                    output_file=filename,
                    locale=self._locale,
                    width=self.width,
                )

            self.log.info('updating catalog %s based on %s', filename, self.input_file)
            with open(filename, 'rb') as infile:
                catalog = read_po(infile, locale=locale, domain=domain)

            catalog.update(
                template,
                no_fuzzy_matching=self.no_fuzzy_matching,
                update_header_comment=self.update_header_comment,
                update_creation_date=not self.ignore_pot_creation_date,
            )

            tmpname = os.path.join(
                os.path.dirname(filename),
                tempfile.gettempprefix() + os.path.basename(filename),
            )
            try:
                with open(tmpname, 'wb') as tmpfile:
                    write_po(
                        tmpfile,
                        catalog,
                        ignore_obsolete=self.ignore_obsolete,
                        include_previous=self.previous,
                        omit_header=self.omit_header,
                        width=self.width,
                    )
            except Exception:
                os.remove(tmpname)
                raise

            if self.check:
                with open(filename, "rb") as origfile:
                    original_catalog = read_po(origfile)
                with open(tmpname, "rb") as newfile:
                    updated_catalog = read_po(newfile)
                updated_catalog.revision_date = original_catalog.revision_date
                check_status[filename] = updated_catalog.is_identical(original_catalog)
                os.remove(tmpname)
                continue

            try:
                os.rename(tmpname, filename)
            except OSError:
                # We're probably on Windows, which doesn't support atomic
                # renames, at least not through Python
                # If the error is in fact due to a permissions problem, that
                # same error is going to be raised from one of the following
                # operations
                os.remove(filename)
                shutil.copy(tmpname, filename)
                os.remove(tmpname)

        if self.check:
            for filename, up_to_date in check_status.items():
                if up_to_date:
                    self.log.info('Catalog %s is up to date.', filename)
                else:
                    self.log.warning('Catalog %s is out of date.', filename)
            if not all(check_status.values()):
                raise BaseError("Some catalogs are out of date.")
            else:
                self.log.info("All the catalogs are up-to-date.")
            return


def _is_translated(message) -> bool:
    """Whether a message actually carries a translation.

    An empty msgstr (or a plural tuple of empty msgstrs) is not a definition,
    it just means the message is known but untranslated.
    """
    if isinstance(message.string, (list, tuple)):
        return any(message.string)
    return bool(message.string)


class ConcatenateCatalog(CommandMixin):
    description = 'concatenates the specified PO files into single one'
    user_options = [
        ('input-files', None, 'input files'),
        ('output-file=', 'o', 'write output to specified file, the results are written '
                              'to standard output if no output file is specified or if it is \'-\''),
        ('less-than=', '<', 'print messages with less than this many '
                            'definitions, defaults to infinite if not set'),
        ('more-than=', '>', 'print messages with more than this many '
                            'definitions, defaults to 0 if not set'),
        ('unique', 'u', 'shorthand for --less-than=2, requests '
                        'that only unique messages be printed'),
        ('use-first', None, 'use first available translation for each '
                            'message, don\'t merge several translations'),
        ('no-location', None, 'do not include location comments with filename and line number'),
        ('width=', 'w', 'set output line width (default 76)'),
        ('no-wrap', None, 'do not break long message lines, longer than '
                          'the output line width, into several lines'),
        ('sort-output', 's', 'generate sorted output'),
        ('sort-by-file', 'F', 'sort output by file location'),
    ]

    as_args = 'input-files'

    boolean_options = [
        'unique',
        'use-first',
        'no-location',
        'strict',
        'no-wrap',
        'sort-output',
        'sort-by-file',
    ]

    def initialize_options(self):
        self.input_files = None
        self.output_file = None
        self.less_than = None
        self.more_than = 0
        self.unique = False
        self.use_first = False
        self.no_location = None
        self.width = None
        self.no_wrap = False
        self.sort_output = False
        self.sort_by_file = False

    def finalize_options(self):
        if not self.input_files:
            raise OptionError('you must specify the input files')

        self._finalize_width()

        if self.more_than is None:
            self.more_than = 0
        else:
            self.more_than = int(self.more_than)
        if self.less_than is not None:
            self.less_than = int(self.less_than)

        if self.unique:
            if self.less_than is not None or self.more_than:
                raise OptionError("'--unique' is mutually exclusive with '--less-than' and '--more-than'")
            self.less_than = 2

    def _collect_message_info(self):
        templates: list[tuple[str, Catalog]] = []
        message_counts: Counter[_MessageID] = Counter()
        message_strings: dict[_MessageID, set[_MessageID]] = defaultdict(set)

        for filename in self.input_files:
            with open(filename, 'rb') as pofile:
                template = read_po(pofile)
            for message in template:
                if not message.id:
                    continue
                key = template._key_for(message.id, message.context)
                message_counts[key] += 1
                if _is_translated(message):
                    message_strings[key].add(
                        message.string if isinstance(message.string, str) else tuple(message.string),
                    )
            templates.append((filename, template))

        return templates, message_counts, message_strings

    def run(self):
        templates, message_counts, message_strings = self._collect_message_info()

        # Take the header from the first input preferring one that has a locale.
        header_source = next(
            (template for _, template in templates if template.locale is not None),
            templates[0][1],
        )
        catalog = Catalog(fuzzy=False)
        catalog.header_comment = header_source.header_comment
        catalog.mime_headers = header_source.mime_headers

        if len({template.charset for _, template in templates}) > 1:
            # If charsets disagree, use UTF-8 as a common denominator.
            catalog.charset = 'utf-8'

        for path, template in templates:
            for message in template:
                if not message.id:
                    continue

                key = template._key_for(message.id, message.context)
                count = message_counts[key]
                if count <= self.more_than or (self.less_than is not None and count >= self.less_than):
                    continue

                translated = _is_translated(message)
                conflicting = translated and not self.use_first and len(message_strings[key]) > 1

                current = catalog.get(message.id, message.context)
                was_translated = current is not None and _is_translated(current)
                was_fuzzy = current is not None and current.fuzzy
                was_singular = current is not None and not current.pluralizable
                previous_string = current.string if current is not None else None
                catalog[message.id] = message
                stored = catalog.get(message.id, message.context)

                if translated and not was_translated:
                    if stored.pluralizable == message.pluralizable:
                        stored.string = message.string
                        was_fuzzy = message.fuzzy
                    else:
                        # A singular translation for a plural message: keep it as
                        # the first form (like GNU msgcat), but mark it fuzzy.
                        stored.string = (message.string, *([''] * (len(stored.string) - 1)))
                        was_fuzzy = True
                elif was_translated and was_singular and stored.pluralizable and (self.use_first or not translated):
                    # Upgrading to plural would drop the singular translation
                    # (which also wins over a later one with `--use-first`);
                    # keep it as the first form, but mark it fuzzy.
                    # (GNU msgcat keeps the entry singular here instead.)
                    stored.string = (previous_string, *([''] * (len(stored.string) - 1)))
                    was_fuzzy = True

                if was_fuzzy:
                    stored.flags.add('fuzzy')
                elif current is not None:
                    stored.flags.discard('fuzzy')

                if conflicting:
                    filename = os.path.basename(path)
                    catalog.add_conflict(message, filename, template.project, template.version)
                    stored.flags.add('fuzzy')


        output_file = self.output_file
        if not output_file or output_file == '-':
            write_po(
                sys.stdout.buffer,
                catalog,
                width=self.width,
                sort_by_file=self.sort_by_file,
                sort_output=self.sort_output,
                no_location=self.no_location,
            )
        else:
            with open(output_file, 'wb') as outfile:
                write_po(
                    outfile,
                    catalog,
                    width=self.width,
                    sort_by_file=self.sort_by_file,
                    sort_output=self.sort_output,
                    no_location=self.no_location,
                )


class MergeCatalog(CommandMixin):
    description = 'update a PO file by merging it with a newer POT template, optionally using a compendium'
    user_options = [
        ('input-files', None, 'exactly two input files: def.po (obsolete translations); ref.pot (current template)'),
        ('compendium=', 'C', 'additional library of message translations, may be specified more than once'),
        ('compendium-overwrite', None, 'overwrite existing translations with compendium entries'),
        ('no-compendium-comment', None, 'do not add a comment for translations taken from a compendium'),
        ('update', 'U', 'update def.po, do nothing if def.po already up to date'),
        ('output-file=', 'o', 'write output to specified file, the results are written '
                              'to standard output if no output file is specified'),
        ('backup', None, 'make a backup of def.po'),
        ('suffix=', None, 'use SUFFIX as backup suffix instead of ~ (tilde)'),
        ('no-fuzzy-matching', 'N', 'do not use fuzzy matching'),
        ('no-location', None, 'do not include location comments with filename and line number'),
        ('width=', 'w', 'set output line width (default 76)'),
        ('no-wrap', None, 'do not break long message lines, longer '
                          'than the output line width, into several lines'),
        ('sort-output', 's', 'generate sorted output'),
        ('sort-by-file', 'F', 'sort output by file location'),
    ]

    as_args = 'input-files'

    multiple_value_options = (
        'compendium',
    )

    boolean_options = [
        'compendium-overwrite',
        'no-compendium-comment',
        'update',
        'backup',
        'no-fuzzy-matching',
        'no-location',
        'no-wrap',
        'sort-output',
        'sort-by-file',
    ]

    def initialize_options(self):
        self.input_files = None
        self.compendium: list[str] = []
        self.compendium_overwrite = False
        self.no_compendium_comment = False
        self.update = False
        self.output_file = None
        self.backup = False
        self.suffix = '~'
        self.no_fuzzy_matching = False
        self.no_location = False
        self.width = None
        self.no_wrap = False
        self.sort_output = False
        self.sort_by_file = False

    def finalize_options(self):
        if not self.input_files or len(self.input_files) != 2:
            raise OptionError(
                f'exactly two input files are required (def.po and ref.pot), got: {self.input_files!r}',
            )
        if not self.output_file and not self.update:
            raise OptionError('you must specify the output file or use --update')

        self._finalize_width()

        if self.compendium is None:
            self.compendium = []
        elif isinstance(self.compendium, str):
            self.compendium = [self.compendium]

    def _get_messages_from_compendiums(self, compendium_paths):
        for file_path in compendium_paths:
            with open(file_path, 'rb') as pofile:
                catalog = read_po(pofile)
                for message in catalog:
                    yield message, file_path

    def run(self):
        def_file, ref_file = self.input_files

        with open(def_file, 'rb') as pofile:
            catalog = read_po(pofile)
        with open(ref_file, 'rb') as pofile:
            ref_catalog = read_po(pofile)
        catalog.update(
            ref_catalog,
            no_fuzzy_matching=self.no_fuzzy_matching,
        )

        for message, compendium_path in self._get_messages_from_compendiums(self.compendium):
            if not message.id or not _is_translated(message):
                # Only translated compendium entries are of any use.
                continue

            current = catalog.get(message.id, message.context)
            if current is None:
                # The compendium does not add messages missing from the template.
                continue

            if current.pluralizable != message.pluralizable:
                continue

            if _is_translated(current) and not current.fuzzy:
                if not self.compendium_overwrite:
                    # Keep existing translations unless explicitly overwriting them.
                    continue

                # Preserve the translation being replaced as an obsolete message.
                key = catalog._key_for(current.id, current.context)
                catalog.obsolete[key] = current.clone()

            current.string = message.string
            if message.fuzzy:
                current.flags.add('fuzzy')
            else:
                current.flags.discard('fuzzy')

            if not self.no_compendium_comment:
                current.auto_comments.append(compendium_path)

        output_path = def_file if self.update else self.output_file

        if self.update and self.backup:
            shutil.copy(def_file, def_file + self.suffix)

        with open(output_path, 'wb') as outfile:
            write_po(
                outfile,
                catalog,
                no_location=self.no_location,
                width=self.width,
                sort_by_file=self.sort_by_file,
                sort_output=self.sort_output,
            )


class CommandLineInterface:
    """Command-line interface.

    This class provides a simple command-line interface to the message
    extraction and PO file generation functionality.
    """

    usage = '%%prog %s [options] %s'
    version = f'%prog {VERSION}'
    commands = {
        'compile': 'compile message catalogs to MO files',
        'extract': 'extract messages from source files and generate a POT file',
        'init': 'create new message catalogs from a POT file',
        'update': 'update existing message catalogs from a POT file',
        'concat': 'concatenates and merges the specified PO files',
        'merge': 'combines two PO files into one',
    }

    command_classes = {
        'compile': CompileCatalog,
        'extract': ExtractMessages,
        'init': InitCatalog,
        'update': UpdateCatalog,
        'concat': ConcatenateCatalog,
        'merge': MergeCatalog,
    }

    log = None  # Replaced on instance level

    def run(self, argv=None):
        """Main entry point of the command-line interface.

        :param argv: list of arguments passed on the command-line
        """

        if argv is None:
            argv = sys.argv

        self.parser = optparse.OptionParser(
            usage=self.usage % ('command', '[args]'),
            version=self.version,
        )
        self.parser.disable_interspersed_args()
        self.parser.print_help = self._help
        self.parser.add_option(
            "--list-locales",
            dest="list_locales",
            action="store_true",
            help="print all known locales and exit",
        )
        self.parser.add_option(
            "-v",
            "--verbose",
            action="store_const",
            dest="loglevel",
            const=logging.DEBUG,
            help="print as much as possible",
        )
        self.parser.add_option(
            "-q",
            "--quiet",
            action="store_const",
            dest="loglevel",
            const=logging.ERROR,
            help="print as little as possible",
        )
        self.parser.set_defaults(list_locales=False, loglevel=logging.INFO)

        options, args = self.parser.parse_args(argv[1:])

        self._configure_logging(options.loglevel)
        if options.list_locales:
            identifiers = localedata.locale_identifiers()
            id_width = max(len(identifier) for identifier in identifiers) + 1
            for identifier in sorted(identifiers):
                locale = Locale.parse(identifier)
                print(f"{identifier:<{id_width}} {locale.english_name}")
            return 0

        if not args:
            self.parser.error(
                "no valid command or option passed. "
                "Try the -h/--help option for more information.",
            )

        cmdname = args[0]
        if cmdname not in self.commands:
            self.parser.error(f'unknown command "{cmdname}"')

        cmdinst = self._configure_command(cmdname, args[1:])
        return cmdinst.run()

    def _configure_logging(self, loglevel):
        self.log = log
        self.log.setLevel(loglevel)
        # Don't add a new handler for every instance initialization (#227), this
        # would cause duplicated output when the CommandLineInterface as an
        # normal Python class.
        if self.log.handlers:
            handler = self.log.handlers[0]
        else:
            handler = logging.StreamHandler()
            self.log.addHandler(handler)
        handler.setLevel(loglevel)
        formatter = logging.Formatter('%(message)s')
        handler.setFormatter(formatter)

    def _help(self):
        print(self.parser.format_help())
        print("commands:")
        cmd_width = max(8, max(len(command) for command in self.commands) + 1)
        for name, description in sorted(self.commands.items()):
            print(f"  {name:<{cmd_width}} {description}")

    def _parse_config_from_pyproject_toml(self, cmdinst) -> dict:
        pyproject_toml_path_override = os.getenv("BABEL_PYPROJECT_TOML", None)

        if pyproject_toml_path_override in ["none", "skip"]:
            return {}

        elif not pyproject_toml_path_override:
            # The user is relying on default behavior;
            # let's handle config parsing errors gracefully (by logging)
            try:
                return _parse_pyproject_toml_config(None, cmdinst.toml_config_table)

            except ImportError as ie:
                self.log.warning("Could not load TOML parsing library: %s", ie)
                return {}

            except (ConfigurationError, OSError) as e:
                self.log.warning("Ignoring pyproject.toml configuration: %s", e)
                return {}

        # The user specified a pyproject.toml path explicitly;
        # let's crash loudly in case of errors
        path = pathlib.Path(pyproject_toml_path_override)
        if not path.is_file():
            raise ConfigurationError(f"BABEL_PYPROJECT_TOML: {pyproject_toml_path_override} is not a file")
        return _parse_pyproject_toml_config(path, cmdinst.toml_config_table)

    def _configure_command(self, cmdname: str, argv: list[str]) -> CommandMixin:
        cmdclass = self.command_classes[cmdname]
        cmdinst = cmdclass()
        if self.log:
            cmdinst.log = self.log  # Use our logger, not distutils'.
        assert isinstance(cmdinst, CommandMixin)
        cmdinst.initialize_options()

        toml_config = self._parse_config_from_pyproject_toml(cmdinst)
        parser = optparse.OptionParser(
            usage=self.usage % (cmdname, ''),
            description=self.commands[cmdname],
        )
        as_args: str | None = getattr(cmdclass, "as_args", None)
        for long, short, help in cmdclass.user_options:
            name = long.strip("=")
            normalized_name = name.replace("-", "_")
            default = toml_config.get(normalized_name, getattr(cmdinst, normalized_name))
            strs = [f"--{name}"]
            if short:
                strs.append(f"-{short}")
            strs.extend(cmdclass.option_aliases.get(name, ()))
            choices = cmdclass.option_choices.get(name, None)
            if name == as_args:
                parser.usage += f"<{name}>"
            elif name in cmdclass.boolean_options:
                parser.add_option(*strs, action="store_true", default=default, help=help)
            elif name in cmdclass.multiple_value_options:
                default_list = [default] if isinstance(default, str) else default
                parser.add_option(*strs, action="append", default=default_list, help=help, choices=choices)
            else:
                parser.add_option(*strs, help=help, default=default, choices=choices)

        options, args = parser.parse_args(argv)

        if as_args:
            # Read `args` from TOML; `as_args` is the key name, e.g.
            # `input_paths = ...` in `[tool.babel.extract_messages]`
            toml_args = toml_config.get(as_args.replace("-", "_"), [])
            args = args or ([toml_args] if isinstance(toml_args, str) else toml_args)
            setattr(options, as_args.replace('-', '_'), args)

        for key, value in vars(options).items():
            setattr(cmdinst, key, value)

        try:
            cmdinst.ensure_finalized()
        except OptionError as err:
            parser.error(str(err))

        return cmdinst


def main():
    return CommandLineInterface().run(sys.argv)


def parse_mapping(fileobj, filename=None):
    warnings.warn(
        "parse_mapping is deprecated, use parse_mapping_cfg instead",
        DeprecationWarning,
        stacklevel=2,
    )
    return parse_mapping_cfg(fileobj, filename)


def parse_mapping_cfg(fileobj, filename=None):
    """Parse an extraction method mapping from a file-like object.

    :param fileobj: a readable file-like object containing the configuration
                    text to parse
    :param filename: the name of the file being parsed, for error messages
    """
    extractors = {}
    method_map = []
    options_map = {}

    parser = RawConfigParser()
    parser.read_file(fileobj, filename)

    for section in parser.sections():
        if section == 'extractors':
            extractors = dict(parser.items(section))
        else:
            method, pattern = (part.strip() for part in section.split(':', 1))
            method_map.append((pattern, method))
            options_map[pattern] = _parse_string_options(dict(parser.items(section)))

    if extractors:
        for idx, (pattern, method) in enumerate(method_map):
            if method in extractors:
                method = extractors[method]
            method_map[idx] = (pattern, method)

    return method_map, options_map


def _parse_string_options(options: dict[str, str]) -> dict[str, Any]:
    """
    Parse string-formatted options from a mapping configuration.

    The `keywords` and `add_comments` options are parsed into a canonical
    internal format, so they can be merged with global keywords/comment tags
    during extraction.
    """
    options: dict[str, Any] = options.copy()

    if keywords_val := options.pop("keywords", None):
        options['keywords'] = parse_keywords(listify_value(keywords_val))

    if comments_val := options.pop("add_comments", None):
        options['add_comments'] = listify_value(comments_val)

    return options


def _parse_config_object(config: dict, *, filename="(unknown)"):
    extractors = {}
    method_map = []
    options_map = {}

    extractors_read = config.get("extractors", {})
    if not isinstance(extractors_read, dict):
        raise ConfigurationError(
            f"{filename}: extractors: Expected a dictionary, got {type(extractors_read)!r}",
        )
    for method, callable_spec in extractors_read.items():
        if not isinstance(method, str):
            # Impossible via TOML, but could happen with a custom object.
            raise ConfigurationError(
                f"{filename}: extractors: Extraction method must be a string, got {method!r}",
            )
        if not isinstance(callable_spec, str):
            raise ConfigurationError(
                f"{filename}: extractors: Callable specification must be a string, got {callable_spec!r}",
            )
        extractors[method] = callable_spec

    if "mapping" in config:
        raise ConfigurationError(
            f"{filename}: 'mapping' is not a valid key, did you mean 'mappings'?",
        )

    mappings_read = config.get("mappings", [])
    if not isinstance(mappings_read, list):
        raise ConfigurationError(
            f"{filename}: mappings: Expected a list, got {type(mappings_read)!r}",
        )
    for idx, entry in enumerate(mappings_read):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"{filename}: mappings[{idx}]: Expected a dictionary, got {type(entry)!r}",
            )
        entry = entry.copy()

        method = entry.pop("method", None)
        if not isinstance(method, str):
            raise ConfigurationError(
                f"{filename}: mappings[{idx}]: 'method' must be a string, got {method!r}",
            )
        method = extractors.get(method, method)  # Map the extractor name to the callable now

        pattern = entry.pop("pattern", None)
        if not isinstance(pattern, (list, str)):
            raise ConfigurationError(
                f"{filename}: mappings[{idx}]: 'pattern' must be a list or a string, got {pattern!r}",
            )
        if not isinstance(pattern, list):
            pattern = [pattern]

        if keywords_val := entry.pop("keywords", None):
            if isinstance(keywords_val, str):
                entry["keywords"] = parse_keywords(listify_value(keywords_val))
            elif isinstance(keywords_val, list):
                entry["keywords"] = parse_keywords(keywords_val)
            else:
                raise ConfigurationError(
                    f"{filename}: mappings[{idx}]: 'keywords' must be a string or list, got {keywords_val!r}",
                )

        if comments_val := entry.pop("add_comments", None):
            if isinstance(comments_val, str):
                entry["add_comments"] = [comments_val]
            elif isinstance(comments_val, list):
                entry["add_comments"] = comments_val
            else:
                raise ConfigurationError(
                    f"{filename}: mappings[{idx}]: 'add_comments' must be a string or list, got {comments_val!r}",
                )

        for pat in pattern:
            if not isinstance(pat, str):
                raise ConfigurationError(
                    f"{filename}: mappings[{idx}]: 'pattern' elements must be strings, got {pat!r}",
                )
            method_map.append((pat, method))
            options_map[pat] = entry

    return method_map, options_map


def _parse_mappings_from_toml(
    fileobj: BinaryIO,
    filename: str = "(unknown)",
    style: Literal["standalone", "pyproject.toml"] = "standalone",
):
    """Parse an extraction method mapping from a binary file-like object.

    .. warning: As of this version of Babel, this is a private API subject to changes.

    :param fileobj: a readable binary file-like object containing the configuration TOML to parse
    :param filename: the name of the file being parsed, for error messages
    :param style: whether the file is in the style of a `pyproject.toml` file, i.e. whether to look for `tool.babel`.
    """
    parsed_data = _parse_toml(fileobj, style=style, filename=filename)
    return _parse_config_object(parsed_data, filename=filename)


def _parse_spec(s: str) -> tuple[int | None, tuple[int | tuple[int, str], ...]]:
    inds = []
    number = None
    for x in s.split(','):
        if x[-1] == 't':
            number = int(x[:-1])
        elif x[-1] == 'c':
            inds.append((int(x[:-1]), 'c'))
        else:
            inds.append(int(x))
    return number, tuple(inds)


def parse_keywords(strings: Iterable[str] = ()):
    """Parse keywords specifications from the given list of strings.

    >>> import pprint
    >>> keywords = ['_', 'dgettext:2', 'dngettext:2,3', 'pgettext:1c,2',
    ...             'polymorphic:1', 'polymorphic:2,2t', 'polymorphic:3c,3t']
    >>> pprint.pprint(parse_keywords(keywords))
    {'_': None,
     'dgettext': (2,),
     'dngettext': (2, 3),
     'pgettext': ((1, 'c'), 2),
     'polymorphic': {None: (1,), 2: (2,), 3: ((3, 'c'),)}}

    The input keywords are in GNU Gettext style; see :doc:`cmdline` for details.

    The output is a dictionary mapping keyword names to a dictionary of specifications.
    Keys in this dictionary are numbers of arguments, where ``None`` means that all numbers
    of arguments are matched, and a number means only calls with that number of arguments
    are matched (which happens when using the "t" specifier). However, as a special
    case for backwards compatibility, if the dictionary of specifications would
    be ``{None: x}``, i.e., there is only one specification and it matches all argument
    counts, then it is collapsed into just ``x``.

    A specification is either a tuple or None. If a tuple, each element can be either a number
    ``n``, meaning that the nth argument should be extracted as a message, or the tuple
    ``(n, 'c')``, meaning that the nth argument should be extracted as context for the
    messages. A ``None`` specification is equivalent to ``(1,)``, extracting the first
    argument.
    """
    keywords = {}
    for string in strings:
        if ':' in string:
            funcname, spec_str = string.split(':')
            number, spec = _parse_spec(spec_str)
        else:
            funcname = string
            number = None
            spec = None
        keywords.setdefault(funcname, {})[number] = spec

    # For best backwards compatibility, collapse {None: x} into x.
    for k, v in keywords.items():
        if set(v) == {None}:
            keywords[k] = v[None]

    return keywords


def __getattr__(name: str):
    # Re-exports for backwards compatibility;
    # `setuptools_frontend` is the canonical import location.
    if name in {
        'check_message_extractors',
        'compile_catalog',
        'extract_messages',
        'init_catalog',
        'update_catalog',
    }:
        from babel.messages import setuptools_frontend

        return getattr(setuptools_frontend, name)

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == '__main__':
    main()
