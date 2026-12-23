"""Regression tests for platform-specific repository locking and import safety."""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

import rua_awesome.atomic as atomic
from rua_awesome.cli import main

try:
    import fcntl as _platform_fcntl
except ImportError:
    _platform_fcntl = None

try:
    import msvcrt as _platform_msvcrt
except ImportError:
    _platform_msvcrt = None

REPO_ROOT = Path(__file__).resolve().parents[1]

_PROCESS_LOCK_SCRIPT = r"""
import sys
import time
from pathlib import Path

from rua_awesome.atomic import repository_lock

root, events, worker_id, go = sys.argv[1:5]
while not Path(go).exists():
    time.sleep(0.005)
with repository_lock(root):
    with open(events, "a", encoding="utf-8") as handle:
        handle.write(f"enter {worker_id}\n")
    time.sleep(0.3)
    with open(events, "a", encoding="utf-8") as handle:
        handle.write(f"exit {worker_id}\n")
"""

_MISSING_FCNTL_CLI_SCRIPT = r"""
import sys

sys.modules["fcntl"] = None

import rua_awesome.atomic as atomic
from rua_awesome.cli import main

assert atomic._fcntl is None

try:
    main(["--help"])
except SystemExit as exc:
    assert exc.code == 0
else:
    raise AssertionError("--help did not exit")

root = sys.argv[1]
assert main(["--root", root, "validate"]) == 0
assert main(["--root", root, "query", "--json"]) == 0

if atomic._msvcrt is None:
    try:
        with atomic.repository_lock(root):
            pass
    except RuntimeError as exc:
        assert "fcntl" in str(exc)
        assert "msvcrt" in str(exc)
    else:
        raise AssertionError("repository_lock succeeded without a lock backend")
else:
    with atomic.repository_lock(root):
        pass
"""

_SIMULATED_WINDOWS_CLI_SCRIPT = r"""
import errno
import subprocess  # stdlib subprocess detects Windows by importing msvcrt
import sys
import types

try:
    import fcntl as real_fcntl
except ImportError:
    real_fcntl = None

sys.modules["fcntl"] = None


if real_fcntl is None:
    import msvcrt as fake_msvcrt
else:
    def _locking(fd, mode, nbytes):
        if mode == 2:
            try:
                real_fcntl.flock(fd, real_fcntl.LOCK_EX | real_fcntl.LOCK_NB)
            except BlockingIOError:
                raise OSError(errno.EACCES, "simulated Windows lock contention") from None
        elif mode == 0:
            real_fcntl.flock(fd, real_fcntl.LOCK_UN)
        else:
            raise AssertionError(f"unexpected locking mode: {mode}")


    fake_msvcrt = types.ModuleType("msvcrt")
    fake_msvcrt.LK_NBLCK = 2
    fake_msvcrt.LK_UNLCK = 0
    fake_msvcrt.locking = _locking
    sys.modules["msvcrt"] = fake_msvcrt

import rua_awesome.atomic as atomic
from rua_awesome.cli import main

assert atomic._fcntl is None
assert atomic._msvcrt is fake_msvcrt

try:
    main(["--help"])
except SystemExit as exc:
    assert exc.code == 0
else:
    raise AssertionError("--help did not exit")

root = sys.argv[1]
assert main(["--root", root, "build"]) == 0
assert main(["--root", root, "validate"]) == 0
assert main(["--root", root, "query", "--json"]) == 0
"""


