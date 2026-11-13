# Archived scripts

One-time verification and audit scripts from earlier project days. They are kept for provenance:
the archived day reports in `docs/archive/` cite their output. They are **not** part of the current pipeline.

- **Browser checks** (`verify_*_browser.py`, `verify_uat_controls.py`, `verify_process_map_ui.py`) drive a local
  Edge/Chromium over CDP. `verify_uat_browser.py` is their shared helper; the others import it as a sibling,
  so keep the group together. Per-section rendering is now covered by `tests/test_app_pages.py` (Streamlit AppTest).
  The most recent check, `scripts/verify_day33_browser.py`, stays in `scripts/` and imports the helper from here.
- **One-time audits:** `audit_provider_cleanup.py`, `audit_redesign_metrics.py` and `audit_uat_data.py`.
- **`verify_day29_groq.py`:** a Day 29 page check. It reads `GROQ_API_KEY` and can make a live request when a key is set.

Run from the repository root, e.g. `.\.venv\Scripts\python.exe scripts/archive/audit_uat_data.py`.
Every script resolves the repository root as `Path(__file__).resolve().parents[2]`.
