# Issues
- [ ] B-01 | low | app | Before/after "manual estimate" assumes 1.5 min per line (constant MINUTES_PER_LINE_MANUAL); validate it with a real broker or cite a source for the pitch | app/streamlit_app.py | builder-agent
- [ ] B-02 | low | extract | LLM extractor (parse_llm) is only unit-tested with an injected fake client; never exercised against the real API (no key in env) | core/extract.py parse_llm | builder-agent
- [ ] B-03 | low | api | /export/{run_id}.csv uses an in-memory store (last 50 runs); lost on restart or across multiple workers | api/main.py _RUNS | builder-agent
- [ ] B-04 | low | extract | Generic insurer detection falls back to the filename stem when the insurer name isn't in the file or the rates table (a warning is shown) | core/extract.py extract_statement | builder-agent
- [ ] B-05 | low | app | The "copy" button is the st.code copy icon under the editable text area (Streamlit has no native clipboard button) | app/streamlit_app.py | builder-agent
- [ ] B-06 | med | deploy | Not deployed yet; the hackathon deliverable needs a live link. Streamlit Cloud runs only the app, which will use the in-process fallback (fine) | - | builder-agent
