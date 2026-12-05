"""clean_memory: a cleanup run, portion by portion."""

import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import combinations
from pathlib import Path

from ..delivery import EDITED, HEADINGS, record_line
from ..knowledge import Lifecycle, edited
from ..knowledge.related import related_changes
from ..model.form import Record
from ..model.scope import PROJECT, is_pattern, shown_scope
from .session import Session

# 8 thousand tokens, a token taken as 4 characters.
PORTION = 32000
# Share of significant words two records of one scope have in common to be
# shown as worded alike: a candidate duplicate, never a verdict.
SIMILAR = 0.5
# A rule is usually saved while its code is written; commits within this time
# after it was saved or confirmed are that work, not a change to doubt.
GRACE = timedelta(days=1)
FIRST = (
    "Memory cleanup in 3 passes: 1 records to doubt, 2 duplicates and "
    "contradictions, 3 open questions. Each item asks one question; answer with "
    "edit_record actions."
)
TITLES = {
    1: "records to doubt",
    2: "duplicates and contradictions",
    3: "open questions",
}
ANSWERS = {
    1: (
        "Answers: read the record and any changed files or related records. "
        "A related change is a reason to review, not proof this record is wrong. "
        'Still correct: {"id": "<id>", "action": "confirm"}; it no longer '
        "holds: ask the user; partly correct, or a new scope path or date: "
        '{"id": "<id>", "action": "replace", <corrected fields>}; no longer true, '
        'or another record states it correctly: {"id": "<id>", "action": '
        '"delete"}. Skip what you can\'t check now.'
    ),
    2: (
        "Which of these say the same thing, and which contradict each other? Does "
        "any state several requirements?\n"
        'Answers: same thing: {"ids": ["<id>", "<id>"], "action": "replace", '
        "<merged fields>}; contradiction: ask the user which one is right, then "
        '{"id": "<wrong one>", "action": "delete"}; if the user can\'t decide now, '
        "save a question with save_record whose related names both: it is shown "
        "next to them until it is answered. A narrower scope that differs because "
        'of its folder is not a contradiction: {"id": "<id>", "action": '
        '"not_conflict", "other_id": "<id>"}. Closely related: {"id": "<id>", '
        '"action": "link", "other_id": "<id>"}. Several requirements: save each as '
        'its own record with save_record, then {"id": "<id>", "action": '
        '"delete"}.'
    ),
    3: (
        'Answers: answered by a record: {"id": "<question id>", "action": "close", '
        '"answer_id": "<record id>"}; the user knows the answer: save it with '
        'save_record and "question_id": "<question id>". Skip questions with no '
        "answer yet."
    ),
}
NEXT = (
    "This tool only reads records. Next: propose each change separately with "
    "edit_record and each new record with save_record; skip this if there are "
    "none. Each proposal requires direct MCP confirmation. After the user has "
    "answered, call clean_memory() for the next portion."
)
END = (
    "Cleanup complete; no more clean_memory calls are needed. Items found: {passes}. "
    "Tell the user what was checked, what was found and what was changed (from the "
    "edit_record and save_record results), even if nothing."
)
# Words too common to make two records related.
STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "not",
        "all",
        "use",
        "when",
        "into",
        "has",
        "have",
        "its",
        "our",
        "will",
        "can",
        "must",
    }
)


@dataclass(frozen=True)
class Item:
    """One question with its records; `key` says it was already shown."""

    key: tuple[str, ...]
    text: str


