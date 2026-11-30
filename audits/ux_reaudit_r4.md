# Right Account: UX/UI re-audit, round 4

Auditor: ux-auditor, 2026-11-26. Tree: HEAD 4bb713c (UX fixes 0160ee1 + 4bb713c; backend 007e814).
Run: `RUN_MODE=embedded` Streamlit, system Chrome via Playwright at 1280x720, 1920x1080 and 390x844, plus tall captures. Keyboard-only walk of landing → demo → issue rows → detail → email actions. `pitch/tools/a11y_probe.py` (output in /tmp/ux_probe4). Screenshots: `audits/screens/r4/`.
Deployment and the broker-validated 1.5 min/line estimate are user action items, not scored.

Measured: load 1.9 s. Demo click to headline 3.1 s. `?demo=1` 2.8 s. Demo button is Tab stop 4. axe-core: results page **0 violations**; landing 1 minor (Streamlit uploader). Lowest text contrast 6.54:1. 0 iframes. `<html lang>` follows the UI. Headline at y=136 (66 px). Issue table and detail card start at y≈540 at 1280x720.

## Scores (bar: ≥ 8.5 = in front of FRANK's founders as-is)

| Dimension | R1 | R2 | R3 | **R4** | Pass? |
|---|---|---|---|---|---|
| Clarity | 6 | 8.5 | 9.0 | **9.0** | yes |
| Trust | 7 | 8.0 | 8.0 | **9.0** | yes |
| Visual polish | 5 | 7.5 | 8.0 | **8.0** | no: the columns in the issues table don't line up (UX-R4-01) |
| Demo readiness | 6 | 7.5 | 8.5 | **9.0** | yes |
| Accessibility | 6 | 8.0 | 8.5 | **8.0** | no: pressing Enter on an issue row drops keyboard focus to `<body>` (UX-R4-02) |

Accessibility dropped from 8.5 because the main interaction is now a row button, and it loses focus each time it is used. In round 3 the picker kept focus. Both failing items are small CSS/keying fixes (about 30 minutes total).

## Verification of round-3 items

