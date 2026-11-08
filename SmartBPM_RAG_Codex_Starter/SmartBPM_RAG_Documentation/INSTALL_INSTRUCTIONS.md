# Install in SmartBPM

1. Download and extract `SmartBPM_RAG_Codex_Starter.zip`.
2. Copy its `SmartBPM_RAG_Documentation` directory to your local SmartBPM project root (do not overwrite app files).
3. Open VS Code in the SmartBPM project root.
4. Open `SmartBPM_RAG_Documentation/CODEX_START_HERE.md` and ask Codex to follow it, starting with the audit.
5. Do not paste API keys into Codex prompts or commit them.

## Formats
- `.md` = human-readable instructions and research notes; plain UTF-8 text.
- `.jsonl` = one JSON object per line; machine-readable candidate retrieval passages.
- `.pdf` = source research paper for manual checking; not automatically approved for indexing.

Streamlit remains the UI. Python loads the JSONL and retrieves relevant passages; the existing Groq recommendation service consumes the retrieved passages. No Streamlit language change is required.
