#!/usr/bin/env python3
"""
Command to move/rename .rst files and update all references.
"""

import os
import re
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from sphinx_cmd.config import find_sphinx_conf

# Keep the offsets of the targets so edits leave titles and spacing intact.
DIRECTIVE = re.compile(r"^\.\.\s+([\w:-]+)::(?:\s+(.+))?$")
# After checking directives, exclude footnotes, targets and substitutions.
COMMENT = re.compile(r"^\.\.(?:\s+[^\s\[|_].*)?$")
INLINE_REFERENCE = re.compile(
    r"(?P<literal>``.*?``(?!`))"
    r"|(?<![\w:+`\\-]):(?:std:)?doc:`(?P<reference>[^`]+)`"
    r"|`[^<>`]+\s+<(?P<internal_link>[^<>`#]+)(?:#[^<>`]*)?>`__?"
)


def _doc_target(text: str) -> str:
    """Accept both a bare docname and an explicit title <docname>."""
    text = text.strip()
    if text.endswith(">") and "<" in text:
        return text.rsplit("<", 1)[1][:-1].strip()
    return text


def _references(content: str) -> Iterator[Tuple[str, str, int]]:
    """Yield reference types, targets and offsets in source order."""
    block = None
    block_indent = 0
    offset = 0
    for line in content.splitlines(keepends=True):
        start = offset
        offset += len(line)
        text = line.strip()
        if not text:
            continue

        indent = len(line) - len(line.lstrip())
        if indent <= block_indent:
            block = None

        if block == "toctree":
            if not text.startswith(":"):
                target = _doc_target(text)
                if target != "self":
                    yield "toctree", target, start + line.rindex(target)
            continue

        if block:
            if block == "code-block" and text.startswith(":name:"):
                name = text.removeprefix(":name:").strip()
                yield "code-block", name, start + line.rindex(name)
            continue

        if text.startswith(".."):
            if directive := DIRECTIVE.match(text):
                kind, argument = directive.groups()
                if kind in ("toctree", "code-block", "code", "sourcecode"):
                    block, block_indent = kind, indent
                    continue
                if kind in ("include", "literalinclude") and argument:
                    yield kind, argument, start + indent + directive.start(2)
                    continue
            elif COMMENT.match(text):
                block, block_indent = "comment", indent
                continue
        elif text.endswith("::"):
            # The introducing paragraph can still contain real links.
            block, block_indent = "literal", indent

        if "`" not in text:
            continue

        for match in INLINE_REFERENCE.finditer(text):
            if match["literal"]:
                continue
            if match["reference"]:
                value = match["reference"]
                target = _doc_target(value)
                pos = match.start("reference") + value.rindex(target)
                yield "reference", target, start + indent + pos
            else:
                pos = match.start("internal_link")
                yield "internal_link", match["internal_link"], start + indent + pos


def _source_root(page: Path, context_path: Optional[str]) -> Path:
    if context_path:
        return Path(os.path.abspath(context_path))
    conf = find_sphinx_conf(page.parent)
    return conf.parent if conf else Path.cwd()


def _resolve_reference(
    kind: str, ref: str, directory: Path, root: Path
) -> Optional[str]:
    """Resolve Sphinx paths even after the file has been moved."""
    if kind == "code-block" or not ref or ref.startswith("//") or ":" in ref:
        return None
    if kind in ("toctree", "reference") and not ref.endswith(".rst"):
        ref += ".rst"
    base = root if ref.startswith("/") else directory
    return os.path.normcase(os.path.normpath(os.path.join(base, ref.lstrip("/"))))


def find_all_rst_files(
    root_path: str, *, skip_nested_projects: bool = False
) -> List[str]:
    """Find .rst files, optionally stopping at other Sphinx source roots."""
    rst_files: List[str] = []
    root = Path(root_path)

    if root.is_file() and root.suffix == ".rst":
        return [str(root)]

    for directory, subdirs, files in os.walk(root):
        if skip_nested_projects and "conf.py" in files and Path(directory) != root:
            subdirs.clear()
            continue
        rst_files.extend(
            os.path.join(directory, name) for name in files if name.endswith(".rst")
        )

    return rst_files


