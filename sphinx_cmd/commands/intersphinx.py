#!/usr/bin/env python3
"""
Command to migrate intersphinx syntax from old format to new external role format.

Old syntax: :ref:`invname:target` or :ref:`Title <invname:target>`
New syntax: :external+invname:ref:`target` or :external+invname:ref:`Title <target>`
"""

import ast
import re
from pathlib import Path
from typing import Iterable, List, Optional, Set, Tuple

from sphinx_cmd.config import get_sphinx_context

# Regex patterns for old intersphinx syntax. The lookbehind ensures only bare
# roles match, not the tail of a domain-qualified role such as :std:ref: or an
# already-migrated :external+inv:ref:.
_ROLE = r"(?<![\w:+-]):(ref|doc|term):"

# Pattern for references without titles: :ref:`invname:target`
PATTERN_NO_TITLE = re.compile(_ROLE + r"`([^<`:]+):([^`:]+)`")

# Pattern for references with titles: :ref:`Title <invname:target>`
PATTERN_WITH_TITLE = re.compile(_ROLE + r"`([^`]+)\s+<([^:`]+):([^>`]+)>`")


def find_rst_files(root_path: str) -> List[str]:
    """Find all .rst files in the given directory tree."""
    rst_files = []
    root = Path(root_path)

    if root.is_file() and root.suffix == ".rst":
        return [str(root)]

    for file_path in root.rglob("*.rst"):
        rst_files.append(str(file_path))

    return rst_files


def get_intersphinx_inventories(conf_path: Path) -> Optional[Set[str]]:
    """
    Statically read the inventory names from ``intersphinx_mapping`` in conf.py.

    conf.py is parsed with ``ast`` rather than executed, so only literal
    definitions are understood::

        intersphinx_mapping = {"python": (...), ...}
        intersphinx_mapping["python"] = (...)
        intersphinx_mapping.update({"python": (...)})

    Returns the set of inventory names, or None if no mapping was found.
    """
    try:
        tree = ast.parse(conf_path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None

    names: Set[str] = set()
    found = False

    def add_dict_keys(node: Optional[ast.AST]) -> None:
        if isinstance(node, ast.Dict):
            for key in node.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    names.add(key.value)

    def is_mapping(node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id == "intersphinx_mapping"

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if is_mapping(target):
                    found = True
                    add_dict_keys(node.value)
                elif isinstance(target, ast.Subscript) and is_mapping(target.value):
                    found = True
                    key = target.slice
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        names.add(key.value)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "update"
            and is_mapping(node.func.value)
        ):
            found = True
            for arg in node.args:
                add_dict_keys(arg)

    return names if found else None


def migrate_content(content: str, inventories: Iterable[str]) -> Tuple[str, int]:
    """
    Migrate intersphinx syntax in content from old to new format.

    Only references whose prefix is a known inventory name are rewritten, so
    local labels that happen to contain a colon are left alone.

    Returns tuple of (new_content, count_of_replacements).
    """
    inventories = set(inventories)
    count = 0

    def replace_with_title(match):
        nonlocal count
        role, title, invname, target = match.groups()
        if invname not in inventories:
            return match.group(0)
        count += 1
        return f":external+{invname}:{role}:`{title.strip()} <{target}>`"

    def replace_no_title(match):
        nonlocal count
        role, invname, target = match.groups()
        if invname not in inventories:
            return match.group(0)
        count += 1
        return f":external+{invname}:{role}:`{target}`"

    # Apply with-title pattern first (more specific)
    new_content = PATTERN_WITH_TITLE.sub(replace_with_title, content)
    # Then apply no-title pattern
    new_content = PATTERN_NO_TITLE.sub(replace_no_title, new_content)

    return new_content, count


def execute(args):
    """Execute the intersphinx migration command."""
    context_path = getattr(args, "context", None)
    dry_run = getattr(args, "dry_run", False)
    verbose = getattr(args, "verbose", False)

    # Get the Sphinx context directory
    context = get_sphinx_context(context_path)
    if not context:
        print("Error: Could not determine Sphinx context. Use --context to specify.")
        return

    if verbose:
        print(f"Sphinx context: {context}")

    inventories = get_intersphinx_inventories(Path(context) / "conf.py")
    if not inventories:
        print(
            "Error: No intersphinx_mapping entries found in conf.py. "
            "Nothing to migrate."
        )
        return

    if verbose:
        print(f"Intersphinx inventories: {', '.join(sorted(inventories))}")

    # Find all RST files
    rst_files = find_rst_files(context)
    if verbose:
        print(f"Found {len(rst_files)} RST files")

    total_replacements = 0
    files_modified = 0

    for file_path in rst_files:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            print(f"Error reading {file_path}: {e}")
            continue

        new_content, count = migrate_content(content, inventories)

        if count > 0:
            files_modified += 1
            total_replacements += count

            if verbose or dry_run:
                print(f"{file_path}: {count} replacement(s)")

            if not dry_run:
                try:
                    with open(file_path, "w", encoding="utf-8") as f:
                        f.write(new_content)
                except Exception as e:
                    print(f"Error writing {file_path}: {e}")
                    continue

    # Summary
    action = "Would migrate" if dry_run else "Migrated"
    print(
        f"{action} {total_replacements} intersphinx reference(s) "
        f"in {files_modified} file(s)"
    )
