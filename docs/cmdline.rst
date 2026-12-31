.. -*- mode: rst; encoding: utf-8 -*-

.. _cmdline:

======================
Command-Line Interface
======================

Babel includes a command-line interface for working with message catalogs,
similar to the various GNU ``gettext`` tools commonly available on Linux/Unix
systems.


When properly installed, Babel provides a script called ``pybabel``::

    $ pybabel --help
    Usage: pybabel command [options] [args]

    Options:
      --version       show program's version number and exit
      -h, --help      show this help message and exit
      --list-locales  print all known locales and exit
      -v, --verbose   print as much as possible
      -q, --quiet     print as little as possible

    commands:
      compile  compile message catalogs to MO files
      extract  extract messages from source files and generate a POT file
      init     create new message catalogs from a POT file
      update   update existing message catalogs from a POT file

The ``pybabel`` script provides a number of sub-commands that do the actual
work. Those sub-commands are described below.

Configuration in ``pyproject.toml``
===================================

The ``extract``, ``init``, ``update`` and ``compile`` sub-commands read option
defaults from ``[tool.babel.<command>]`` in ``pyproject.toml`` in the current
directory. A future version of Babel may extend this to look in parent directories.

Keys are long option names (dashes or underscores), but command line options
take precedence::

    [tool.babel.extract_messages]
    output_file = "locale/messages.pot"
    input_paths = ["src"]
    add_comments = ["TRANSLATORS:"]
    mapping_file = "pyproject.toml"

    [tool.babel.compile_catalog]
    directory = "locale"
    use_fuzzy = true

The table names are ``extract_messages``, ``init_catalog``, ``update_catalog``
and ``compile_catalog``. Relative paths are relative to the current directory.

Set ``BABEL_PYPROJECT_TOML`` to read a different file instead,
or to ``skip`` to not read any.


compile
=======

The ``compile`` sub-command can be used to compile translation catalogs into
binary MO files::

    $ pybabel compile --help
    Usage: pybabel compile [options]

    compile message catalogs to MO files

    Options:
      -h, --help            show this help message and exit
      -D DOMAIN, --domain=DOMAIN
                            domains of PO files (space separated list, default
                            'messages')
      -d DIRECTORY, --directory=DIRECTORY
                            path to base directory containing the catalogs
      -i INPUT_FILE, --input-file=INPUT_FILE
                            name of the input file
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE
                            name of the output file (default
                            '<output_dir>/<locale>/LC_MESSAGES/<domain>.mo')
      -l LOCALE, --locale=LOCALE
                            locale of the catalog to compile
      -f, --use-fuzzy       also include fuzzy translations
      --statistics          print statistics about translations

If ``directory`` is specified, but ``output-file`` is not, the default filename
of the output file will be::

    <directory>/<locale>/LC_MESSAGES/<domain>.mo

If neither the ``input_file`` nor the ``locale`` option is set, this command
looks for all catalog files in the base directory that match the given domain,
and compiles each of them to MO files in the same directory.


extract
=======

The ``extract`` sub-command can be used to extract localizable messages from
a collection of source files::

    $ pybabel extract --help
    Usage: pybabel extract [options] <input-paths>

    extract messages from source files and generate a POT file

    Options:
      -h, --help            show this help message and exit
      --charset=CHARSET     charset to use in the output file (default "utf-8")
      -k KEYWORDS, --keywords=KEYWORDS, --keyword=KEYWORDS
                            space-separated list of keywords to look for in
                            addition to the defaults (may be repeated multiple
                            times)
      --no-default-keywords
                            do not include the default keywords
      -F MAPPING_FILE, --mapping-file=MAPPING_FILE, --mapping=MAPPING_FILE
                            path to the mapping configuration file
      --no-location         do not include location comments with filename and
                            line number
      --add-location=ADD_LOCATION
                            location lines format. If it is not given or "full",
                            it generates the lines with both file name and line
                            number. If it is "file", the line number part is
                            omitted. If it is "never", it completely suppresses
                            the lines (same as --no-location).
      --omit-header         do not include msgid "" entry in header
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE, --output=OUTPUT_FILE
                            name of the output file
      -w WIDTH, --width=WIDTH
                            set output line width (default 76)
      --no-wrap             do not break long message lines, longer than the
                            output line width, into several lines
      --sort-output         generate sorted output (default False)
      --sort-by-file        sort output by file location (default False)
      --msgid-bugs-address=MSGID_BUGS_ADDRESS
                            set report address for msgid
      --copyright-holder=COPYRIGHT_HOLDER
                            set copyright holder in output
      --project=PROJECT     set project name in output
      --version=VERSION     set project version in output
      -c ADD_COMMENTS, --add-comments=ADD_COMMENTS
                            place comment block with TAG (or those preceding
                            keyword lines) in output file. Separate multiple TAGs
                            with commas(,)
      -s, --strip-comments, --strip-comment-tags
                            strip the comment TAGs from the comments.
      --input-dirs=INPUT_DIRS
                            alias for input-paths (does allow files as well as
                            directories).
      --ignore-dirs=IGNORE_DIRS
                            Patterns for directories to ignore when scanning for
                            messages. Separate multiple patterns with spaces
                            (default ".* ._")
      --header-comment=HEADER_COMMENT
                            header comment for the catalog


