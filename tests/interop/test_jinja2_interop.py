import io
import pathlib

import pytest

from babel.messages import extract as extract_module
from babel.messages import frontend

jinja2 = pytest.importorskip("jinja2")

jinja2_data_path = pathlib.Path(__file__).parent / "jinja2_data"

# Uses the ``{% do %}`` statement, which requires the ``jinja2.ext.do``
# extension; without it, the template fails to parse.
DO_TEMPLATE = b"""\
{% set mydict = {} %}
{% for c in [1, 2, 3] %}
  {% do mydict.update({"foo": "bar"}) %}
{% endfor %}
{{ _("Hello!") }}
"""


def test_jinja2_interop(monkeypatch, tmp_path):
    """
    Test that babel can extract messages from Jinja2 templates.
    """
    monkeypatch.chdir(jinja2_data_path)
    cli = frontend.CommandLineInterface()
    pot_file = tmp_path / "messages.pot"
    cli.run(['pybabel', 'extract', '--mapping', 'mapping.cfg', '-o', str(pot_file), '.'])
    assert '"Hello, %(name)s!"' in pot_file.read_text()


def test_jinja2_unparsable_template_warns(capsys):
    """
    A template that fails to parse (here: ``{% do %}`` without the
    extension configured) must not silently yield zero messages;
    extraction warns about the syntax error instead.
    """
    messages = list(
        extract_module.extract(
            'jinja2',
            io.BytesIO(DO_TEMPLATE),
            extract_module.DEFAULT_KEYWORDS,
            (),
            {'encoding': 'utf-8'},
        ),
    )
    assert messages == []
    err = capsys.readouterr().err
    assert "warning: Jinja2 template could not be parsed" in err
    assert "unknown tag 'do'" in err
    assert "jinja2.ext.do" in err


def test_jinja2_unparsable_template_silent_true(capsys):
    """
    An explicit ``silent = true`` keeps the old behaviour: no warning,
    no messages, no error.
    """
    messages = list(
        extract_module.extract(
            'jinja2',
            io.BytesIO(DO_TEMPLATE),
            extract_module.DEFAULT_KEYWORDS,
            (),
            {'encoding': 'utf-8', 'silent': 'true'},
        ),
    )
    assert messages == []
    assert capsys.readouterr().err == ""


def test_jinja2_unparsable_template_silent_false():
    """
    An explicit ``silent = false`` keeps raising the syntax error.
    """
    with pytest.raises(jinja2.exceptions.TemplateSyntaxError):
        list(
            extract_module.extract(
                'jinja2',
                io.BytesIO(DO_TEMPLATE),
                extract_module.DEFAULT_KEYWORDS,
                (),
                {'encoding': 'utf-8', 'silent': 'false'},
            ),
        )


def test_jinja2_do_template_with_extension(capsys):
    """
    With the extension configured, the same template extracts normally
    and produces no warning.
    """
    messages = list(
        extract_module.extract(
            'jinja2',
            io.BytesIO(DO_TEMPLATE),
            extract_module.DEFAULT_KEYWORDS,
            (),
            {'encoding': 'utf-8', 'extensions': 'jinja2.ext.do'},
        ),
    )
    assert messages == [(5, 'Hello!', [], None)]
    assert capsys.readouterr().err == ""


def test_jinja2_unparsable_template_warns_via_extract_from_dir(tmp_path, capsys):
    """
    The warning also fires (naming the file) when extracting from a
    directory, as ``pybabel extract`` does.
    """
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "test.html").write_bytes(DO_TEMPLATE)
    messages = list(
        extract_module.extract_from_dir(
            str(tmp_path),
            [('templates/**.html', 'jinja2')],
            {'templates/**.html': {'encoding': 'utf-8'}},
        ),
    )
    assert messages == []
    err = capsys.readouterr().err
    assert "test.html: warning: Jinja2 template could not be parsed" in err
