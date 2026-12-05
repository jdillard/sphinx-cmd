import tempfile
from pathlib import Path
from unittest.mock import Mock

from sphinx_cmd.commands.intersphinx import (
    execute,
    find_rst_files,
    get_intersphinx_inventories,
    migrate_content,
)

INVENTORIES = {"python", "sphinx", "glossary"}

CONF_PY = """
extensions = ["sphinx.ext.intersphinx"]
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
}
"""


def make_args(tmpdir, dry_run):
    args = Mock()
    args.context = tmpdir
    args.dry_run = dry_run
    args.verbose = False
    return args


def test_find_rst_files():
    """Test finding RST files in a directory tree."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "test1.rst").touch()
        (Path(tmpdir) / "test2.txt").touch()  # Not RST
        subdir = Path(tmpdir) / "subdir"
        subdir.mkdir()
        (subdir / "test3.rst").touch()

        files = find_rst_files(tmpdir)
        rst_files = [Path(f).name for f in files]

        assert "test1.rst" in rst_files
        assert "test3.rst" in rst_files
        assert "test2.txt" not in str(files)


def test_get_inventories_dict_literal():
    """Test reading inventory names from a dict literal."""
    with tempfile.TemporaryDirectory() as tmpdir:
        conf = Path(tmpdir) / "conf.py"
        conf.write_text(
            'intersphinx_mapping = {"python": ("a", None), "sphinx": ("b", None)}\n'
        )
        assert get_intersphinx_inventories(conf) == {"python", "sphinx"}


def test_get_inventories_subscript_and_update():
    """Test reading inventory names from item assignment and update()."""
    with tempfile.TemporaryDirectory() as tmpdir:
        conf = Path(tmpdir) / "conf.py"
        conf.write_text(
            "intersphinx_mapping = {}\n"
            'intersphinx_mapping["python"] = ("a", None)\n'
            'intersphinx_mapping.update({"sphinx": ("b", None)})\n'
        )
        assert get_intersphinx_inventories(conf) == {"python", "sphinx"}


def test_get_inventories_missing():
    """Test that a conf.py without intersphinx_mapping returns None."""
    with tempfile.TemporaryDirectory() as tmpdir:
        conf = Path(tmpdir) / "conf.py"
        conf.write_text("project = 'test'\n")
        assert get_intersphinx_inventories(conf) is None


def test_migrate_ref_no_title():
    """Test migrating :ref: without title."""
    content = "See :ref:`python:string-methods` for details."
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert new_content == "See :external+python:ref:`string-methods` for details."


def test_migrate_doc_no_title():
    """Test migrating :doc: without title."""
    content = "See :doc:`sphinx:usage/configuration` for configuration."
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert (
        new_content
        == "See :external+sphinx:doc:`usage/configuration` for configuration."
    )


def test_migrate_term_no_title():
    """Test migrating :term: without title."""
    content = "See :term:`glossary:builder` definition."
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert new_content == "See :external+glossary:term:`builder` definition."


def test_migrate_ref_with_title():
    """Test migrating :ref: with title."""
    content = "See :ref:`String Methods <python:string-methods>` for details."
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert (
        new_content
        == "See :external+python:ref:`String Methods <string-methods>` for details."
    )


def test_migrate_doc_with_title():
    """Test migrating :doc: with title."""
    content = "See :doc:`Configuration Guide <sphinx:usage/configuration>` for details."
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert new_content == (
        "See :external+sphinx:doc:`Configuration Guide <usage/configuration>` "
        "for details."
    )


def test_migrate_multiple_references():
    """Test migrating multiple references in same content."""
    content = """
Check :ref:`python:string-methods` and :doc:`sphinx:usage/configuration`.
Also see :ref:`API Reference <python:library/index>` for more.
"""
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 3
    assert ":external+python:ref:`string-methods`" in new_content
    assert ":external+sphinx:doc:`usage/configuration`" in new_content
    assert ":external+python:ref:`API Reference <library/index>`" in new_content


def test_unknown_prefix_not_migrated():
    """Test that local labels containing a colon are left alone."""
    content = (
        "See :ref:`api:foo` and :ref:`Foo <api:foo>` "
        "but :ref:`python:bar` is external."
    )
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert ":ref:`api:foo`" in new_content
    assert ":ref:`Foo <api:foo>`" in new_content
    assert ":external+python:ref:`bar`" in new_content


def test_domain_qualified_roles_not_migrated():
    """Test that domain-qualified roles are left alone rather than mangled."""
    content = ":std:ref:`python:foo` and :std:doc:`Title <python:bar>`"
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 0
    assert new_content == content


def test_no_migration_needed():
    """Test content without old intersphinx syntax."""
    content = """
Regular :ref:`local-reference` stays unchanged.
Already migrated :external+python:ref:`string-methods` stays unchanged.
"""
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 0
    assert new_content == content


def test_preserve_surrounding_content():
    """Test that surrounding content is preserved."""
    content = """
Title
=====

Some text before :ref:`python:example` and after.

.. code-block:: python

   print("hello")
"""
    new_content, count = migrate_content(content, INVENTORIES)

    assert count == 1
    assert "Title\n=====" in new_content
    assert "Some text before :external+python:ref:`example` and after." in new_content
    assert ".. code-block:: python" in new_content
    assert 'print("hello")' in new_content


def test_execute_dry_run():
    """Test execute with dry-run mode."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "conf.py").write_text(CONF_PY)

        rst_file = Path(tmpdir) / "test.rst"
        original_content = "See :ref:`python:example` for details."
        rst_file.write_text(original_content)

        execute(make_args(tmpdir, dry_run=True))

        # File should not be modified in dry-run mode
        assert rst_file.read_text() == original_content


def test_execute_actual_migration():
    """Test execute with actual file modification."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "conf.py").write_text(CONF_PY)

        rst_file = Path(tmpdir) / "test.rst"
        rst_file.write_text("See :ref:`python:example` and local :ref:`api:thing`.")

        execute(make_args(tmpdir, dry_run=False))

        assert rst_file.read_text() == (
            "See :external+python:ref:`example` and local :ref:`api:thing`."
        )


def test_execute_no_mapping(capsys):
    """Test execute aborts when conf.py has no intersphinx_mapping."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "conf.py").write_text("project = 'test'\n")

        rst_file = Path(tmpdir) / "test.rst"
        original_content = "See :ref:`python:example` for details."
        rst_file.write_text(original_content)

        execute(make_args(tmpdir, dry_run=False))

        assert rst_file.read_text() == original_content
        assert "No intersphinx_mapping" in capsys.readouterr().out
