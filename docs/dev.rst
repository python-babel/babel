Babel Development
=================

Babel as a library has a long history that goes back to the Trac project.
Since then it has evolved into an independently developed project that
implements data access for the `Unicode CLDR project <https://cldr.unicode.org/>`_.

This document tries to explain as best as possible the general rules of
the project in case you want to help out developing.

Tracking the CLDR
-----------------

Generally the goal of the project is to work as closely as possible with
the `CLDR data <https://cldr.unicode.org/index/charts>`_.  This has in the
past caused some frustrating problems
because the data is entirely out of our hand.  To minimize the frustration
we generally deal with CLDR updates the following way:

*   Bump the CLDR data only with a major release of Babel.
*   Never perform custom bugfixes on the CLDR data.
*   Never work around CLDR bugs within Babel. If you find a problem in
    the data, report it upstream.
*   Adjust the parsing of the data as soon as possible, otherwise this
    will spiral out of control later. This is especially the case for
    bigger updates that change pluralization and more.
*   Try not to test against specific CLDR data that is likely to change.

Python Versions
---------------

At the moment the following Python versions should be supported:

*   Python 3.9 and up
*   PyPy 3.9 and up

Unicode
-------

Unicode is a big deal in Babel. Here is how the rules are set up:

*   internally everything is unicode that makes sense to have as unicode.
*   Encode / decode at boundaries explicitly.  Never assume an encoding in
    a way it cannot be overridden.  utf-8 should be generally considered
    the default encoding.

Dates and Timezones
-------------------

Babel's timezone support relies on ``zoneinfo``, however callers may still pass
``pytz`` timezone objects so Babel should assume that any timezone objects can
be from either of these modules.

Assumptions to make:

*   use UTC where possible.
*   be super careful with local time.  Do not use local time without
    knowing the exact timezone.
*   `time` without date is a very useless construct.  Do not try to
    support timezones for it.  If you do, assume that the current local
    date is assumed and not utc date.

Preparing a release
-------------------

Before tagging a release, check that the package version in
``babel/__init__.py``, the release version in ``docs/conf.py`` and the heading in
``CHANGES.rst`` agree. Run the tests and check that the release artifacts build.
From a clean checkout with a virtual environment activated, run::

    python -m pip install build -e .
    make import-cldr
    python -m build

The CLDR import generates the locale data required in both distributions. Check
that both distributions in ``dist/`` contain the generated data, including
``babel/global.dat`` and the files in ``babel/locale-data/``.

The `CI workflow
<https://github.com/python-babel/babel/blob/master/.github/workflows/ci.yml>`_
builds the distributions for pull requests and pushes to ``master`` or
``*-maint`` branches without publishing them. When a maintainer pushes a
``vX.Y.Z`` tag matching the package version, the workflow publishes that run's
distributions to PyPI and creates a draft GitHub release with the files and build
provenance. Review the draft before publishing it on GitHub. Do not upload the
local test build: CI publishes its own build from the tagged revision.
