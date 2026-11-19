"""Small reusable Streamlit helpers so every page shares the same layout.

Uses native Streamlit elements only (theme from ``.streamlit/config.toml``):
no custom JavaScript and no custom CSS. Text-building logic lives in plain
functions (``evidence_label``, ``filter_banner_text``, ``glossary_help``) so it
can be unit-tested without a running app.
"""
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import streamlit as st

from smartbpm.business_view import GLOSSARY

EVIDENCE_KINDS = {
    "fact": ("📊 Fact from data", "blue"),
    "prediction": ("🔮 Prediction", "violet"),
    "documentation": ("📘 Official documentation", "gray"),
    "ai": ("🤖 AI suggestion", "orange"),
    "decision": ("✅ Human decision", "green"),
    "whatif": ("🧪 What-if estimate", "primary"),
}

ANALYST_EXPANDER_LABEL = "For analysts – technical details"

# Short, plain-language honesty statements shared by every page (one wording everywhere).
WAITING_NOTE = "Durations include waiting time; the log cannot separate waiting from working time."
NO_BOTTLENECK_NOTE = "No causal bottleneck is claimed: the data show where time passes, not why."
WHAT_IF_NOTE = "Modelled what-if on recorded histories; not a forecast or proven saving."
REPEAT_SHORT_NOTE = ("Some repeats are legitimate: rejected declarations may be resubmitted "
                     "(official process rule).")
# Official process rule OFF-003 ("Rejection and resubmission"), verbatim from
# data/rag_knowledge/knowledge_records.jsonl; tests keep the two identical.
RESUBMISSION_RULE_ID = "OFF-003"
RESUBMISSION_RULE_TITLE = "Rejection and resubmission"
RESUBMISSION_RULE_TEXT = ("After rejection, an employee may submit again or reject the request. "
                          "Repetition alone therefore does not establish unnecessary work.")
RESUBMISSION_RULE_SOURCE = "BPI Challenge 2020 process description"


def page_header(question: str, subtitle: str | None = None) -> None:
    """Page title phrased as the business question the page answers."""
    st.title(question)
    if subtitle:
        st.caption(subtitle)


def kpi_row(kpis: Sequence[tuple[str, object, str | None]], captions: dict[str, str] | None = None) -> None:
    """One row of plain-language KPI cards; the third item is the tooltip text.

    ``captions`` maps a card label to a short line shown directly under that card.
    """
    if not kpis:
        return
    captions = captions or {}
    for column, (label, value, help_text) in zip(st.columns(len(kpis)), kpis):
        column.metric(label, value, help=help_text or None, border=True)
        if label in captions:
            column.caption(captions[label])


def scope_note(uses: str) -> str:
    """Say that sidebar filters do not apply and what the page uses instead. Returns the text."""
    text = f"Sidebar filters don't apply to this page. It uses {uses.strip().rstrip('.')}."
    st.caption(text)
    return text


def resubmission_rule() -> str:
    """The official resubmission rule as one short sentence with its source. Returns the text."""
    text = (f"Official process rule “{RESUBMISSION_RULE_TITLE}” ({RESUBMISSION_RULE_ID}, "
            f"{RESUBMISSION_RULE_SOURCE}): {RESUBMISSION_RULE_TEXT}")
    st.caption("📘 " + text)
    return text


def evidence_label(kind: str) -> str:
    """Badge text for an evidence kind; raises ValueError for unknown kinds."""
    if kind not in EVIDENCE_KINDS:
        raise ValueError(f"Unknown evidence kind {kind!r}; expected one of {sorted(EVIDENCE_KINDS)}")
    return EVIDENCE_KINDS[kind][0]


def evidence_badge(kind: str) -> str:
    """Show where a piece of content comes from. Returns the badge text."""
    label = evidence_label(kind)
    st.badge(label, color=EVIDENCE_KINDS[kind][1])
    return label


def what_this_means(text: str) -> None:
    """A short highlighted interpretation (one or two sentences)."""
    with st.container(border=True):
        st.markdown(f"💡 **What this means:** {text.strip()}")


def caveat(text: str) -> None:
    """A visible, neutral limitation box (never hidden in an expander)."""
    st.info(text.strip(), icon="ℹ️")


@contextmanager
def analyst_section() -> Iterator[None]:
    """Collapsed expander holding technical details for analysts."""
    with st.expander(ANALYST_EXPANDER_LABEL, expanded=False):
        yield


def filter_banner_text(n_filtered: int, n_total: int) -> str:
    if n_total < 0 or not 0 <= n_filtered <= n_total:
        raise ValueError(f"Need 0 <= n_filtered <= n_total, got {n_filtered} and {n_total}")
    if n_filtered == n_total:
        return f"Showing all {n_total:,} declarations"
    return f"Filtered: {n_filtered:,} of {n_total:,} declarations"


def filter_banner(n_filtered: int, n_total: int) -> str:
    """Say whether the page shows all declarations or a filtered subset. Returns the text."""
    text = filter_banner_text(n_filtered, n_total)
    st.caption(text)
    return text


def glossary_help(term: str) -> str:
    """GLOSSARY text for tooltips; exact key first, then case-insensitive. KeyError if absent."""
    if term in GLOSSARY:
        return GLOSSARY[term]
    by_lower = {key.lower(): value for key, value in GLOSSARY.items()}
    try:
        return by_lower[term.strip().lower()]
    except KeyError:
        raise KeyError(f"No glossary entry for {term!r}; known terms: {sorted(GLOSSARY)}") from None
