"""Bounded mock plan and local capabilities. No database or approval access."""
import ctypes
import errno
import sys
import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Protocol, Tuple

ROOT = ".agent-core"
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class Unsafe(ValueError):
    pass


def identifier(name):
    if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,39}", name):
        raise Unsafe("invalid identifier")
    return name


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Action:
    tool: str
    path: str
    text: str

    def validate(self):
        if self.tool not in ("write", "inspect"):
            raise Unsafe("unsupported tool or unknown external outcome")
        if not isinstance(self.path, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,49}\.txt", self.path):
            raise Unsafe("expected a single lowercase .txt filename")
        if not isinstance(self.text, str) or not 1 <= len(self.text.encode()) <= 4096:
            raise Unsafe("expected 1..4096 UTF-8 bytes")

    def key(self, project, goal):
        self.validate()
        scope = [identifier(project), identifier(goal), asdict(self)]
        return digest(json.dumps(scope, sort_keys=True).encode())


class Provider(Protocol):
    def plan(self, path: str, text: str) -> Tuple[Action, Action]: ...


class MockProvider:
    def plan(self, path, text):
        write = Action("write", path, text)
        write.validate()
        return write, Action("inspect", path, text)


def identity(fd):
    info = os.fstat(fd)
    return f"{info.st_dev}:{info.st_ino}"


@contextmanager
def sandbox(root, project, expected=None):
    name = "p-" + identifier(project)
    if expected is None:
        try:
            os.mkdir(name, 0o700, dir_fd=root)
        except FileExistsError:
            pass
    fd = os.open(name, DIR, dir_fd=root)
    try:
        if expected is not None and identity(fd) != expected:
            raise Unsafe("project directory changed")
        yield fd
    finally:
        os.close(fd)


def regular(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Unsafe("expected an unlinked-to regular file")


def read_file(fd, action):
    action.validate()
    regular(os.stat(action.path, dir_fd=fd, follow_symlinks=False))
    src = os.open(action.path, READ, dir_fd=fd)
    with os.fdopen(src, "rb") as stream:
        regular(os.fstat(src))
        data = stream.read(4097)
        regular(os.fstat(src))
        if identity(src) != file_identity(fd, action.path):
            raise Unsafe("artifact replaced")
        return data


def file_identity(fd, path):
    info = os.stat(path, dir_fd=fd, follow_symlinks=False)
    regular(info)
    return f"{info.st_dev}:{info.st_ino}"


class Executor(Protocol):
    def execute(self, fd: int, action: Action, resume: bool) -> str: ...


def rename_exclusive(fd, stage, final):
    """macOS renameatx_np(RENAME_EXCL): SDK sys/stdio.h defines 0x00000004.
    Unsupported platforms or volumes fail closed; no replacement/non-atomic fallback."""
    if sys.platform != "darwin":
        raise Unsafe("exclusive atomic rename unsupported on platform")
    try:
        call = ctypes.CDLL(None, use_errno=True).renameatx_np
    except AttributeError:
        raise Unsafe("exclusive atomic rename unavailable") from None
    call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    call.restype = ctypes.c_int
    if call(fd, os.fsencode(stage), fd, os.fsencode(final), 0x00000004):
        err = ctypes.get_errno()
        if err == errno.EEXIST:
            raise Unsafe("destination already exists")
        if err in (errno.ENOTSUP, errno.EINVAL, errno.ENOSYS):
            raise Unsafe("exclusive atomic rename unsupported on volume")
        raise OSError(err, "exclusive atomic rename failed")


def stage_info(fd, stage, known):
    info = os.stat(stage, dir_fd=fd, follow_symlinks=False)
    regular(info)
    if (not known or f"{info.st_dev}:{info.st_ino}" != known
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
        raise Unsafe("unknown staging identity")
    return info


def exists(fd, name):
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


class LocalExecutor:
    def configure_stage(self, stage, previous, remember):
        if not re.fullmatch(r"\.agent-stage-[0-9a-f]{48}", stage):
            raise Unsafe("invalid staging reservation")
        self.stage, self.previous, self.remember = stage, previous, remember

    def execute(self, fd, action, resume):
        action.validate()
        if action.tool == "inspect":
            read_file(fd, action)
            return "inspected"
        if not hasattr(self, "stage"):
            raise Unsafe("staging reservation required")
        stage, known = self.stage, self.previous
        expected = action.text.encode()
        if exists(fd, action.path):
            if not resume or not known or exists(fd, stage):
                raise Unsafe("unknown existing destination")
            if file_identity(fd, action.path) != known:
                raise Unsafe("destination identity changed")
            if read_file(fd, action) != expected:
                raise ValueError("artifact content mismatch")
            os.fsync(fd)
            return "found_on_restart"
        if exists(fd, stage):
            if not resume:
                raise Unsafe("staging already exists")
            # Never remove an unrecorded or replaced stage. Known partial bytes may be discarded,
            # but only under this request's reserved name and durable recorded inode.
            stage_info(fd, stage, known)
            os.unlink(stage, dir_fd=fd)
            os.fsync(fd)
        elif known:
            raise Unsafe("recorded staging and destination missing")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        dst = os.open(stage, flags, 0o600, dir_fd=fd)
        created = identity(dst)
        try:
            self.remember(created)
        except BaseException:
            os.close(dst)
            raise
        try:
            with os.fdopen(dst, "wb") as stream:
                if stream.write(expected) != len(expected):
                    raise OSError("short staging write")
                stream.flush()
                os.fsync(dst)
            stage_info(fd, stage, created)
            src = os.open(stage, READ, dir_fd=fd)
            with os.fdopen(src, "rb") as stream:
                regular(os.fstat(src))
                if identity(src) != created or stream.read(4097) != expected:
                    raise ValueError("staging content mismatch")
            stage_info(fd, stage, created)
            rename_exclusive(fd, stage, action.path)
            if file_identity(fd, action.path) != created:
                raise Unsafe("published identity changed")
            os.fsync(fd)
        except (ValueError, OSError):
            # Cleanup only the exact inode created by this execution; leave unknown names intact.
            if exists(fd, stage):
                stage_info(fd, stage, created)
                os.unlink(stage, dir_fd=fd)
                os.fsync(fd)
            raise
        return "written"


def verify(root, project, directory, action):
    """Reopen independently of the executor. Never consume its claimed output."""
    with sandbox(root, project, directory) as fd:
        actual = read_file(fd, action)
    expected = action.text.encode()
    if actual != expected or digest(actual) != digest(expected):
        raise ValueError("artifact content mismatch")
    return dict(path=action.path, sha256=digest(actual), bytes=len(actual))
