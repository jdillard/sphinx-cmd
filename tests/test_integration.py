import os
import subprocess
import tempfile

import pytest


def test_integration_rm_command():
    """Integration test for the rm command through the CLI."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create test files
        rst_content = """
Test Page
=========

.. image:: test.png
"""
        with open(os.path.join(tmpdir, "test.rst"), "w") as f:
            f.write(rst_content)

        with open(os.path.join(tmpdir, "test.png"), "w") as f:
            f.write("fake image")

        # Run the command with dry-run (now using global --dry-run option)
        result = subprocess.run(
            ["sphinx-cmd", "--dry-run", "rm", tmpdir], capture_output=True, text=True
        )

        # Check that it executed successfully
        assert result.returncode == 0
        assert "[dry-run]" in result.stdout

        # Verify files still exist after dry run
        assert os.path.exists(os.path.join(tmpdir, "test.rst"))
        assert os.path.exists(os.path.join(tmpdir, "test.png"))


def test_integration_help_commands():
    """Test that all help commands work."""
    commands = [
        ["sphinx-cmd", "--help"],
        ["sphinx-cmd", "rm", "--help"],
        ["sphinx-cmd", "mv", "--help"],
        ["sphinx-cmd", "--version"],
    ]

    for cmd in commands:
        result = subprocess.run(cmd, capture_output=True, text=True)
        # Help commands should exit with 0 or 1 (argparse help exits with 0)
        assert result.returncode in [0, 1]


def test_mv_to_subdirectory(tmp_path):
    """Moving without renaming still changes the targets in the README example."""
    (tmp_path / "conf.py").touch()
    source = tmp_path / "chapter1.rst"
    chapter = "Chapter one\n===========\n"
    source.write_text(chapter)
    index = tmp_path / "index.rst"
    index.write_bytes(
        b".. toctree::\r\n    :maxdepth: 1\r\n\r\n    chapter1  \r\n\r\n"
        b"See :doc:`chapter1`.\r\n\r\nchapter1\r\n"
    )

    subprocess.run(
        ["sphinx-cmd", "mv", "chapter1.rst", "topics/chapter1.rst"],
        cwd=tmp_path,
        check=True,
    )

    assert not source.exists()
    assert (tmp_path / "topics/chapter1.rst").read_text() == chapter
    assert index.read_bytes() == (
        b".. toctree::\r\n    :maxdepth: 1\r\n\r\n    topics/chapter1  \r\n\r\n"
        b"See :doc:`topics/chapter1`.\r\n\r\nchapter1\r\n"
    )


def test_mv_resolves_targets_from_each_referrer(tmp_path):
    (tmp_path / "conf.py").touch()
    guide = tmp_path / "guide"
    guide.mkdir()
    (guide / "intro.rst").touch()
    other = tmp_path / "other"
    other.mkdir()
    (other / "intro.rst").touch()
    index = other / "index.rst"
    index.write_text(
        ".. toctree::\n   :caption: intro\n\n"
        "   intro\n   First steps <../guide/intro>\n   /guide/intro.rst\n\n"
        "See :doc:`intro`, :doc:`Start </guide/intro>` and :doc:`../guide/intro`."
    )

    subprocess.run(
        ["sphinx-cmd", "mv", "intro.rst", "../topics/begin.rst"], cwd=guide, check=True
    )

    assert index.read_text() == (
        ".. toctree::\n   :caption: intro\n\n"
        "   intro\n   First steps <../topics/begin>\n   /topics/begin.rst\n\n"
        "See :doc:`intro`, :doc:`Start </topics/begin>` and :doc:`../topics/begin`."
    )


def test_mv_preserves_unrelated_names_and_links(tmp_path):
    (tmp_path / "intro.rst").touch()
    other = tmp_path / "other"
    other.mkdir()
    (other / "intro.rst").touch()
    unrelated = other / "index.rst"
    unrelated.write_text("See :doc:`intro`.\n")
    index = tmp_path / "index.rst"
    index.write_text(
        "intro\n=====\n\nSee :doc:`intro` and :external+other:doc:`intro`.\n\n"
        ".. include:: intro.rst.bak\n\n.. code-block:: text\n\n   intro\n"
        "   See :doc:`intro`.\n"
    )

    subprocess.run(["sphinx-cmd", "mv", "intro.rst", "start"], cwd=tmp_path, check=True)

    assert unrelated.read_text() == "See :doc:`intro`.\n"
    assert index.read_text() == (
        "intro\n=====\n\nSee :doc:`start` and :external+other:doc:`intro`.\n\n"
        ".. include:: intro.rst.bak\n\n.. code-block:: text\n\n   intro\n"
        "   See :doc:`intro`.\n"
    )


def test_mv_context_and_file_references(tmp_path):
    docs = tmp_path / "docs"
    guide = docs / "guide"
    guide.mkdir(parents=True)
    (docs / "part.one.rst").touch()
    index = guide / "index.rst"
    index.write_text(
        ".. include:: ../part.one.rst\n\n.. literalinclude:: /part.one.rst\n\n"
        "`Read it <../part.one.rst>`__ and :doc:`../part.one`.\n"
    )
    outside = tmp_path / "outside.rst"
    outside.write_text("See :doc:`docs/part.one`.\n")

    subprocess.run(
        ["sphinx-cmd", "--context", "docs", "mv", "docs/part.one.rst", "docs/guide"],
        cwd=tmp_path,
        check=True,
    )

    assert index.read_text() == (
        ".. include:: part.one.rst\n\n.. literalinclude:: /guide/part.one.rst\n\n"
        "`Read it <part.one.rst>`__ and :doc:`part.one`.\n"
    )
    assert outside.read_text() == "See :doc:`docs/part.one`.\n"


def test_mv_preview_and_no_update_refs(tmp_path):
    source = tmp_path / "chapter.rst"
    source.touch()
    index = tmp_path / "index.rst"
    original = ".. toctree::\n\n   chapter\n\nSee :doc:`chapter`.\n"
    index.write_text(original)
    other = tmp_path / "other"
    other.mkdir()
    (other / "chapter.rst").touch()
    (other / "unrelated.rst").write_text("See :doc:`chapter`.\n")
    args = ["mv", "chapter.rst", "topics/new.rst"]

    result = subprocess.run(
        ["sphinx-cmd", "--dry-run", *args],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert source.exists() and not (tmp_path / "topics").exists()
    assert index.read_text() == original
    assert result.stdout.count("index.rst") == 1
    assert "unrelated.rst" not in result.stdout

    subprocess.run(["sphinx-cmd", *args, "--no-update-refs"], cwd=tmp_path, check=True)
    assert (tmp_path / "topics/new.rst").exists() and not source.exists()
    assert index.read_text() == original


def test_mv_local_doc_roles_and_inline_literals(tmp_path):
    (tmp_path / "intro.rst").touch()
    index = tmp_path / "index.rst"
    examples = (
        "Type ``:doc:`/intro``` or ``See :doc:`/intro`.`` in your file.\n"
        "See :external+pkg:doc:`intro` and :external:std:doc:`intro`.\n"
    )
    index.write_text(
        "See :doc:`intro` and :std:doc:`intro`.\n"
        "See :doc:`/intro`, ``See :doc:`/intro`.`` and :std:doc:`Read </intro>`.\n"
        + examples
    )

    subprocess.run(
        ["sphinx-cmd", "mv", "intro.rst", "start.rst"], cwd=tmp_path, check=True
    )

    assert index.read_text() == (
        "See :doc:`start` and :std:doc:`start`.\n"
        "See :doc:`/start`, ``See :doc:`/intro`.`` and :std:doc:`Read </start>`.\n"
        + examples
    )


def test_mv_skips_examples_and_comments(tmp_path):
    (tmp_path / "intro.rst").touch()
    examples = tmp_path / "examples.rst"
    original = (
        "Example::\n\n   See :doc:`/intro`.\n\n   .. include:: intro.rst\n\n"
        ".. code:: rst\n\n   See :doc:`/intro`.\n\n"
        ".. sourcecode:: rst\n\n   See :doc:`/intro`.\n\n"
        ".. code-block:: rst\n\n   See :doc:`/intro`.\n\n"
        ".. Example :doc:`/intro`.\n\n   See :std:doc:`intro`.\n"
    )
    examples.write_text(original)
    index = tmp_path / "index.rst"
    index.write_text(original + "\n.. note::\n\n   See :doc:`/intro`.\n")
    args = ["mv", "intro.rst", "start.rst"]

    preview = subprocess.run(
        ["sphinx-cmd", "--dry-run", *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "examples.rst" not in preview.stdout
    assert "index.rst" in preview.stdout

    subprocess.run(["sphinx-cmd", *args], cwd=tmp_path, check=True)
    assert examples.read_text() == original
    assert index.read_text() == original + "\n.. note::\n\n   See :doc:`/start`.\n"


def test_mv_does_not_cross_nested_sphinx_roots(tmp_path):
    (tmp_path / "conf.py").touch()
    (tmp_path / "intro.rst").touch()
    index = tmp_path / "guide" / "index.rst"
    index.parent.mkdir()
    index.write_text("See :doc:`/intro`.\n")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "conf.py").touch()
    (nested / "intro.rst").touch()
    other = nested / "index.rst"
    other.write_text("See :doc:`/intro`.\n")

    subprocess.run(
        ["sphinx-cmd", "mv", "intro.rst", "start.rst"], cwd=tmp_path, check=True
    )

    assert index.read_text() == "See :doc:`/start`.\n"
    assert other.read_text() == "See :doc:`/intro`.\n"


def test_mv_symlinked_context(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    try:
        (tmp_path / "tree").symlink_to(docs, target_is_directory=True)
    except PermissionError:
        pytest.skip("Creating directory symlinks requires additional permissions")
    (docs / "intro.rst").touch()
    index = docs / "index.rst"
    index.write_text("See :doc:`intro` and :doc:`/intro`.\n")

    subprocess.run(
        ["sphinx-cmd", "--context", "tree", "mv", "docs/intro.rst", "docs/start.rst"],
        cwd=tmp_path,
        check=True,
    )

    assert index.read_text() == "See :doc:`start` and :doc:`/start`.\n"
