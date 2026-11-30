# Right Account: UX/UI final check, round 5

Auditor: ux-auditor, 2026-11-26. Tree: HEAD 0df2bfd (UX fixes 2e70dfe + test fix 62b3dea; backend 9103166).
Run: `RUN_MODE=embedded` Streamlit, system Chrome via Playwright at 1280x720, 1920x1080 (and 390x844 for the mobile fix). Keyboard-only walk of the demo flow. `pitch/tools/a11y_probe.py` (output in /tmp/ux_probe5). Screenshots: `audits/screens/r5/`.

Measured: load 1.8 s. Demo click to headline 3.1 s. `?demo=1` 3.1 s. Demo button is Tab stop 4. Headline y=136 (66 px). axe-core: results **0 violations**; landing 1 minor (Streamlit uploader, framework). Lowest text contrast 6.54:1. 0 iframes.

## Scores (bar: ≥ 8.5 = in front of FRANK's founders as-is)

| Dimension | R1 | R2 | R3 | R4 | **R5** | Pass? |
|---|---|---|---|---|---|---|
| Clarity | 6 | 8.5 | 9.0 | 9.0 | **9.0** | yes |
| Trust | 7 | 8.0 | 8.0 | 9.0 | **9.0** | yes |
| Visual polish | 5 | 7.5 | 8.0 | 8.0 | **8.5** | yes |
| Demo readiness | 6 | 7.5 | 8.5 | 9.0 | **9.0** | yes |
| Accessibility | 6 | 8.0 | 8.5 | 8.0 | **8.5** | yes |

**Every dimension meets the bar. No blockers.**

## Verification

| ID | Status | Evidence |
|---|---|---|
| UX-R4-01 column alignment | **Fixed** | Measured left/right edges of every row's cells. 1920: Insurer x=507, Type x=668, amount right edge x=942, Severity x=952, the same for all 15 rows and equal to the header spans. 1280: one x per column as well. "Wrong amount" no longer truncates (r5/1920_03_issues.png, r5/1280_03_issues.png) |
| UX-R4-02 focus after Enter | **Fixed** | Tab to row 3 → Enter → `activeElement` = "▶ 3 Lusitânia Proteção … (selected)" with the 3 px ring. Tab Tab Enter → row 5 keeps focus. Shift+Tab Enter → row 4 keeps focus, card "4. Not collected by you · Norte Mútua" (r5/1280_06_kbd_shifttab.png) |
| UX-R4-03 selected state in the name | **Fixed** | Name "▶ 4 Norte Mútua Not collected by you −€69.78 ▲ High (selected)"; "(selected)" is visually hidden |
| UX-R4-04 copy button font | **Partly fixed** | Size now matches (17 px), but the family is `"Source Sans 3","Source Sans Pro"`, which the app doesn't load (the app uses `"Source Sans"`). It still renders in the fallback sans (r5/1280_07_email.png). See UX-R5-01 |
| UX-R4-05 / UX-R3-09 mobile | **Fixed** | 390 px: #, Insurer, In your favour columns; amounts fully visible (r5/390_03_issues.png) |

Regression pass: OK. Row click 7 → card "7. Wrong amount · Lusitânia Proteção". Picker → 1 → ▶ on row 1. Filter "Insurer's favour" → card row 1 Norte. Back to "Everything" → same issue kept. PT switch → same issue ("4. Apólice sem recibo cobrado · Norte Mútua"). Copy via keyboard → "Copied ✓". Headline, before/after card and insurer card unchanged.

## Remaining (low, non-blocking)

| # | Sev | Finding | Fix |
|---|---|---|---|
| UX-R5-01 | low | "Copy email" uses a fallback font: `font-family` names "Source Sans 3/Pro", which isn't loaded; the app's family is "Source Sans". | In `copy_button` set `font-family:"Source Sans",sans-serif` (copy the computed family of `.stDownloadButton button`). |
| UX-R5-02 | low | The detail title has `aria-live="polite"`, but it is re-created on every rerun. Some screen readers only announce changes inside a region that persists. Untested without a screen reader; focus staying on the selected row already conveys the change. | Optional: keep a persistent live region (one `st.empty()` created once). |
| UX-R-13 | low | Framework icon ligatures in accessible names ("keyboard_arrow_right", "upload Upload"). | Framework (B-08). Check fonts offline on the pitch laptop. |

User actions (not scored): deploy and open `?demo=1` at 1280x720 on the pitch laptop; one broker data point for the 1.5 min/line estimate.