def _python_env() -> dict[str, str]:
    """Return a subprocess environment that can import the source package.

    Returns:
        dict[str, str]: Copy of the current environment with ``src`` prepended to
            ``PYTHONPATH``.

    Examples:
        ```python
        env = _python_env()
        ```
    """
    env = os.environ.copy()
    paths = [str(REPO_ROOT / "src")]
    existing = env.get("PYTHONPATH")
    if existing:
        paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def _run_script(script: str, root: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run an inline Python script in a fresh interpreter.

    Args:
        script: Python source passed through ``-c``.
        root: Repository root passed as the first script argument.
        cwd: Working directory for the child process.

    Returns:
        subprocess.CompletedProcess[str]: Completed process with captured text output.

    Examples:
        ```python
        _run_script("print('ok')", Path("/tmp/repo"), cwd=Path("/tmp"))
        ```
    """
    return subprocess.run(
        [sys.executable, "-c", script, str(root)],
        cwd=cwd,
        env=_python_env(),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _write_missing_fcntl_shim(tmp_path: Path) -> Path:
    """Create a ``sitecustomize`` directory that hides ``fcntl`` in child processes.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Directory to prepend to ``PYTHONPATH``.

    Examples:
        ```python
        shim = _write_missing_fcntl_shim(Path("/tmp/example"))
        ```
    """
    shim = tmp_path / "missing-fcntl-shim"
    shim.mkdir(parents=True, exist_ok=True)
    (shim / "sitecustomize.py").write_text(
        'import sys\n\nsys.modules["fcntl"] = None\n', encoding="utf-8"
    )
    return shim


def _make_repo(tmp_path: Path) -> Path:
    """Create a minimal one-entry repository for lock and CLI tests.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        root = _make_repo(Path("/tmp/example"))
        ```
    """
    root = tmp_path / "repo"
    taxonomy = (REPO_ROOT / "data" / "taxonomy.yml").read_text(encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "taxonomy.yml").write_text(taxonomy, encoding="utf-8")
    entry = {
        "id": "sample",
        "source_type": "journal",
        "kind": "paper",
        "title": "Sample Atomic Lock Paper",
        "authors": ["Example Author"],
        "date": "2026-12-10",
        "venue": "arXiv",
        "venue_type": "preprint",
        "url": "https://arxiv.org/abs/2612.00002",
        "tldr": "Describes a sample robot-use agent that plans actions and checks feedback.",
        "tags": ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"],
        "language": "en",
    }
    entry_path = root / "data" / "entries" / "journal" / "sample.yml"
    entry_path.parent.mkdir(parents=True, exist_ok=True)
    entry_path.write_text(
        yaml.safe_dump(entry, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return root


class _FlockMsvcrt:
    """Simulate ``msvcrt.locking`` with ``fcntl.flock`` on Unix test hosts."""

    LK_NBLCK = 2
    LK_UNLCK = 0

    def __init__(self) -> None:
        """Initialize call recording.

        Returns:
            None: Creates an empty call list.

        Examples:
            ```python
            fake = _FlockMsvcrt()
            ```
        """
        self.calls: list[tuple[int, int, int]] = []

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        """Apply one simulated Windows byte-range lock operation.

        Args:
            fd: Open file descriptor for the lock file.
            mode: Simulated ``LK_NBLCK`` or ``LK_UNLCK`` mode.
            nbytes: Number of locked bytes.

        Returns:
            None: Updates the lock state on ``fd``.

        Raises:
            OSError: With ``EACCES`` when an exclusive lock is already held.

        Examples:
            ```python
            fake.locking(handle.fileno(), fake.LK_NBLCK, 1)
            ```
        """
        offset = os.lseek(fd, 0, os.SEEK_CUR)
        self.calls.append((offset, mode, nbytes))
        if _platform_fcntl is None:
            if _platform_msvcrt is None:
                raise RuntimeError("no platform lock primitive available")
            _platform_msvcrt.locking(fd, mode, nbytes)
            return
        if mode == self.LK_NBLCK:
            try:
                _platform_fcntl.flock(fd, _platform_fcntl.LOCK_EX | _platform_fcntl.LOCK_NB)
            except BlockingIOError:
                raise OSError(errno.EACCES, "simulated Windows lock contention") from None
        elif mode == self.LK_UNLCK:
            _platform_fcntl.flock(fd, _platform_fcntl.LOCK_UN)
        else:
            raise AssertionError(f"unexpected locking mode: {mode}")


def test_repository_lock_without_backend_fails_safely(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Repository builds are refused explicitly when no lock backend exists.

    Args:
        monkeypatch: Pytest attribute monkeypatching helper.
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts entering the lock raises an informative ``RuntimeError``.

    Examples:
        ```python
        test_repository_lock_without_backend_fails_safely(monkeypatch, tmp_path)
        ```
    """
    monkeypatch.setattr(atomic, "_fcntl", None)
    monkeypatch.setattr(atomic, "_msvcrt", None)
    with pytest.raises(RuntimeError, match="fcntl.*msvcrt"):
        with atomic.repository_lock(tmp_path / "repo"):
            pass


def test_windows_lock_backend_serializes_threads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The ``msvcrt`` backend serializes concurrent builds in one process.

    Args:
        monkeypatch: Pytest attribute monkeypatching helper.
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts lock sections never overlap and byte-range calls use offset zero.

    Examples:
        ```python
        test_windows_lock_backend_serializes_threads(monkeypatch, tmp_path)
        ```
    """
    fake = _FlockMsvcrt()
    monkeypatch.setattr(atomic, "_fcntl", None)
    monkeypatch.setattr(atomic, "_msvcrt", fake)
    root = tmp_path / "repo"
    root.mkdir()
    active = 0
    overlap = False
    state_lock = threading.Lock()
    barrier = threading.Barrier(2)
    failures: list[BaseException] = []

    def worker() -> None:
        """Acquire the repository lock repeatedly and record overlap.

        Returns:
            None: Runs the worker loop.

        Examples:
            ```python
            worker()
            ```
        """
        nonlocal active, overlap
        try:
            barrier.wait()
            for _ in range(3):
                with atomic.repository_lock(root):
                    with state_lock:
                        active += 1
                        overlap = overlap or active > 1
                    time.sleep(0.02)
                    with state_lock:
                        active -= 1
        except BaseException as exc:  # pragma: no cover - reported through assertion
            failures.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not failures
    assert not overlap
    assert not any(thread.is_alive() for thread in threads)
    modes = [mode for _, mode, _ in fake.calls]
    assert modes.count(fake.LK_NBLCK) == 6
    assert modes.count(fake.LK_UNLCK) == 6
    assert all(offset == 0 and nbytes == 1 for offset, _, nbytes in fake.calls)


def test_windows_lock_backend_retries_contention(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The ``msvcrt`` backend retries contention instead of failing immediately.

    Args:
        monkeypatch: Pytest attribute monkeypatching helper.
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts transient ``EACCES`` errors are retried and the lock is released.

    Examples:
        ```python
        test_windows_lock_backend_retries_contention(monkeypatch, tmp_path)
        ```
    """

    class FlakyMsvcrt:
        """Reject the first two lock attempts with contention errors."""

        LK_NBLCK = 2
        LK_UNLCK = 0

        def __init__(self) -> None:
            """Initialize attempt counters.

            Returns:
                None: Sets attempt counters to zero.

            Examples:
                ```python
                fake = FlakyMsvcrt()
                ```
            """
            self.attempts = 0
            self.unlocks = 0

        def locking(self, fd: int, mode: int, nbytes: int) -> None:
            """Raise contention twice, then accept lock and unlock calls.

            Args:
                fd: Open file descriptor for the lock file.
                mode: Simulated ``LK_NBLCK`` or ``LK_UNLCK`` mode.
                nbytes: Number of locked bytes.

            Returns:
                None: Records a successful lock or unlock.

            Raises:
                OSError: With ``EACCES`` on the first two lock attempts.

            Examples:
                ```python
                fake.locking(handle.fileno(), fake.LK_NBLCK, 1)
                ```
            """
            assert os.lseek(fd, 0, os.SEEK_CUR) == 0
            assert nbytes == 1
            if mode == self.LK_NBLCK:
                self.attempts += 1
                if self.attempts < 3:
                    raise OSError(errno.EACCES, "busy")
            elif mode == self.LK_UNLCK:
                self.unlocks += 1
            else:
                raise AssertionError(f"unexpected locking mode: {mode}")

    fake = FlakyMsvcrt()
    monkeypatch.setattr(atomic, "_fcntl", None)
    monkeypatch.setattr(atomic, "_msvcrt", fake)
    monkeypatch.setattr(atomic, "_WINDOWS_LOCK_RETRY_SECONDS", 0.001)

    with atomic.repository_lock(tmp_path / "repo"):
        pass

    assert fake.attempts == 3
    assert fake.unlocks == 1


def test_windows_lock_backend_propagates_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Unexpected ``msvcrt`` errors propagate instead of spinning forever.

    Args:
        monkeypatch: Pytest attribute monkeypatching helper.
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts a non-contention error is raised to the caller.

    Examples:
        ```python
        test_windows_lock_backend_propagates_unexpected_errors(monkeypatch, tmp_path)
        ```
    """

    class BrokenMsvcrt:
        """Raise a non-contention error for every lock attempt."""

        LK_NBLCK = 2
        LK_UNLCK = 0

        def locking(self, fd: int, mode: int, nbytes: int) -> None:
            """Raise ``EBADF`` to simulate an unrecoverable backend failure.

            Args:
                fd: Open file descriptor for the lock file.
                mode: Simulated locking mode.
                nbytes: Number of locked bytes.

            Returns:
                None: Never returns.

            Raises:
                OSError: Always raised with ``EBADF``.

            Examples:
                ```python
                fake.locking(handle.fileno(), fake.LK_NBLCK, 1)
                ```
            """
            raise OSError(errno.EBADF, "bad lock file descriptor")

    monkeypatch.setattr(atomic, "_fcntl", None)
    monkeypatch.setattr(atomic, "_msvcrt", BrokenMsvcrt())

    with pytest.raises(OSError, match="bad lock file descriptor"):
        with atomic.repository_lock(tmp_path / "repo"):
            pass


def test_repository_lock_serializes_processes(tmp_path: Path) -> None:
    """Separate processes cannot hold the same repository lock concurrently.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts lock-enter and lock-exit events do not interleave.

    Examples:
        ```python
        test_repository_lock_serializes_processes(tmp_path)
        ```
    """
    root = tmp_path / "repo"
    root.mkdir()
    events = tmp_path / "events.txt"
    go = tmp_path / "go"
    processes = [
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                _PROCESS_LOCK_SCRIPT,
                str(root),
                str(events),
                worker_id,
                str(go),
            ],
            cwd=tmp_path,
            env=_python_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for worker_id in ("a", "b")
    ]
    go.write_text("go", encoding="utf-8")
    outputs = [process.communicate(timeout=30) for process in processes]
    for process, (_, stderr) in zip(processes, outputs, strict=True):
        assert process.returncode == 0, stderr

    lines = events.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("enter ")
    assert lines[1] == lines[0].replace("enter ", "exit ", 1)
    assert lines[2].startswith("enter ")
    assert lines[3] == lines[2].replace("enter ", "exit ", 1)


def test_missing_fcntl_keeps_import_and_non_lock_commands_working(tmp_path: Path) -> None:
    """A missing ``fcntl`` still allows import, help, validate, and query.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts CLI dispatch succeeds and locking fails explicitly without a backend.

    Examples:
        ```python
        test_missing_fcntl_keeps_import_and_non_lock_commands_working(tmp_path)
        ```
    """
    root = _make_repo(tmp_path)
    assert main(["--root", str(root), "build"]) == 0

    result = _run_script(_MISSING_FCNTL_CLI_SCRIPT, root, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "usage: rua-awesome" in result.stdout
    assert '"id": "sample"' in result.stdout

    shim = _write_missing_fcntl_shim(tmp_path)
    env = _python_env()
    env["PYTHONPATH"] = os.pathsep.join([str(shim), env["PYTHONPATH"]])
    module_result = subprocess.run(
        [sys.executable, "-m", "rua_awesome", "--help"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert module_result.returncode == 0, module_result.stderr
    assert "usage: rua-awesome" in module_result.stdout


def test_simulated_windows_cli_build_validate_and_query(tmp_path: Path) -> None:
    """A simulated Windows host without ``fcntl`` runs all core CLI commands.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts build artifacts and queryable data match legal input data.

    Examples:
        ```python
        test_simulated_windows_cli_build_validate_and_query(tmp_path)
        ```
    """
    root = _make_repo(tmp_path)

    result = _run_script(_SIMULATED_WINDOWS_CLI_SCRIPT, root, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "usage: rua-awesome" in result.stdout
    assert "Built 1 entries" in result.stdout
    assert "passed" in result.stdout
    assert '"id": "sample"' in result.stdout
    assert (root / "README.md").exists()
    assert (root / "docs" / "TAGS.md").exists()
    assert (root / "docs" / "data.md").exists()
    assert (root / "data" / "rua.sqlite").exists()
    stats = json.loads((root / "data" / "exports" / "stats.json").read_text(encoding="utf-8"))
    entries = json.loads((root / "data" / "exports" / "entries.json").read_text(encoding="utf-8"))
    assert stats["total_entries"] == 1
    assert [entry["id"] for entry in entries] == ["sample"]
    assert list(root.rglob("*.tmp")) == []