| ID | Status | Evidence |
|---|---|---|
| UX-R3-01 selection sync | **Fixed, both ways** | Row click 6 → card "6. Wrong rate · Norte Mútua", picker "6 · +€57.75 · Norte Mútua", ▶ on row 6. Picker → 2 → card, picker and ▶ all on row 2. Filter "Insurer's favour" → all three on row 1 (Norte −€69.78). Click row 4 → synced. Back to "Everything" → stays on the same issue (now #12). Switch to PT → same issue. (r4/1280_05, _06, _07, _08) |
| UX-R3-02 clickable rows | **Fixed** | Clicking anywhere on a row selects it. Each row is one button. Tab + Enter works |
| UX-R3-03 styled table | **Fixed** (alignment defect, see UX-R4-01) | Header row, 17 px text, large bold green/red signed amounts, selected-row bar, no toolbar, no blank row (r4/1280_02, 1920_02) |
| UX-R3-04 picker label | **Fixed** | "1 · +€468.80 · Atlântica Seguros" fits |
| UX-R3-05 evidence list | **Fixed** | "Statement: **norte_mutua_extrato_2026-10.xlsx** — sheet 'Extrato Mediador' row 10" |
| UX-R3-06 copy button font | **Not fixed** | "Copy email" still renders in a different, larger sans (r4/1280_09_email.png) |
| UX-R3-07 grid tab stops | **Fixed** | No grid; 15 row buttons, each a meaningful stop |
| UX-R3-08 hero heading anchor | **Fixed** | Landing Tab order: skip link, main, language, demo |
| UX-R3-09 mobile € column | **Open** | At 390 px the rows show #, Insurer, Type; amount and severity are clipped (r4/390_03_tall.png). Builder note says the amount stays visible; it doesn't |

PT insurer email (re-read after backend change 007e814): no glaring errors. Atlântica now has "Em resumo, o valor líquido a regularizar a nosso favor é de 514,92 €." (no zero clause).

## New findings

| # | Sev | Dimension | Finding | Evidence | Exact fix |
|---|---|---|---|---|---|
| UX-R4-01 | med | Polish | **The table columns are ragged.** Rows whose Type is truncated ("Wrong commission a…", rows 7 and 9) start Insurer at x≈497, while all other rows start at x≈510; amounts and severity shift too. The header aligns with the truncated rows, not the majority. The cause: the label `<p>` grid only spans the full button width when content overflows; otherwise the button centres a narrower grid. | r4/1920_02_after_demo.png (rows 7, 9 vs others); r4/1280_05_click_row6.png | `[class*="st-key-irow_"] button > div, [class*="st-key-irow_"] button [data-testid="stMarkdownContainer"] {width:100% !important;}` and `[class*="st-key-irow_"] button p {justify-items:start;}`. Use the same `padding-left` for `.cc-thead` and rows (both `.8rem`; check the 5 px selected-row bar doesn't shift content: use `box-shadow` only, as now). Shorten the EN label "Wrong commission amount" to "Wrong amount" (PT "Valor errado") so nothing truncates at 1280. Check: every row's Insurer cell has the same x in Playwright. |
| UX-R4-02 | med | A11y | **Keyboard focus is lost after selecting a row.** Tab to row 3 → Enter → `document.activeElement` is `BODY`, so the focus ring disappears. The next Tab happens to land back on row 3, but screen readers announce nothing and sighted keyboard users lose their place (WCAG 2.4.3 / 2.4.7). The cause: the row container key encodes the selection (`irow_{sign}_{'sel'/'x'}_{n}`), so the selected and previously-selected rows remount. | Keyboard walk: kbd_row3 → BODY; app/streamlit_app.py:594 | Keep the container key stable: `key=f"irow_{sign}_{n}"`. Style the selected row via the button type instead: `[class*="st-key-irow_"] [data-testid="stBaseButton-primary"]{background:var(--brand05)!important;box-shadow:inset 5px 0 0 var(--brand7)!important}`. Verify with Playwright: after Enter, `activeElement` is the same row button. Also announce the change: add `aria-live="polite"` to the detail title div. |
| UX-R4-03 | low | A11y | **Selected state is only the "▶" glyph,** which replaces the row number. A screen reader hears "black right-pointing pointer Atlântica Seguros…" and loses "1". There is no `aria-pressed`/"selected" in the name. | Keyboard walk names | Keep the number and add a word: marker `f"▶ {n}"`, plus `"(selected)"` / `"(selecionada)"` appended as the last cell for the selected row (CSS can visually shrink it). |
| UX-R4-04 | low | Polish | **"Copy email" font still differs** (UX-R3-06 not fixed): larger, different family than "Open in email app" / "Download (.txt)". `st.html` content doesn't inherit the app font stack. | r4/1280_09_email.png | Inline style on the button: `font-family:"Source Sans 3","Source Sans Pro",sans-serif;font-size:1rem;font-weight:600;line-height:1;height:2.6rem;padding:0 1rem`. Or load the same `@font-face` in the snippet. |
| UX-R4-05 | low | Polish | **Mobile 390 px clips the amount and severity columns** (UX-R3-09), and the hint says "evidence on the right" while on mobile it is below. | r4/390_03_tall.png | `@media (max-width:640px){ .cc-thead, [class*="st-key-irow_"] button p {grid-template-columns:1.6rem 1fr 5.8rem} }` and hide Type/Severity there (Type is in the card). Hint: "…see its evidence (right, or below on small screens)". |

## What gets the failing dimensions to ≥ 8.5

| Dimension | Now | Exact changes |
|---|---|---|
| Visual polish | 8.0 | UX-R4-01 (full-width label grid + "Wrong amount") → 8.5. UX-R4-04 → 9. UX-R4-05 for the 390 px view. |
| Accessibility | 8.0 | UX-R4-02 (stable row container key, selected style by button type, `aria-live` on the card title) → 8.5. UX-R4-03 → 9. |

## Blockers
None for the demo itself. The flow is correct, synced, fast and trustworthy. To meet "every dimension ≥ 8.5", ship **UX-R4-01** and **UX-R4-02**.
User actions: deploy and check `?demo=1` at 1280x720 on the pitch laptop; one broker data point for 1.5 min/line.
