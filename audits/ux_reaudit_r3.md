# Right Account: UX/UI re-audit, round 3

Auditor: ux-auditor, 2026-11-26. Tree: HEAD c531be2 (UX fixes in 92ca751).
Run: `RUN_MODE=embedded` Streamlit (as on the live link), system Chrome via Playwright at 1280x720, 1920x1080 and 390x844, plus tall captures.
Checked: landing, demo, grid row selection, detail picker, filters, insurer card, email actions, PT, broken/empty uploads, a keyboard-only walk of the whole demo flow, and `pitch/tools/a11y_probe.py` (output in /tmp/ux_probe3).
Screenshots: `audits/screens/r3/`.
Deployment: per the orchestrator, "not yet deployed" is a user action item, not a scoring blocker. Demo readiness is judged on the local embedded run plus DEPLOY.md.

Measured: load 1.7 s. Demo click to headline 2.9 s. `?demo=1` 3.2 s. At 1280x720 the headline is at y=136 (66 px, one line), and the issue grid and detail card both start at y≈539. axe-core: results page **0 violations**; landing 1 minor (Streamlit uploader, framework). Lowest text contrast 6.54:1. **0 iframes** on the page. `<html lang>` follows the UI.

## Scores (bar: ≥ 8.5 = in front of FRANK's founders as-is)

| Dimension | R1 | R2 | **R3** | Pass? |
|---|---|---|---|---|
| Clarity | 6 | 8.5 | **9.0** | yes |
| Trust | 7 | 8.0 | **8.0** | no: the grid checkbox and the detail card can disagree (UX-R3-01) |
| Visual polish | 5 | 7.5 | **8.0** | no: the default Streamlit data grid breaks the bespoke look (UX-R3-03) |
| Demo readiness | 6 | 7.5 | **8.5** | yes (user still has to deploy; see UX-R-02) |
| Accessibility | 6 | 8.0 | **8.5** | yes, just |

## UX-R items: verification

| ID | Status | Evidence |
|---|---|---|
| UX-R-01 stale picker after filter | **Fixed** | r3/1280_07_filter_neg.png: picker "1. Norte Mútua · Not collected by you · −€69.78" = card title. AppTest test_detail_follows_filters_never_stale exists |
| UX-R-02 deployment | **User action** | DEPLOY.md has cold-start and Cloud-simulation notes. Not deployable from the sandbox |
| UX-R-03 detail far below | **Fixed** | Detail card sits beside the grid at y=539 and is sticky (r3/1280_02, _04) |
| UX-R-04 focus loop | **Fixed** | Keyboard walk: one BODY stop at wrap-around, no IFRAME/BODY pairs. 0 iframes |
| UX-R-05 email action row | **Fixed** (nit: UX-R3-06) | r3/1280_08_insurer_email.png: one aligned row |
| UX-R-06 landing | **Fixed** | r3/1280_01_landing.png: hero card, big demo CTA, "No setup · fictional data · 3 seconds", Check commissions secondary until files present, then primary (r3/1280_10) |
| UX-R-07 invoice vs claim | **Fixed** | Insurer card: "Invoice the statement total (€1,880.37) as usual. Claim the €17.49 difference with the email below." |
| UX-R-08 insurer selector wrap | **Fixed** | Selectbox "Algarve Garantia · net +€17.49" |
| UX-R-09 cell wrapping | **Fixed** | 4-column grid, "Not collected by you" |
| UX-R-10 breakdown wrap | **Fixed** | Two lines, +€1,276.88 / −€187.92 |
| UX-R-11 unvalidated estimate | Open (user) | Footnote unchanged; needs a broker data point |
| UX-R-12 email nits | **Fixed** | Broker in subject, no "0,00 € a vosso favor", "Dear Sir or Madam" |
| UX-R-13 icon ligatures | Open (framework) | "upload Upload", "keyboard_arrow_right …" in accessible names |
| UX-R-14 receipts error next step | **Fixed** | r3/1280_12_all_broken.png |

PT insurer email: re-read for all 5 insurers. **No glaring errors.**

## New findings

