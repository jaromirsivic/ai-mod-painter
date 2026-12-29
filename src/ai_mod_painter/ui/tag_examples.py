"""The window of the Info button in the filter: how to write an expression for the tags.

It has the rules, many examples with what each of them finds, and usual mistakes with what the
app says about them. The texts can be selected and copied.
"""

from __future__ import annotations

from html import escape

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout, QWidget

from ai_mod_painter.core.tag_expression import TagExpression, TagExpressionError

RULES = (
    "A number from 1 to 9 is a tag the image must have. It may have others too.",
    "A list in square brackets, such as <code>[1,2]</code>, wants at least one of its tags.",
    "<code>none</code> is an image without any tag.",
    "<code>and</code> wants both sides, <code>or</code> at least one of them, and "
    "<code>not</code> turns around what follows it.",
    "<code>not</code> comes first, then <code>and</code>, then <code>or</code>. Round brackets "
    "change the order.",
    "Upper and lower case are the same. An empty field finds everything, as All does.",
    "The other rows of the filter must fit as well.",
)
"""As HTML."""
STYLE = "code { font-family: Consolas, Menlo, monospace; font-weight: 600; }"

EXAMPLES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "One tag",
        (
            ("3", "Has the tag 3, alone or with others."),
            ("not 3", "Does not have the tag 3. Images without any tag are found too."),
            ("none", "Has no tag at all."),
            ("not none", "Has at least one tag, no matter which."),
        ),
    ),
    (
        "One of several",
        (
            ("[1,2]", "Has 1 or 2, or both."),
            ("1 or 2", "The same, written with or."),
            ("[1,2,3]", "Has at least one of the three."),
            ("[4,none]", "Has 4, or has no tag at all."),
            ("[1,2] and not (1 and 2)", "Has exactly one of the two: 1 or 2, but not both."),
        ),
    ),
    (
        "All of several",
        (
            ("1 and 4", "Has both 1 and 4."),
            ("1 and 4 and 5", "Has all three."),
            ("[1,2] and [4,5]", "Has one of 1 and 2, and also one of 4 and 5."),
            ("[1,2] and 3", "Has 3, and 1 or 2 with it."),
        ),
    ),
    (
        "Leaving out",
        (
            ("1 and not 4", "Has 1, but not 4."),
            ("not [4,7]", "Has neither 4 nor 7. Images without any tag are found too."),
            ("not 4 and not 7", "The same, written with and."),
            ("not [4,7] and not none", "Has neither 4 nor 7, but has some other tag."),
            ("not (1 and 2)", "Does not have both at once; one of them alone is fine."),
            ("1 and not [2,3,4,5,6,7,8,9]", "Has 1 and nothing else."),
        ),
    ),
    (
        "Order and round brackets",
        (
            ("1 or 2 and 4", "and comes before or: has 1, or has both 2 and 4."),
            ("(1 or 2) and 4", "Has 4, and 1 or 2 with it."),
            ("not 1 and 4", "not belongs only to the 1: has 4, but not 1."),
            ("not (1 and 4)", "not belongs to the whole bracket: anything but 1 and 4 together."),
            ("([1,2] and [3]) and (not([4,7]))", "Has 3, and 1 or 2 with it, but neither 4 nor 7."),
            ("(1 or 2) and 3 and not (4 or 7)", "The same, written shorter."),
            ("(1 and 4) or (2 and 5)", "Has the pair 1 and 4, or the pair 2 and 5."),
        ),
    ),
    (
        "Grades: 1 fits, 2 is a little off, 3 cannot be used, 4 is unsure, 5 is unreal",
        (
            ("not [1,2,3]", "Has no grade yet."),
            ("1 and not [4,5]", "Surely good: fits, with no doubt and not unreal."),
            ("[1,2] and not 5", "Can be used: fits or is a little off, and is not unreal."),
            ("[1,2,3] and 4", "Has a grade the agent was not sure of: look at it yourself."),
            ("3 or 5", "Bad: cannot be used, or is unreal."),
            ("1 and 5", "Unreal, although the aircraft fits."),
            ("[2,3] and not 4", "Surely has a flaw: 2 or 3, with no doubt."),
            ("4 and not [1,2,3]", "Marked as unsure, but without a grade."),
            (
                "(1 and 2) or (1 and 3) or (2 and 3)",
                "Has more than one grade, probably by mistake.",
            ),
        ),
    ),
)

MISTAKES = (
    ("1 2", "1 and 2"),
    ("1, 2", "[1,2]"),
    ("[1 or 2]", "(1 or 2)"),
    ("1 and", "1 and 2"),
    ("(1 or 2 and 4", "(1 or 2) and 4"),
    ("0", "none"),
    ("12", "1 and 2"),
)
"""What does not work, and what was probably meant."""


def _error_of(text: str) -> str:
    try:
        TagExpression(text)
    except TagExpressionError as error:
        return str(error)
    return ""


def _table(rows) -> str:
    cells = "".join(
        f'<tr><td width="42%"><code>{escape(text)}</code></td><td>{description}</td></tr>'
        for text, description in rows
    )
    return f'<table width="100%" cellspacing="0" cellpadding="4">{cells}</table>'


def examples_html() -> str:
    parts = ["<h3>Rules</h3><ul>", *(f"<li>{rule}</li>" for rule in RULES), "</ul>"]
    for title, examples in EXAMPLES:
        rows = ((text, escape(description)) for text, description in examples)
        parts += [f"<h3>{escape(title)}</h3>", _table(rows)]
    rows = (
        (wrong, f"{escape(_error_of(wrong))}<br>Write <code>{escape(right)}</code>")
        for wrong, right in MISTAKES
    )
    parts += ["<h3>What does not work</h3>", _table(rows)]
    return "".join(parts)


class TagExamples(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tag expressions")
        self.text = QTextBrowser()
        self.text.document().setDefaultStyleSheet(STYLE)
        self.text.setHtml(examples_html())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(buttons)
        self.resize(660, 700)