def extract_references(
    file_path: str, context_path: Optional[str] = None, verbose: bool = False
) -> Dict[str, List[str]]:
    """Extract all file references from an .rst file."""
    references = defaultdict(list)

    if verbose:
        print(f"Extracting references from: {file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    for ref_type, ref_path, _ in _references(content):
        references[ref_type].append(ref_path)
        if verbose:
            print(f"Found {ref_type} reference: {ref_path}")
            if ref_type in ("include", "literalinclude"):
                page = Path(file_path).absolute()
                path = _resolve_reference(
                    ref_type, ref_path, page.parent, _source_root(page, context_path)
                )
                if path is not None:
                    print(f"  Absolute path: {path}")

    if verbose and not references:
        print(f"No references found in {file_path}")

    return dict(references)


def find_files_referencing(
    target_file: str,
    all_files: List[str],
    context_path: Optional[str] = None,
    verbose: bool = False,
) -> List[Tuple[str, str]]:
    """Find all files that reference the target file."""
    referencing_files = []
    target_path = Path(target_file).resolve()
    root = _source_root(target_path, context_path)
    target = os.path.normcase(target_path)

    if verbose:
        print(f"Searching for references to {target_file}")
        print(f"Checking {len(all_files)} files for references...")

    for file_path in all_files:
        page = Path(file_path).absolute()
        if page == target_path:
            if verbose:
                print(f"Skipping the target file itself: {file_path}")
            continue

        try:
            references = extract_references(
                file_path, context_path=context_path, verbose=verbose
            )
            for ref_type, ref_list in references.items():
                for ref in ref_list:
                    path = _resolve_reference(ref_type, ref, page.parent, root)
                    if path == target:
                        referencing_files.append((file_path, ref_type))
                        if verbose:
                            print(f"Found reference in {file_path} ({ref_type}): {ref}")
                        break
        except Exception as e:
            print(f"Warning: Could not analyze {file_path}: {e}")

    if verbose:
        print(f"Found {len(referencing_files)} references to {target_file}")

    return referencing_files


def update_references_in_file(
    file_path: str,
    old_ref: str,
    new_ref: str,
    verbose: bool = False,
    context_path: Optional[str] = None,
) -> bool:
    """Update references to the moved file in a single file."""
    page = Path(file_path).absolute()
    root = _source_root(page, context_path)
    # Direct callers may also pass bare document names relative to this page.
    old_path = Path(os.path.abspath(page.parent / old_ref))
    new_path = Path(os.path.abspath(page.parent / new_ref))
    if not old_path.suffix:
        old_path = old_path.with_suffix(".rst")
    if not new_path.suffix:
        new_path = new_path.with_suffix(".rst")

    if verbose:
        print(f"Updating references in {file_path}")
        print(f"  Replacing references from '{old_path}' to '{new_path}'")

    try:
        with open(file_path, "r", encoding="utf-8", newline="") as f:
            content = f.read()

        # Only splice the target spans, preserving the rest of the file verbatim.
        pieces: List[str] = []
        last = 0
        directory = page.parent
        target = os.path.normcase(old_path)
        relative = Path(os.path.relpath(new_path, directory)).as_posix()
        for kind, ref, start in _references(content):
            if _resolve_reference(kind, ref, directory, root) != target:
                continue

            if ref.startswith("/"):
                if not new_path.is_relative_to(root):
                    print(f"Warning: Cannot reference {new_path} from root {root}")
                    continue
                replacement = "/" + new_path.relative_to(root).as_posix()
            else:
                replacement = "./" + relative if ref.startswith("./") else relative
            if not ref.endswith(".rst"):
                replacement = replacement.removesuffix(".rst")
            pieces.extend((content[last:start], replacement))
            last = start + len(ref)
            if verbose:
                print(f"  Updated {kind}: {ref} -> {replacement}")

        pieces.append(content[last:])
        updated = "".join(pieces)
        if updated == content:
            if verbose:
                print(f"  No changes needed in {file_path}")
            return False

        with open(file_path, "w", encoding="utf-8", newline="") as f:
            f.write(updated)
        if verbose:
            print(f"  Successfully updated references in {file_path}")
        return True

    except Exception as e:
        print(f"Error updating references in {file_path}: {e}")
        return False


def move_rst_file(
    source: str,
    destination: str,
    update_references: bool = True,
    dry_run: bool = False,
    context_path: Optional[str] = None,
    verbose: bool = False,
) -> None:
    """Move an RST file and optionally update all references to it."""
    source_path = Path(source).resolve()
    dest_path = Path(destination).resolve()

    if verbose:
        print(f"Preparing to move file from {source} to {destination}")
        print(f"Source full path: {source_path}")
        print(f"Destination full path: {dest_path}")

    if not source_path.exists():
        raise FileNotFoundError(f"Source file not found: {source}")

    if not source_path.suffix == ".rst":
        raise ValueError(f"Source must be an .rst file: {source}")

    # If destination is a directory, use the same filename
    if dest_path.is_dir():
        if verbose:
            print(
                f"Destination is a directory, using original filename:"
                f" {source_path.name}"
            )
        dest_path = dest_path / source_path.name
    elif not dest_path.suffix:
        if verbose:
            print(f"Adding .rst extension to destination: {dest_path}")
        dest_path = dest_path.with_suffix(".rst")

    # Display paths relative to the working directory when possible.
    try:
        source_rel = source_path.relative_to(Path.cwd())
        dest_rel = dest_path.relative_to(Path.cwd())
        if verbose:
            print(f"Using relative paths from current directory: {Path.cwd()}")
    except ValueError:
        # Fall back to absolute paths if no common root
        source_rel = source_path
        dest_rel = dest_path
        if verbose:
            print("No common root found, using absolute paths")

    print(f"Moving: {source_rel} -> {dest_rel}")

    if not dry_run:
        # Create destination directory if it doesn't exist
        if not dest_path.parent.exists():
            if verbose:
                print(f"Creating parent directory: {dest_path.parent}")
            dest_path.parent.mkdir(parents=True, exist_ok=True)

        # Move the file
        if verbose:
            print("Executing file move operation")
        shutil.move(str(source_path), str(dest_path))
        if verbose:
            print("File moved successfully")

    if update_references:
        if verbose:
            print("Updating references to the moved file")

        # Use the same physical path as the source and destination for symlinks.
        root_dir = _source_root(source_path, context_path).resolve()
        if verbose:
            print(f"Searching for all RST files from root directory: {root_dir}")
        all_files = find_all_rst_files(
            str(root_dir), skip_nested_projects=context_path is None
        )
        # Leave the moved page's own outgoing references alone.
        all_files = [path for path in all_files if path != str(dest_path)]
        if verbose:
            print(f"Found {len(all_files)} RST files to check")

        referencing_files = find_files_referencing(
            str(source_path), all_files, context_path=str(root_dir), verbose=verbose
        )
        if referencing_files:
            by_file = defaultdict(list)
            for ref_file, ref_type in referencing_files:
                by_file[ref_file].append(ref_type)

            print(f"\nUpdating references in {len(by_file)} file(s):")
            for ref_file, ref_types in by_file.items():
                print(f"  - {ref_file} ({', '.join(ref_types)})")

                if not dry_run:
                    updated = update_references_in_file(
                        ref_file,
                        str(source_path),
                        str(dest_path),
                        verbose=verbose,
                        context_path=str(root_dir),
                    )

                    if updated:
                        print(f"    ✓ Updated references in {ref_file}")
                    else:
                        print(f"    - No changes needed in {ref_file}")
        else:
            print("\nNo references to update.")


def execute(args):
    """Execute the mv command."""
    try:
        # Determine if we should update references (default: yes)
        update_refs = getattr(args, "no_update_refs", False)
        update_references = not update_refs

        # Get global options
        context_path = getattr(args, "context", None)
        dry_run = getattr(args, "dry_run", False)
        verbose = getattr(args, "verbose", False)

        if verbose:
            print("Starting sphinx-cmd mv operation")
            print(f"Source: {args.source}")
            print(f"Destination: {args.destination}")
            print(
                f"Options: dry-run={dry_run},"
                f" update-references={update_references},"
                f" context={context_path}"
            )

        # Perform the move
        move_rst_file(
            args.source,
            args.destination,
            update_references=update_references,
            dry_run=dry_run,
            context_path=context_path,
            verbose=verbose,
        )

        if not dry_run:
            print("\n✓ Move completed successfully!")
        else:
            print("\n[Dry run complete - no files were actually moved]")

        if verbose:
            print("Operation completed successfully")

    except Exception as e:
        print(f"Error: {e}")
        raise