| # | Sev | Dimension | Finding | Evidence | Exact fix |
|---|---|---|---|---|---|
| UX-R3-01 | **high** | Trust, demo | **The grid selection and detail card disagree.** Tick row 6 (Norte Mútua · Wrong rate) in the grid, then choose issue 1 in the picker: the card shows "Missing commission · Atlântica Seguros +€468.80" while row 6 stays ticked and highlighted. Same class of bug as UX-R-01, visible on stage. | r3/1280_16_picker_vs_grid.png; app/streamlit_app.py:539-564 | Re-key the grid whenever the picker changes the selection: `key=f"grid_{fkey}_{st.session_state.get('sel_src_nonce',0)}"`, and bump `sel_src_nonce` when `picked != cur_from_grid`. The grid then remounts with no stale tick. Simpler: drop row-selection on the grid and make the picker the only selector, but then UX-R3-02 applies. Add an AppTest/Playwright check: tick a row → change the picker → the ticked row must equal the card or be none. |
| UX-R3-02 | med | Demo, clarity | **Clicking a cell does nothing.** Only the tiny checkbox column selects a row. Clicking "Not collected by you" just outlines that cell, and the card does not change (r3/1280_05_click_row4.png). A presenter will click the row text. | r3/1280_05_click_row4.png | Tell the user how it works: legend "Tick a row (☐) or use the picker to see its evidence". Better: replace the canvas grid with the round-2 HTML table, where each row is a `<button>`/link that sets `?issue=<id>` (then `st.query_params`), so the whole row is clickable and keyboard-native. |
| UX-R3-03 | med | Polish | **The default Streamlit data grid breaks the bespoke look.** It uses smaller 14 px type (the rest is 17 px), amounts in plain grey without the green/red signed style used everywhere else, a hover toolbar (eye/download/search/fullscreen) floating over the legend, an empty trailing row (height formula +40), and a checkbox column. Next to the polished cards it reads "Streamlit default" again. | r3/1280_04_issues_view.png, 1280_02_after_demo.png | Either (a) go back to the styled HTML `<table>` (round 2 looked better) with row buttons as in UX-R3-02, or (b) keep the grid but: `height=35*(len(df)+1)+3`; hide the toolbar `[data-testid="stElementToolbar"]{display:none}`; pass a Styler `.map(lambda v: "color:#0B3D2E;font-weight:700" if v>0 else "color:#9A3412;font-weight:700", subset=[col_delta])`; set `.set_properties(**{"font-size":"16px"})`. |
| UX-R3-04 | low | Polish | **The picker label is truncated** at 1280: "1. Atlântica Seguros · Missing commission · +€468.8(". The amount is cut. | r3/1280_02_after_demo.png | Put the amount first, "1 · +€468.80 · Atlântica · Missing commission", or drop the type from the label (it is in the card title). |
| UX-R3-05 | low | Polish | **Evidence chips wrap mid-token** in the narrow card ("…csv row / 45"). They are green monospace code style, which looks developer-ish. | r3/1280_05_click_row4.png | Render evidence as plain list items: file name in `<b>`, location as normal text ("recibos_cobrados_2026-10.csv — row 45"), `overflow-wrap:anywhere` only on file names. |
| UX-R3-06 | low | Polish | **"Copy email" uses a different font/size** (system-ui, larger) than "Open in email app" / "Download (.txt)". | r3/1280_08_insurer_email.png | `.cc-copy{font:600 1rem "Source Sans Pro","Source Sans 3",sans-serif; height:2.6rem; padding:0 1rem}`, i.e. the same tokens as `.stButton button`. |
| UX-R3-07 | low | A11y | **The grid adds ~9 Tab stops** (4 toolbar buttons, several CANVAS stops, a DIV). Arrow + Space in the grid did not change the card in my test. A screen-reader table alternative exists (sr-only) and the picker works by keyboard and keeps focus after selection. | Keyboard walk steps 4-12 | Hiding the toolbar (UX-R3-03) removes 4 stops. Option (a) in UX-R3-03 removes the rest. |
| UX-R3-08 | low | A11y | **The landing hero heading exposes a "Link to heading" Tab stop** (stop #4, before the demo button). The demo button is now stop 5 (was 4). | Keyboard walk, landing | `st.markdown("## …")` with `anchor=False`, or render the hero H2 in HTML. |
| UX-R3-09 | low | Polish | **Mobile 390 px: the grid shows Insurer + Type only**, with the € column off-screen. | r3/390_03_tall.png | On narrow screens put "In your favour" as the 2nd column. Not a demo target. |

## What gets the failing dimensions to ≥ 8.5

| Dimension | Now | Exact changes |
|---|---|---|
| Trust | 8.0 | UX-R3-01 (grid re-key or single selector) **must** ship; that alone gets to 8.5. UX-R-11 (one broker data point for 1.5 min/line) → 9. |
| Visual polish | 8.0 | UX-R3-03 (HTML table back, or grid styled: toolbar hidden, 16 px, coloured signed amounts, no blank row) + UX-R3-04 + UX-R3-06 → 8.5. Add UX-R3-05 → 9. About 1 hour of CSS/layout. |

Demo readiness (8.5) and accessibility (8.5) pass. Both rise to 9 with UX-R3-02/UX-R3-03 option (a) (clickable HTML rows, fewer Tab stops) and UX-R3-08.

## Blockers before Monday
1. **UX-R3-01**: grid tick and detail card can show different issues.
2. **UX-R3-03 / UX-R3-02**: the default-looking grid, where clicking the row text does nothing. One fix (styled HTML table with clickable rows) solves both and lifts polish, demo and a11y.
3. **User actions**: deploy and verify `?demo=1` at 1280x720 on the pitch laptop (UX-R-02); a broker data point for the estimate (UX-R-11).
