"""Atomic file replacement and repository-level build locking helpers."""

from __future__ import annotations

import errno
import hashlib
import os
import secrets
import stat
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None

try:
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None

_WINDOWS_LOCK_RETRY_SECONDS = 0.05
_process_locks: dict[str, threading.Lock] = {}
_process_locks_guard = threading.Lock()
_repository_lock_state = threading.local()


def _windows_process_lock(lock_path: Path) -> threading.Lock:
    """Return the in-process mutex for one repository lock file.

    Args:
        lock_path: Lock file path shared by builds of one repository.

    Returns:
        threading.Lock: Process-local mutex used alongside the ``msvcrt`` byte-range
            lock so threads in one process also serialize.

    Examples:
        ```python
        _windows_process_lock(Path("/tmp/example.lock"))
        ```
    """
    key = os.path.normcase(str(lock_path))
    with _process_locks_guard:
        return _process_locks.setdefault(key, threading.Lock())


def _lock_with_msvcrt(descriptor: int) -> None:
    """Acquire a one-byte exclusive lock through ``msvcrt``.

    Args:
        descriptor: Open binary file descriptor that refers to the lock file.

    Returns:
        None: Returns once the first byte is locked.

    Raises:
        OSError: If locking fails for a reason other than contention.
        RuntimeError: If the ``msvcrt`` backend is unavailable.

    Examples:
        ```python
        _lock_with_msvcrt(handle.fileno())
        ```
    """
    if _msvcrt is None:
        raise RuntimeError("msvcrt lock backend is unavailable")
    while True:
        os.lseek(descriptor, 0, os.SEEK_SET)
        try:
            _msvcrt.locking(descriptor, _msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EDEADLK):
                raise
            time.sleep(_WINDOWS_LOCK_RETRY_SECONDS)


def _unlock_with_msvcrt(descriptor: int) -> None:
    """Release the one-byte ``msvcrt`` byte-range lock.

    Args:
        descriptor: Open binary file descriptor that refers to the lock file.

    Returns:
        None: Releases the first byte locked by :func:`_lock_with_msvcrt`.

    Examples:
        ```python
        _unlock_with_msvcrt(handle.fileno())
        ```
    """
    if _msvcrt is None:
        raise RuntimeError("msvcrt lock backend is unavailable")
    os.lseek(descriptor, 0, os.SEEK_SET)
    _msvcrt.locking(descriptor, _msvcrt.LK_UNLCK, 1)


def _open_temporary_sibling(target: Path) -> tuple[int, Path]:
    """Open a unique temporary sibling with umask-derived permissions.

    Args:
        target: Destination file path whose parent and name define the temporary file.

    Returns:
        tuple[int, Path]: Writable file descriptor and temporary file path. The
            exclusive open uses base mode ``0o666``, so the process umask applies.

    Raises:
        OSError: If the parent directory or temporary file cannot be created.

    Examples:
        ```python
        fd, tmp_path = _open_temporary_sibling(Path("README.md"))
        os.close(fd)
        ```
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
    while True:
        tmp_path = target.parent / f".{target.name}.{secrets.token_hex(6)}.tmp"
        try:
            return os.open(tmp_path, flags, 0o666), tmp_path
        except FileExistsError:
            continue


def replace_atomic(source: Path | str, target: Path | str) -> None:
    """Atomically replace a target while preserving existing permission bits.

    Temporary files created by this module use umask-derived permissions, which
    a new target retains. If the target already exists, its current permission
    bits are copied to the source immediately before replacement.

    Args:
        source: Prepared temporary sibling file to move into place.
        target: Destination file path.

    Returns:
        None: Replaces the destination atomically.

    Raises:
        OSError: If permissions cannot be copied or the replacement fails.

    Examples:
        ```python
        replace_atomic(".README.md.abc123.tmp", "README.md")
        ```
    """
    source_path = Path(source)
    target_path = Path(target)
    try:
        mode = stat.S_IMODE(target_path.stat().st_mode)
    except FileNotFoundError:
        pass
    else:
        source_path.chmod(mode)
    source_path.replace(target_path)


def write_text_atomic(
    path: Path | str,
    text: str,
    *,
    encoding: str = "utf-8",
    newline: str | None = "\n",
) -> None:
    r"""Write text to a unique sibling temporary file, then replace the target.

    Args:
        path: Destination file path.
        text: Complete file content.
        encoding: Text encoding for the temporary file. Defaults to ``"utf-8"``.
        newline: Newline translation for the temporary file. Defaults to ``"\\n"``.

    Returns:
        None: Writes the target file in place.

    Examples:
        ```python
        write_text_atomic("README.md", "# Title")
        ```
    """
    target = Path(path)
    fd, tmp_path = _open_temporary_sibling(target)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        replace_atomic(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


@contextmanager
def temporary_sibling(path: Path | str) -> Iterator[Path]:
    """Create a unique temporary sibling path for a non-text artifact builder.

    The caller is responsible for performing an atomic replace of ``path`` with
    :func:`replace_atomic`. The temporary file is removed when the block raises
    before replacement.

    Args:
        path: Destination file path the temporary sibling is created beside.

    Yields:
        Path: Unique, existing temporary file path in the destination directory.

    Examples:
        ```python
        with temporary_sibling("data/rua.sqlite") as tmp_path:
            tmp_path.unlink()
        ```
    """
    target = Path(path)
    fd, tmp_path = _open_temporary_sibling(target)
    os.close(fd)
    try:
        yield tmp_path
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


@contextmanager
def repository_lock(root: Path | str) -> Iterator[None]:
    """Serialize full builds of the same repository root across threads/processes.

    Uses ``fcntl.flock`` on Unix and ``msvcrt.locking`` on Windows. If neither
    backend is available, entering the context raises ``RuntimeError`` instead of
    allowing concurrent builds to write interleaved artifacts. Re-entering the
    same repository lock from the same thread is allowed.

    Args:
        root: Repository root directory being built.

    Yields:
        None: While the exclusive advisory lock is held.

    Raises:
        RuntimeError: If the running platform provides neither lock backend.

    Examples:
        ```python
        with repository_lock("."):
            build_all(".")
        ```
    """
    if _fcntl is None and _msvcrt is None:
        raise RuntimeError(
            "repository_lock requires fcntl (Unix) or msvcrt (Windows) on this platform"
        )
    resolved = os.path.normcase(str(Path(root).resolve()))
    holdings = getattr(_repository_lock_state, "holdings", None)
    if holdings is None:
        holdings = {}
        _repository_lock_state.holdings = holdings
    if holdings.get(resolved, 0):
        holdings[resolved] += 1
        try:
            yield
        finally:
            holdings[resolved] -= 1
        return
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()
    lock_dir = Path(tempfile.gettempdir()) / "rua-awesome-build-locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / f"{digest}.lock"
    if _fcntl is not None:
        with lock_path.open("a+", encoding="utf-8") as handle:
            _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX)
            holdings[resolved] = 1
            try:
                yield
            finally:
                holdings.pop(resolved, None)
                _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
        return
    with _windows_process_lock(lock_path), lock_path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        _lock_with_msvcrt(handle.fileno())
        holdings[resolved] = 1
        try:
            yield
        finally:
            holdings.pop(resolved, None)
            _unlock_with_msvcrt(handle.fileno())
