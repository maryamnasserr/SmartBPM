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


def page_header(question: str, subtitle: str | None = None) -> None:
    """Page title phrased as the business question the page answers."""
    st.title(question)
    if subtitle:
        st.caption(subtitle)


def kpi_row(kpis: Sequence[tuple[str, object, str | None]]) -> None:
    """One row of plain-language KPI cards; the third item is the tooltip text."""
    if not kpis:
        return
    for column, (label, value, help_text) in zip(st.columns(len(kpis)), kpis):
        column.metric(label, value, help=help_text or None, border=True)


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
