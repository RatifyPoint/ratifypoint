"""init_project: ask the user for storage and language before writing settings."""

from dataclasses import replace

from ..storage import set_mode, write_language
from .session import CommandError, Session, Window

MODES = ("local", "shared")
HEAD = "Set up RatifyPoint in this project."
MODE_QUESTION = "Where should RatifyPoint keep this project's knowledge?"
MODE_DETAILS = (
    "Local: only on this computer. Nothing goes to Git or to colleagues.\n"
    "Shared: in the repository. Records go to Git with your commits."
)
LANGUAGE_QUESTION = "In which language should this project's records be written?"
LANGUAGE_DETAILS = "Choose Other to enter a language in the next step."


class Initializer:
    """Setup has no agent-supplied answers or pending state."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def init(self) -> str:
        mode = self.session.ask(
            Window(HEAD, MODES, question=MODE_QUESTION, details=MODE_DETAILS)
        )
        language_choice = self.session.ask(
            Window(
                HEAD,
                ("english", "other"),
                question=LANGUAGE_QUESTION,
                details=LANGUAGE_DETAILS,
            )
        )
        if language_choice.option == "english":
            chosen_language = "English"
        else:
            chosen_language = self.session.ask(
                Window(HEAD, (), question=LANGUAGE_QUESTION, field="Language")
            ).text
            if not chosen_language.strip():
                raise CommandError(
                    "Set up RatifyPoint: no language supplied; nothing saved.\n"
                )
        with self.session.writing(language_choice):
            project = self.session.project
            set_mode(project, mode.option)
            self.session.project = replace(project, mode=mode.option)
            write_language(self.session.project, chosen_language)
        return (
            f"RatifyPoint is set up here in {mode.option} mode. "
            f"Write records in {chosen_language}. "
            "Use save_record to propose knowledge; each record is confirmed directly.\n"
        )