class Cleaner:
    """The cleanup run, kept in the server process."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.run: set[str] | None = None
        self.shown: set[tuple[str, ...]] = set()
        self.pass_number = 1
        self.portion = 0
        self.item_number = 0
        # Items of each pass, for the report at the end; passes found empty since
        # the last portion, for its first line.
        self.found: dict[int, int] = {}
        self.empty: list[int] = []

    def clean(self) -> str:
        if self.run is not None:
            return self._next()
        records, _ = self.session.records()
        lifecycle = Lifecycle(records, date.today().isoformat())
        self.run = {record["id"] for record in _active(lifecycle, None)}
        self.shown = set()
        self.pass_number = 1
        self.portion = 0
        self.item_number = 0
        self.found = {number: 0 for number in TITLES}
        self.empty = []
        text = self._next()
        # Nothing shown: every pass is empty, the answer is the end.
        if not self.shown:
            return text
        return f"{FIRST}\n{text}"

    def _next(self) -> str:
        """The next portion; records no longer active are left out of it."""
        records, _ = self.session.records()
        lifecycle = Lifecycle(records, date.today().isoformat())
        active = _active(lifecycle, self.run)
        while self.pass_number <= len(TITLES):
            items = [
                item
                for item in _items(self.session, self.pass_number, lifecycle, active)
                if item.key not in self.shown
            ]
            if items:
                return self._portion(items)
            if self.portion == 0:
                self.empty.append(self.pass_number)
            self.pass_number += 1
            self.portion = 0
            self.item_number = 0
        self.run = None
        passes = [
            f"pass {number} ({title}) {self.found[number]}"
            for number, title in TITLES.items()
        ]
        return END.format(passes="; ".join(passes)) + "\n"

    def _portion(self, items: list[Item]) -> str:
        portions = _packed(items)
        self.portion += 1
        total = self.portion + len(portions) - 1
        lines = []
        if self.empty:
            empty = ", ".join(f"{number} ({TITLES[number]})" for number in self.empty)
            lines.append(f"Nothing found in passes {empty}.")
            self.empty = []
        lines.append(
            f"Pass {self.pass_number} of {len(TITLES)}, portion {self.portion} of "
            f"{total}: {TITLES[self.pass_number]}."
        )
        for item in portions[0]:
            self.shown.add(item.key)
            self.item_number += 1
            self.found[self.pass_number] += 1
            lines.append(f"Item {self.item_number}. {item.text}")
        lines += [ANSWERS[self.pass_number], NEXT]
        return "\n".join(lines) + "\n"


def _active(lifecycle: Lifecycle, run: set[str] | None) -> list[Record]:
    """Active records; of the run only, once it has started."""
    active = []
    for record in lifecycle.records:
        if lifecycle.states[record["id"]] not in ("active", "closed"):
            continue
        if run is not None and record["id"] not in run:
            continue
        active.append(record)
    return active


def _items(
    session: Session, pass_number: int, lifecycle: Lifecycle, active: list[Record]
) -> list[Item]:
    if pass_number == 1:
        return _doubtful(session, active, lifecycle)
    current = [record for record in active if record["id"] in lifecycle.in_effect]
    if pass_number == 2:
        return _groups(current)
    return _questions(lifecycle.closed, current)


def _doubtful(
    session: Session, active: list[Record], lifecycle: Lifecycle
) -> list[Item]:
    """Pass 1: a record and its mechanical reasons to doubt it."""
    today = date.today().isoformat()
    root = session.project.root
    history = _has_commits(root)
    items = []
    for record in active:
        reasons = []
        if edited(record):
            reasons.append(EDITED)
        marks = record.get("marks") or {}
        checked = max(record["created_at"], marks.get("checked", ""))
        for path in record["scopes"]:
            if path == PROJECT or is_pattern(path):
                continue
            if not session.file(path).exists():
                reasons.append(f"Its scope path {path} no longer exists.")
                continue
            # A record about one file is about its code: a change may undo it.
            if path.endswith("/") or not history:
                continue
            commits = _commits_after(root, path, checked)
            if commits:
                reasons.append(
                    f"{path} changed in Git after the record was saved or last "
                    f"confirmed on {checked[:10]} (commits: {commits})."
                )
        until = record.get("effective_until")
        if until and until < today:
            reasons.append(f"It was in effect until {until}.")
        for identity in related_changes(record, lifecycle):
            reasons.append(
                f"Related record {identity} changed or needs review. "
                "Check whether that affects this record."
            )
        if reasons:
            reason = " ".join(reasons)
            text = f"{record_line(record, [])} Reason: {reason} Is it still correct?"
            items.append(Item((record["id"], "reason"), text))
    return items


def _has_commits(root: Path) -> bool:
    """A repository without commits has no history to compare with."""
    done = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
        capture_output=True,
    )
    return done.returncode == 0


def _commits_after(root: Path, path: str, checked: str) -> int:
    """Commits that changed a file a day or more after a record was saved or
    confirmed: the first day's commits are the work the record was saved with."""
    moment = datetime.strptime(checked, "%Y-%m-%dT%H:%M:%SZ") + GRACE
    since = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    # --since alone stops at the first commit dated earlier; a filter does not.
    done = subprocess.run(
        ["git", "-C", str(root), "log", f"--since-as-filter={since}", "--format=%H"]
        + ["--", path],
        capture_output=True,
        text=True,
        check=True,
    )
    return len(done.stdout.split())