The meaning of ``--keyword`` values is as follows:

- Pass a simple identifier like ``_`` to extract the first (and only the first)
  argument of all function calls to ``_``,

- To extract other arguments than the first, add a colon and the argument
  indices separated by commas. For example, the ``dngettext`` function
  typically expects translatable strings as second and third arguments,
  so you could pass ``dngettext:2,3``.

- Some arguments should not be interpreted as translatable strings, but
  context strings. For that, append "c" to the argument index. For example:
  ``pgettext:1c,2``.

- In C++ and Python, you may have functions that behave differently
  depending on how many arguments they take. For this use case, you can
  add an integer followed by "t" after the colon. In this case, the
  keyword will only match a function invocation if it has the specified
  total number of arguments.  For example, if you have a function
  ``foo`` that behaves as ``gettext`` (argument is a message) or
  ``pgettext`` (arguments are a context and a message) depending on
  whether it takes one or two arguments, you can pass
  ``--keyword=foo:1,1t --keyword=foo:1c,2,2t``.

The default keywords are equivalent to passing ::

  --keyword=_
  --keyword=gettext
  --keyword=ngettext:1,2
  --keyword=ugettext
  --keyword=ungettext:1,2
  --keyword=dgettext:2
  --keyword=dngettext:2,3
  --keyword=N_
  --keyword=pgettext:1c,2
  --keyword=npgettext:1c,2,3



init
====

The `init` sub-command creates a new translations catalog based on a PO
template file::

    $ pybabel init --help
    Usage: pybabel init [options]

    create new message catalogs from a POT file

    Options:
      -h, --help            show this help message and exit
      -D DOMAIN, --domain=DOMAIN
                            domain of PO file (default 'messages')
      -i INPUT_FILE, --input-file=INPUT_FILE
                            name of the input file
      -d OUTPUT_DIR, --output-dir=OUTPUT_DIR
                            path to output directory
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE
                            name of the output file (default
                            '<output_dir>/<locale>/LC_MESSAGES/<domain>.po')
      -l LOCALE, --locale=LOCALE
                            locale for the new localized catalog
      -w WIDTH, --width=WIDTH
                            set output line width (default 76)
      --no-wrap             do not break long message lines, longer than the
                            output line width, into several lines

update
======

The `update` sub-command updates an existing new translations catalog based on
a PO template file::

    $ pybabel update --help
    Usage: pybabel update [options]

    update existing message catalogs from a POT file

    Options:
      -h, --help            show this help message and exit
      -D DOMAIN, --domain=DOMAIN
                            domain of PO file (default 'messages')
      -i INPUT_FILE, --input-file=INPUT_FILE
                            name of the input file
      -d OUTPUT_DIR, --output-dir=OUTPUT_DIR
                            path to base directory containing the catalogs
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE
                            name of the output file (default
                            '<output_dir>/<locale>/LC_MESSAGES/<domain>.po')
      --omit-header         do not include msgid  entry in header
      -l LOCALE, --locale=LOCALE
                            locale of the catalog to compile
      -w WIDTH, --width=WIDTH
                            set output line width (default 76)
      --no-wrap             do not break long message lines, longer than the
                            output line width, into several lines
      --ignore-obsolete     whether to omit obsolete messages from the output
      --init-missing        if any output files are missing, initialize them first
      -N, --no-fuzzy-matching
                            do not use fuzzy matching
      --update-header-comment
                            update target header comment
      --no-fuzzy-flags       do not mark fuzzy matches as fuzzy
      --previous            keep previous msgids of translated messages


If ``output_dir`` is specified, but ``output-file`` is not, the default
filename of the output file will be::

    <output_dir>/<locale>/LC_MESSAGES/<domain>.po

If neither the ``output_file`` nor the ``locale`` option is set, this command
looks for all catalog files in the base directory that match the given domain,
and updates each of them.

When correcting source text without changing its meaning, such as fixing a
spelling error, ``--no-fuzzy-flags`` reuses approximately matched translations
without adding a ``fuzzy`` flag just because the message ID changed. Use this
option only when the existing translations are known to remain valid. Existing
``fuzzy`` flags are preserved, and changes to the singular/plural structure or
the number of plural translations still mark a message as fuzzy.

This differs from ``--no-fuzzy-matching``, which disables approximate matching
and therefore does not reuse translations for changed message IDs.

.. note::

   ``--no-fuzzy-flags`` applies to all approximate matches during the update,
   not only spelling corrections. Similar source messages can differ in meaning:
   for example, changing "Enable notifications" to "Disable notifications" may
   reuse the old translation without adding a ``fuzzy`` flag. Review the reused
   translations to ensure they remain valid.

concat
======

