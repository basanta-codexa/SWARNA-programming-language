from __future__ import annotations

from pathlib import Path

from swarna.compiler.diagnostics import SourceSpan, SwarnaRuntimeError
from swarna.compiler.values import format_literal


def _raise_write_error(
    action: str,
    path: str,
    span: SourceSpan | None,
    error: OSError,
) -> None:
    if isinstance(error, PermissionError):
        detail = "permission denied"
        hint = "Check that the file is writable."
    elif isinstance(error, FileNotFoundError):
        detail = "the parent directory does not exist"
        hint = "Create the directory first, or use an existing path."
    elif isinstance(error, IsADirectoryError):
        detail = "it is a directory"
        hint = "Pass the path of a file, not a directory."
    else:
        detail = error.strerror or str(error)
        hint = "Check the path and that the file is writable."
    raise SwarnaRuntimeError(
        f"Could not {action} file {format_literal(path)}: {detail}",
        span,
        hint=hint,
    ) from None


def write_text_file(path: str, text: str, span: SourceSpan | None) -> None:
    """Write UTF-8 text, replacing any existing file."""

    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as error:
        _raise_write_error("write", path, span, error)


def append_text_file(path: str, text: str, span: SourceSpan | None) -> None:
    """Append UTF-8 text, creating the file when it does not exist."""

    try:
        with Path(path).open("a", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as error:
        _raise_write_error("write", path, span, error)


def path_exists(path: str) -> bool:
    """Return whether a file or directory exists at the given path."""

    return Path(path).exists()



def read_text_file(path: str, span: SourceSpan | None) -> str:
    """Read a UTF-8 text file, converting host errors into SWARNA diagnostics.

    ``utf-8-sig`` drops a leading BOM when present and still reads plain UTF-8.
    """

    file_path = Path(path)
    if file_path.is_dir():
        raise SwarnaRuntimeError(
            f"Could not read file {format_literal(path)}: it is a directory",
            span,
            hint="Pass the path of a text file, not a directory.",
        )
    try:
        return file_path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise SwarnaRuntimeError(
            f"Could not read file {format_literal(path)}: file not found",
            span,
            hint="Check the path, or create the file before running the program.",
        ) from None
    except PermissionError:
        raise SwarnaRuntimeError(
            f"Could not read file {format_literal(path)}: permission denied",
            span,
            hint="Check that the file is readable.",
        ) from None
    except UnicodeDecodeError:
        raise SwarnaRuntimeError(
            f"Could not read file {format_literal(path)}: it is not valid UTF-8 text",
            span,
            hint="Save the file as UTF-8 and try again.",
        ) from None
    except OSError as error:
        raise SwarnaRuntimeError(
            f"Could not read file {format_literal(path)}: {error.strerror or error}",
            span,
            hint="Check the path and that the file is readable.",
        ) from None
