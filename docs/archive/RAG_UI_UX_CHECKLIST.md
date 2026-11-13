# RAG UI/UX verification

## Executed AppTest checks

Five dedicated tests in `tests/test_rag_ui.py` passed with isolated databases and
mocked generation. Existing navigation and generation/scenario AppTests also ran
in the safe integration selection. They check:

- Optional RAG control, readiness and relevant passage identifiers.
- Source details and source-snapshot export control rendering.
- Scope changes hide stale evidence; selection changes refresh context.
- Missing knowledge, empty retrieval and empty evidence disable RAG generation.
- Explicit generation, saved-result reuse and safe provider errors without retry.
- Explanation sections separate observed evidence, documented context and assumptions.
- Approval requires review notes/check; approved supported proposals enable the
  callback to the existing Scenario Comparison page.

AppTest cannot establish visual responsiveness, real download behavior, screen
reader quality or spinner animation. Loading states use native `st.spinner`;
controls use native labels, checkboxes, expanders, forms and buttons. No CSS or
JavaScript was added to the product UI.

## Real browser attempt and pending checks

Headless Edge was attempted with a fresh profile, sanitized backend environment
without a Groq key, and isolated storage. It failed before loading the app: first
GPU-process failure, then CDP `Page.enable` timeout with in-process GPU. A separate
Chrome attempt also timed out at CDP `Page.enable`. No app browser verification or
screenshots were completed. These are browser-startup infrastructure failures,
not evidence of a product rendering defect. See
`outputs/reports/rag/browser/verification.json` and `edge_attempt.json`.

Reproduce on a working browser environment:

```powershell
.\.venv\Scripts\python.exe scripts/archive/verify_rag_browser.py
# Optional Chrome:
.\.venv\Scripts\python.exe scripts/archive/verify_rag_browser.py --browser 'C:/Program Files/Google/Chrome/Application/chrome.exe'
```

The script launches only its own hidden processes, removes the backend Groq key,
uses isolated storage and closes those processes after verification. It does not
click Generate, approve recommendations or invoke simulation. If it succeeds,
its screenshots/download checks provide additional evidence beyond AppTest.

## Manual checklist (pending)

1. Start SmartBPM locally; open AI Recommendations. Confirm existing sidebar pages
   and visual theme. Check at desktop and phone widths without horizontal overflow.
2. Enable RAG. Confirm readiness count, whole-case evidence scope and explicit
   generation notice. Load verified evidence and watch loading/status feedback.
3. Review source expanders: title, source/passage ID, scope, locator, URL, short
   context and limitations. Follow the official link and compare the paraphrase.
4. Download selected evidence and retrieved source JSON; inspect their identifiers,
   source URLs, knowledge version and analytical package binding.
5. Change selected evidence and process scope. Verify stale selections cannot
   silently generate with old source context. With empty selection, check disabling.
6. Test missing knowledge in an isolated copy: show a useful error and block RAG
   generation; switching RAG off must retain the existing evidence-only workflow.
7. With a deliberately unconfigured backend, confirm safe generation feedback and
   no connection probes. Do not use a live key without explicit authorization.
8. In an isolated mocked workflow, inspect “Why did SmartBPM recommend this?”,
   cited context, exact observed evidence, hypothetical assumptions and limitations.
9. Check keyboard order, visible focus, accessible labels, contrast, source-link
   usability and readable text at zoom. Verify native controls remain usable on mobile.
10. In isolated test storage, save approval/rejection with notes. Confirm scenario
    navigation, no automatic run, bounded parameters, paired comparison and exports.
    These workflow mechanics passed AppTest/synthetic tests; real-browser checks remain pending.

Live provider output quality, a human accessibility review and a real-browser
approval/comparison walkthrough remain explicitly unverified.
