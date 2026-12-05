"""The project: its Git folders, storage mode and where records are kept."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

FOLDER = ".ratifypoint"
LOCAL_LINE = "/.ratifypoint/"


class NotInRepositoryError(Exception):
    """The folder is not inside a Git repository."""


@dataclass(frozen=True)
class Checkout:
    """The branch and committed revision a confirmation was opened against."""

    branch: str
    commit: str


@dataclass(frozen=True)
class Project:
    """root — the current worktree; main — the main worktree, which holds
    everything excluded from Git for all worktrees."""

    root: Path
    main: Path
    exclude: Path
    git_directory: Path
    home: Path
    mode: str

    @property
    def base(self) -> Path:
        """Where records and settings live: Git-tracked ones in this worktree,
        local-mode ones in the main worktree."""
        if self.mode == "local":
            return self.main
        return self.root

    @property
    def records(self) -> Path:
        return self.base / FOLDER / "records"

    @property
    def settings(self) -> Path:
        return self.base / FOLDER / "settings.json"

    @property
    def set_up(self) -> bool:
        """A project is set up once it has settings."""
        return self.settings.exists()

    @property
    def lock_file(self) -> Path:
        return self.exclude.with_name("ratifypoint.lock")

    @property
    def write_journal(self) -> Path:
        directory = (
            self.exclude.parent.parent if self.mode == "local" else self.git_directory
        )
        return directory / "ratifypoint-write.json"

    def checkout(self) -> Checkout:
        references = []
        for arguments in (
            ("symbolic-ref", "-q", "HEAD"),
            ("rev-parse", "--verify", "-q", "HEAD"),
        ):
            completed = subprocess.run(
                ["git", "-C", str(self.root), *arguments],
                capture_output=True,
                text=True,
            )
            # Detached and unborn HEAD are valid working states.
            if completed.returncode not in (0, 1):
                completed.check_returncode()
            references.append(completed.stdout.strip())
        return Checkout(*references)

    def in_git(self, path: Path) -> bool:
        """True for files Git keeps: shared-mode records and settings."""
        return self.mode == "shared" and path.is_relative_to(self.root / FOLDER)

    def shown(self, path: Path) -> str:
        """The path as the user knows it: from the project root, or from ~."""
        if path.is_relative_to(self.root):
            return path.relative_to(self.root).as_posix()
        if path.is_relative_to(self.home):
            return "~/" + path.relative_to(self.home).as_posix()
        return path.as_posix()


def open_project(start: Path, home: Path) -> Project:
    """The project of the Git repository that contains `start`."""
    try:
        found = _git(
            start,
            "rev-parse",
            "--path-format=absolute",
            "--show-toplevel",
            "--git-common-dir",
            "--absolute-git-dir",
        )
    except subprocess.CalledProcessError as error:
        raise NotInRepositoryError(str(start)) from error
    root_line, common_line, git_line = found.splitlines()
    root = Path(root_line)
    common = Path(common_line)
    # The first worktree listed is the main one.
    first = _git(start, "worktree", "list", "--porcelain").splitlines()[0]
    main = Path(first.removeprefix("worktree "))
    exclude = common / "info" / "exclude"
    mode = "shared"
    if LOCAL_LINE in _lines(exclude):
        mode = "local"
    return Project(
        root=root,
        main=main,
        exclude=exclude,
        git_directory=Path(git_line),
        home=home,
        mode=mode,
    )


def set_mode(project: Project, mode: str) -> None:
    """Local mode hides .ratifypoint/ from Git."""
    lines = [line for line in _lines(project.exclude) if line != LOCAL_LINE]
    if mode == "local":
        lines.append(LOCAL_LINE)
    project.exclude.parent.mkdir(parents=True, exist_ok=True)
    project.exclude.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def _git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()