def _groups(records: list[Record]) -> list[Item]:
    """Pass 2: every active record of one scope and heading, an item per scope,
    with the pairs worded alike. A single record is an item too, for several
    requirements; a scope whose records were already shown together is not."""
    groups: dict[tuple[str, str], list[Record]] = {}
    for record in records:
        for heading, kinds in HEADINGS:
            if record["kind"] not in kinds:
                continue
            for scope in record["scopes"]:
                groups.setdefault((scope, heading), []).append(record)
    items = []
    shown: set[tuple[str, frozenset[str]]] = set()
    for (scope, heading), members in groups.items():
        same = (heading, frozenset(record["id"] for record in members))
        if same in shown:
            continue
        shown.add(same)
        lines = [f"Scope {shown_scope(scope)}, all {heading}:"]
        lines += [record_line(record, []) for record in members]
        for a, b in combinations(members, 2):
            if _alike(a, b):
                lines.append(f"Worded alike: [{a['id']}] and [{b['id']}].")
        items.append(Item((scope, heading), "\n".join(lines)))
    return items


def _alike(a: Record, b: Record) -> bool:
    """Most of their significant words are the same."""
    a_words = _words(a)
    b_words = _words(b)
    if not a_words or not b_words:
        return False
    shared = len(a_words & b_words) / len(a_words | b_words)
    return shared >= SIMILAR


def _questions(closed: set[str], records: list[Record]) -> list[Item]:
    """Pass 3: an open question and the records of its scope that share
    significant words with it; a question is never an answer, and a question
    without candidates is not an item."""
    items = []
    for question in records:
        if question["kind"] != "question" or question["id"] in closed:
            continue
        words = _words(question)
        candidates = []
        for record in records:
            if record["kind"] == "question":
                continue
            if not set(record["scopes"]) & set(question["scopes"]):
                continue
            if not _words(record) & words:
                continue
            candidates.append(record_line(record, []))
        if not candidates:
            continue
        text = (
            f"{record_line(question, [])} Candidates: {'; '.join(candidates)} "
            "Does one of these answer it?"
        )
        items.append(Item((question["id"],), text))
    return items


def _words(record: Record) -> set[str]:
    """Words of 3+ letters or digits, without the common ones."""
    text = f"{record['title']} {record['statement']}".lower()
    words = set(re.findall(r"[^\W_]{3,}", text))
    return words - STOP_WORDS


def _packed(items: list[Item]) -> list[list[Item]]:
    """Items in portions of up to PORTION characters; an item is never split, a
    larger one is a portion of its own."""
    portions: list[list[Item]] = [[]]
    size = 0
    for item in items:
        if portions[-1] and size + len(item.text) > PORTION:
            portions.append([])
            size = 0
        portions[-1].append(item)
        size += len(item.text)
    return portions
