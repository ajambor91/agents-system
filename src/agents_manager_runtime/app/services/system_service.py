
import errno
import os
import stat
import subprocess
import tempfile
from datetime import datetime, timezone
import grp
import pwd

from pathlib import Path
from lib.configuration import Configuration
import logging
LOGGER = logging.getLogger(__name__)
from ..exceptions import CommandExecutionError
class SystemService:
    _configuration: Configuration

    def __init__(self, configuration: Configuration):
        self._configuration = configuration

    def create_agent_user(
        self,
        agent_name: str,
        agent_group: str,
        agent_home: str,
        execution_shell: str
    ):
        try:
            pwd.getpwnam(agent_name)
        except KeyError:
            pass
        else:
            raise FileExistsError(f"User {agent_name!r} already exists")

        try:
            grp.getgrnam(agent_group)
        except KeyError:
            cmd =  ["groupadd", agent_group]
            self._run_command(cmd)

        cmd = [
            "useradd",
            "-m",
            "-d", agent_home,
            "-s", execution_shell,
            "-g", agent_group,
            agent_name,
        ]
        return self._run_command(cmd)
    
    def set_dir_privs(self, agent_home: Path, agent_name: str, user_name: str) -> bool:
        """Open the agent's home to user_name, the account the agent runtime works as, and protect it."""
        home_path = str(self._existing_home(agent_home))
        pwd.getpwnam(user_name)
        self._run_command(['chmod', '0750', '--', home_path])
        self._run_command(['setfacl', '-m', f'u:{user_name}:rwx', '--', home_path])
        self._run_command([
            'setfacl', '-d', '-m',
            f'u:{user_name}:rwx,u:{agent_name}:rwx', '--', home_path,
        ])
        return self.protect_home(agent_home, agent_name)

    def protect_home(self, agent_home: Path | str, agent_name: str) -> bool:
        """Keep the agent from replacing the root-owned files in its home (its rules and identity).

        Whoever may write to a directory may rename or delete any file in it, also
        one of root. So the home belongs to root and has the sticky bit, like /tmp:
        the agent keeps full rights to its own files and none to those of others.
        """
        home_path = str(self._existing_home(Path(agent_home)))
        self._run_command(['setfacl', '-m', f'u:{agent_name}:rwx', '--', home_path])
        self._run_command(['chown', '--no-dereference', 'root', '--', home_path])
        self._run_command(['chmod', '+t', '--', home_path])
        return True

    @staticmethod
    def _existing_home(agent_home: Path) -> Path:
        if not agent_home.is_absolute() or ".." in agent_home.parts:
            raise ValueError("Agent home must be an absolute path without '..'")
        agent_home = agent_home.resolve(strict=True)
        if agent_home == Path("/") or not agent_home.is_dir():
            raise ValueError("Agent home must be an existing directory other than '/'")
        return agent_home

    def move_aside(self, path: Path | str) -> Path:
        """Rename a leftover directory to <path>.stale-<UTC time>; nothing is deleted."""
        path = Path(path)
        if not path.is_absolute() or ".." in path.parts or len(path.parts) < 3:
            raise ValueError(f"Refusing to move {path}: needs an absolute path below a top-level directory")
        if path.is_symlink() or not path.is_dir():
            raise ValueError(f"Refusing to move {path}: not a real directory")
        target = path.with_name(f"{path.name}.stale-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Cannot move {path} aside: {target} exists")
        os.rename(path, target)
        LOGGER.warning("Moved leftover directory aside: %s -> %s", path, target)
        return target

    def remove_agent_user(self, agent_name: str) -> bool:
        """Remove an agent account, its home directory and mail spool."""
        if not isinstance(agent_name, str) or not agent_name or agent_name.startswith("-"):
            raise ValueError("Agent username must be a non-empty name, not an option")
        try:
            account = pwd.getpwnam(agent_name)
        except KeyError as exc:
            raise FileNotFoundError(f"User {agent_name!r} does not exist") from exc
        if account.pw_uid == 0:
            raise ValueError("Cannot remove a root account")
        home = Path(account.pw_dir)
        if not home.is_absolute() or ".." in home.parts or home == Path("/"):
            raise ValueError(f"Invalid home directory for user {agent_name!r}: {home}")
        if self._is_protected_home(home, account):
            # userdel removes only a home the account owns, so give back the one protect_home took.
            self._run_command(["chown", "--no-dereference", agent_name, "--", str(home)])
        command = ["userdel", "--remove", "--", agent_name]
        return self._run_command(command)

    @staticmethod
    def _is_protected_home(home: Path, account: pwd.struct_passwd) -> bool:
        """The mark of protect_home: a real directory of root, sticky, still with the account's group.

        Any other directory that is not the account's stays under userdel's own refusal.
        """
        try:
            info = home.lstat()
        except OSError:
            return False
        return (stat.S_ISDIR(info.st_mode) and bool(info.st_mode & stat.S_ISVTX)
                and info.st_uid == 0 and info.st_gid == account.pw_gid != 0)

    def _run_command(self, command: list[str]) -> bool:
        try:
            subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    text=True,
                )
            return True
        except subprocess.CalledProcessError as e:
            raise CommandExecutionError(e) from e

    def copy_agent_files(self, source_path: Path | str, target_path: Path | str, file_extension: str) -> list[str]:
        """Copy *.<extension> files as root-owned, read-only regular files; returns their names.

        For files the agent runtime reads: OpenClaw refuses workspace files that
        are symlinks. Each file is replaced atomically, also an old symlink, and
        never written through one: the agent may write to the target directory.
        """
        source, target = Path(source_path), Path(target_path)
        if not source.is_dir():
            raise FileNotFoundError(f"Source directory does not exist: {source}")
        if not target.is_dir():
            raise FileNotFoundError(f"Target directory does not exist: {target}")
        copied = []
        for file in sorted(source.glob(f"*.{file_extension.lstrip('.')}")):
            if not file.is_file():
                continue
            descriptor, temporary = tempfile.mkstemp(prefix=f".{file.name}.", dir=target)
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(file.read_bytes())
                    self._drop_acl(handle.fileno())
                    os.fchmod(handle.fileno(), 0o644)
                os.replace(temporary, target / file.name)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
            copied.append(file.name)
        return copied

    @staticmethod
    def _drop_acl(descriptor: int) -> None:
        """Remove the ACL a new file inherits from the home, where the agent has rwx.

        With it only the ACL mask, that is the file mode, would keep the agent from writing.
        """
        try:
            os.removexattr(descriptor, "system.posix_acl_access")
        except OSError as error:
            if error.errno not in (errno.ENODATA, errno.EOPNOTSUPP):
                raise

    def link_agent_files(self, source_path: Path | str, target_path: Path | str, file_extension: str) -> list[str]:
        """Link *.<extension> files into the target directory; returns their names.

        An existing file or link of the same name, also a dangling one, is replaced.
        """
        source, target = Path(source_path).absolute(), Path(target_path).absolute()
        if not source.is_dir():
            raise FileNotFoundError(f"Source directory does not exist: {source}")
        target.mkdir(parents=True, exist_ok=True)
        linked = []
        for file in sorted(source.glob(f"*.{file_extension.lstrip('.')}")):
            if not file.is_file():
                continue
            link = target / file.name
            if link.is_symlink() or link.is_file():
                link.unlink()
            link.symlink_to(file)
            linked.append(file.name)
        return linked
