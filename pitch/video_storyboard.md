# Right Account — video storyboard (≤ 3:00 screen recording)

Format: 1920x1080, 30 fps, browser in a clean Chrome profile (no bookmarks bar, no extensions, 110% zoom), app in EN, `RUN_MODE=embedded`. Record screen and narration separately (OBS or QuickTime + external mic), then cut. Captions burned in (accessibility; jury may watch muted). Target 2:45 to leave margin.

Numbers in narration follow `pitch_script.md`: **[VALIDATE]** items must be confirmed or replaced with the fallback wording before the final export. Record the [VALIDATE] lines as separate takes so they can be swapped without re-recording everything.

Pre-recording: P0 items of `audits/demo_a11y_recommendations.md` shipped (EN default, PT email + EN preview, filter fix, uploader text). Mouse cursor highlighting on; move the mouse slowly; pause 1 s after every click.

| # | Time | Shot (screen) | Action | Narration (EN) | On-screen caption / overlay |
|---|---|---|---|---|---|
| 1 | 0:00-0:12 | Title card: "Right Account" on #0B3D2E, subtitle "Commission reconciliation for insurance brokers" | — | "Every month, a Portuguese insurance broker gets a commission statement from every insurer they work with — each in its own format." | — |
| 2 | 0:12-0:25 | Split screen: 3 raw files opened (Atlântica PDF, Norte Mútua XLSX with merged headers, Algarve CSV) + the receipts CSV in Excel | Slow pan | "PDFs, Excel files with merged headers, semicolon CSVs. The broker checks every line against the receipts they collected — by hand, in Excel." | "Fictional insurers & clients — synthetic data" |
| 3 | 0:25-0:32 | App landing page | Hover the demo button | "Right Account does that check for them." | — |
| 4 | 0:32-0:40 | Same | Click "Run the October demo" | "Five insurers, five layouts, 216 collected receipts." | — |
| 5 | 0:40-0:58 | Headline + before/after card (zoom-in 120% in post on the card) | Pause | "In under a second: €1,088.96 net in the broker's favour. €1,276.88 missing or underpaid, and €187.92 the insurers overpaid — shown honestly, both ways." | Highlight box around the amount |
| 6 | 0:58-1:10 | Before/after card | — | "By hand, about [VALIDATE] five and a half hours. With Right Account, about [VALIDATE] twelve minutes of review." | Footnote visible: "estimates, to be validated with brokers" |
| 7 | 1:10-1:30 | Issues table (row 1 Atlântica +€468.80) → scroll to the detail panel (issue #1 preselected) | Scroll | "Every issue says what's wrong, what to do, and where the evidence is: this receipt, row 45 of the receipts export, has no line in the insurer's statement." | Arrow to "Evidence" |
| 8 | 1:30-1:40 | Fuzzy-match expander opened | Click | "And it doesn't cry wolf: policies written differently are matched, not flagged." | — |
| 9 | 1:40-1:55 | Filter "In the insurer's favour" | Click radio | "It also shows where the insurer overpaid — a duplicate line, a policy with no collected receipt — so the broker can be fair before being paid." | — |
| 10 | 1:55-2:15 | By insurer → Algarve Garantia tab → PT email + EN preview | Click tab, scroll slowly | "For each insurer: the amount to invoice and a draft email — in Portuguese for the insurer, previewed in English for you. Nothing is sent without the broker's approval." | "Draft only — broker approves" |
| 11 | 2:15-2:22 | Copy email → "Copied ✓"; Download issues CSV | Click | "One click to copy it, or export the issues to Excel." | — |
| 12 | 2:22-2:40 | Terminal: `make eval` output (RESULT: PASS table) | Static | "Accuracy: on our synthetic month it finds all 15 seeded errors, with zero false alarms, totals exact to the cent. The money logic is deterministic code, not a language model." | "Synthetic test set · 15 seeded errors · 5 look-alike cases" |
| 13 | 2:40-2:52 | Architecture card (core → API → app; "reads receipts export from Libax / Gemese / …") | Static | "It's a pure Python core behind an API — ready to sit inside FRANK as a finance module, reading the broker's management-system export." | "Integration = future work" |
| 14 | 2:52-3:00 | End card: "Next: one broker, one real month." + live link URL | — | "Next step: one real broker, one real month. Right Account — every commission, accounted for." | URL in 48 px |

## Accessibility of the video

- Burned-in captions (white #FFFFFF on 80% #111827 band, ≥ 36 px at 1080p), plus an `.srt` file uploaded with the video.
- No information conveyed only by colour or only by audio: every spoken number is on screen.
- No flashing; transitions ≤ 300 ms cross-fades.

## Export checklist

- [ ] All [VALIDATE] narration lines confirmed or swapped for the fallback take
- [ ] Duration ≤ 3:00 (target 2:45)
- [ ] Captions checked against narration
- [ ] "Fictional insurers & clients — synthetic data" visible in shot 2 and in the app footer
- [ ] File copied to the presenting laptop desktop (offline fallback) and uploaded unlisted