The ``concat`` command merges multiple PO files into one. If a message has
different translations in different PO files, the conflicting translations are
marked with a conflict comment and the message itself is marked with a ``fuzzy`` flag::

    $ pybabel concat --help
    Usage: pybabel concat [options] <input-files>

    concatenates the specified PO files into single one

    Options:
      -h, --help            show this help message and exit
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE
                            write output to specified file, the results are written
                            to standard output if no output file is specified or if it is '-'
      --less-than=NUMBER    print messages with less than this many
                            definitions, defaults to infinite if not set
      --more-than=NUMBER    print messages with more than this many
                            definitions, defaults to 0 if not set
      -u, --unique          shorthand for --less-than=2, requests
                            that only unique messages be printed
      --use-first           use first available translation for each
                            message, don't merge several translations
      --no-location         do not include location comments with filename and line number
      -w WIDTH, --width=WIDTH
                            set output line width (default 76)
      --no-wrap             do not break long message lines, longer than
                            the output line width, into several lines
      -s, --sort-output     generate sorted output
      -F, --sort-by-file    sort output by file location

merge
=====

The ``merge`` command allows updating files, optionally using a compendium as a translation memory::

    $ pybabel merge --help
    Usage: pybabel merge [options] <input-files>

    update a PO file by merging it with a newer POT template, optionally using a compendium

    Options:
      -C COMPENDIUM_FILE, --compendium=COMPENDIUM_FILE
                            additional library of message translations, may
                            be specified more than once
      --compendium-overwrite
                            overwrite existing translations with compendium entries
      --no-compendium-comment
                            do not add a comment for translations taken from a compendium
      -U, --update          update def.po, do nothing if def.po already up to date
      -o OUTPUT_FILE, --output-file=OUTPUT_FILE
                            write output to specified file, the results are written
                            to standard output if no output file is specified
      --backup              make a backup of def.po
      --suffix=SUFFIX       use SUFFIX as backup suffix instead of ~ (tilde)
      -N, --no-fuzzy-matching
                            do not use fuzzy matching
      --no-location         do not include location comments with filename and line number
      -w WIDTH, --width=WIDTH
                            set output line width (default 76)
      --no-wrap             do not break long message lines, longer
                            than the output line width, into several lines
      -s, --sort-output     generate sorted output
      -F, --sort-by-file    sort output by file location

The ``input-files`` option accepts exactly two arguments: a file with obsolete translations, and
the current template file for updating translations.

The ``compendium`` option can be specified multiple times to use several compendiums.
The compendium can be used in two modes:

- Default mode: translations from the compendium are used only if they are missing in the output file.
- Compendium overwrite mode: when using the ``--compendium-overwrite`` option, translations
  from the compendium take priority and replace those in the output file.

The ``backup`` option is used to create a backup copy of the def.po file before updating it.
The ``suffix`` option allows you to specify a custom suffix for the backup file (defaulting to ``~``).

concat and merge usage scenarios
=================================

1. Merging Multiple PO Files (`concat`)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Usage:**
`pybabel concat [options] <po_files>`
Suppose you manage a project with several PO files for the same language (for example, modules or plugins have their own translations), and you want to combine them into a single file for further work or for delivery to translators.

**Example:**

.. code-block:: shell

    pybabel concat -o merged.po module1.po module2.po module3.po

**Features:**

- If the same string has different translations in different files, the resulting file for that string will include a special comment ``#-#-#-#-#  <file> (PROJECT VERSION)  #-#-#-#-#`` and the message will be marked with the ``fuzzy`` flag—this is useful for later manual conflict resolution.
- You can keep only unique strings using the ``-u`` (`--less-than=2`) option.
- Use `--use-first` to take only the first encountered translation for each string, skipping automatic merging of multiple options.
- Output can be sorted alphabetically or by source file (options `-s`, `-F`).

**Typical Use Case:**

    A project has translations from different teams. Before releasing, you need to gather all translations into one file, resolve possible conflicts, and provide the finalized version to translators for review.


2. Updating Translations with a Template and Compendium (`merge`)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Usage:**
`pybabel merge [options] def.po ref.pot`
You need to update an existing translation file (`def.po`) based on a new template (`ref.pot`), reusing translations from an additional translation memory (compendium).

**Example:**

.. code-block:: shell

    pybabel merge -C my-compendium.po --backup def.po ref.pot

**Features:**

- The compendium (`-C`) allows you to pull translations from a shared translation memory. Multiple compendiums can be used.
- By default, translations from the compendium are used only for new or missing entries in `def.po`.
- The `--compendium-overwrite` option allows overwriting existing translations with those found in the compendium (helpful for terminology standardization).
- When a translation from the compendium is used, a comment is automatically added (this can be disabled with `--no-compendium-comment`).
- The `--backup` flag saves a backup copy of your file before updating (`~` suffix by default, configurable with `--suffix`).

**Typical Use Case:**

    After a release, a new translation template is provided. The team decides to enrich the translation by leveraging a common compendium in order to improve quality and unify terms. The merge command is run with the compendium and backup options enabled.
