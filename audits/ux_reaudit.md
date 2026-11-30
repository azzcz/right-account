# Right Account: UX/UI re-audit (after the fix round)

Auditor: ux-auditor, 2026-11-26. Tree: HEAD 47605eb (fix commits 517efc7, 0084bac, fae2184, 3ece9ef, 6c4c1a3).
Run as the live link runs: `RUN_MODE=embedded` Streamlit (no API), headless, system Chrome via Playwright.
Viewports: 1280x720, 1920x1080, 390x844, plus tall captures. Flows: landing, demo, filters, detail picker, every insurer, PT/EN switch, keyboard walk, broken file + valid file, all-broken files, no files, `?demo=1`.
Also re-ran `pitch/tools/a11y_probe.py` (output in /tmp/ux_probe) and read `audits/demo_a11y_recommendations.md`.
Screenshots: `audits/screens/re/`.

Measured: cold load 1.7 s. Demo click to headline 2.8 s (probe). `?demo=1` to headline 2.8 s. At 1280x720 the headline is at y=136 (66 px, one line) and the before/after card ends at y=316. Demo button is 4 Tab presses from load. axe-core: results page 0 violations; landing 1 minor (Streamlit uploader, framework). Lowest measured text contrast is 6.54:1.

## Scores (bar: ≥ 8.5 = put in front of FRANK's founders as-is)

| Dimension | Before | Now | Pass? |
|---|---|---|---|
| Clarity | 6 | **8.5** | yes, just |
| Trust | 7 | **8.0** | no: the detail picker can show one issue's label over another issue's details (UX-R-01) |
| Visual polish | 5 | **7.5** | no: the results hero is excellent; the landing, insurer panel and email action row are not |
| Demo readiness | 6 | **7.5** | no: there is still no deployed live link (B-06), and the detail is about 1,000 px below the fold |
| Accessibility | 6 | **8.0** | no: the keyboard focus loops IFRAME→BODY four times at the end of the page |

PT-PT is no longer scored. The insurer email was checked in full for all 5 insurers: **no glaring PT errors**. It reads like a broker wrote it ("recibos por nós cobrados", "Solicitamos a V. Exas. a confirmação", "nota de regularização"). Two nits are below (UX-R-12).

## Old findings: verification

| ID | Status | Evidence |
|---|---|---|
| UX-01 headline above the fold | **Fixed** | re/1280_02_after_demo.png: headline at y=136, before/after card and 2 table rows visible |
| UX-02 insurer-facing email | **Fixed** | All 5 PT drafts reviewed. No broker notes; reference not repeated |
| UX-03 "Servidor indisponível" banner | **Fixed** (embedded) | No banner in RUN_MODE=embedded |
| UX-04 net headline | **Fixed** | "€1,088.96 to settle in your favour" + "€1,276.88 missing… · €187.92 overpaid" |
| UX-05 number formats | **Fixed** | EN "€1,088.96" / PT "1.088,96 €" everywhere incl. table, "~5,4 h", "1 insurer" singular (re/1280_10_broken_upload.png) |
| UX-06 before/after | **Fixed** | "~5.4 h → ~12 min" card with visible estimate footnote |
| UX-07 what to do | **Fixed** | "What to do:" line in the detail panel |
| UX-08 table + duplicate expanders | **Fixed, with a regression**: see UX-R-01 (picker label goes stale) and UX-R-03 (detail far below the table) |
| UX-09 email twice / copy | **Fixed** | One text area + Copy / Open in email app / Download. Edits keyed without lang |
| UX-10 theme | **Fixed** | Green theme, no red |
| UX-11 filters | **Fixed** | Selectboxes "All" + Show radio. Filters work (re/1280_04, _05) |
| UX-12 uploader / toolbar | **Fixed** | "10MB per file", no Deploy button. PT mode shows "Escolher ficheiros" |
| UX-13 contrast / size | **Fixed** | Minimum 6.54:1, body 17 px |
| UX-14 sign legend | **Fixed** | Column "In your favour" + legend line; red/green plus sign, never colour alone |
| UX-15 cold start / `?demo=1` | **Partly fixed** | `?demo=1` works (2.8 s). **Not deployed** (B-06 open), so the live link, cold start and Cloud overlays are unverified |
| UX-16 exception names | **Fixed** | "the file looks damaged or is not a PDF, Excel or CSV statement. Open it and export it again." |
| UX-19 icon ligature | Open (framework) | "keyboard_arrow_right" still in the accessible name of expander summaries; Material font loads online |
| UX-20 New check | **Fixed** | Top-right "New check" |

## New findings

| # | Sev | Dimension | Finding | Evidence | Exact fix |
|---|---|---|---|---|---|
| UX-R-01 | **high** | Trust, demo | **The detail picker label goes stale after a filter change.** With "Insurer's favour" selected, the picker still reads "1. Atlântica Seguros · Missing commission · AT-0222885 · +€468.80", while the panel below shows "Policy without collected receipt · Norte Mútua · NM8725756 · −€69.78". On stage this looks like the tool contradicting itself. | re/1280_05_filter_neg.png; app/streamlit_app.py:430-435 | Give the picker a key that changes with the row set: `key=f"pick_{lang}_{sel_ins}_{sel_type}_{sel_dir}"`, or `options=[id(d) for d in rows]` with the discrepancy id as value (`rows[i].id`). Add an AppTest: set filter → assert the picker's displayed value equals the panel's title. |
| UX-R-02 | **high** | Demo | **There is no live link yet** (B-06). Everything above is local. Streamlit Community Cloud adds its own chrome (bottom-right "Manage app"/profile badge), sleeps after inactivity, and loads fonts from the CDN. None of this is verified. | memory/status.md (15:10, "Next: actually deploy"); DEPLOY.md | Deploy today. Then re-run `a11y_probe.py https://<app>.streamlit.app` and open `?demo=1` at 1280x720 on the pitch laptop. Pin the URL in the runbook. Wake it 5 min before the pitch. Keep `make app-embedded` + the video as fallbacks. |
| UX-R-03 | med | Demo, clarity | **The detail sits about 1,000 px below the fold.** The 15-row table is 918 px tall, so "Show details and evidence" starts at y≈1,480 at 1280x720. To show evidence, the presenter must scroll two screens and then use a dropdown. Clicking a table row does nothing, although rows look clickable. | re/1280_03_tall.png; app/streamlit_app.py:428-444 | Put the detail panel **beside** the table at ≥1200 px (`st.columns([1.6, 1])`, table left with 5 columns: #, Insurer, Type, In your favour, Severity; detail right, sticky via `position:sticky; top:1rem`). Or move the picker **above** the table and default it to row 1, so the €468.80 evidence is visible on the second screen. For the demo, cap the table at 8 rows with "Show all 15". |
| UX-R-04 | med | A11y | **Keyboard focus loops at the end of the page.** After "Upload other files", Tab alternates IFRAME → BODY four times (8 extra presses) before wrapping. The cause is the invisible 1 px `set_doc_lang` iframe(s) and the copy-button iframe. This breaks WCAG 2.4.3 focus order and is confusing for screen readers. | Keyboard walk (results), steps 16-24; app/streamlit_app.py:582-585 | Hide the lang iframe so it can't take focus but still runs: `[data-testid="stIFrame"]:has(iframe[height="1"]){position:absolute;width:0;height:0;overflow:hidden;visibility:hidden}` (`visibility:hidden` removes it from the tab order and the script still executes). Or set the lang once: `st.html("<script>…</script>", unsafe_allow_javascript=True)` if available in 1.67. Re-run the probe: no IFRAME/BODY pairs. |
| UX-R-05 | med | Polish | **The email action row is misaligned.** "Copy email" (iframe) sits lower and further left, with different padding, than "Open in email app" and "Download (.txt)". These two are centred in wide columns, so the three buttons float apart. | re/1280_03_tall.png (crop at y≈2,880) | One row, left-aligned, same height: `b1,b2,b3,_ = st.columns([1,1.2,1,2], gap="small")`. In the iframe set `body{margin:0}` and `height:2.6rem; font:600 1rem`. Make Copy the only primary; the other two secondary. |
| UX-R-06 | med | Polish | **The landing still looks like a form, not a product.** The tagline and hero say the same thing twice ("Check insurer commission statements in seconds…" / "Check every insurer commission statement… in seconds"). The demo button is mid-size, left-aligned, with a tiny "▶". There are two green primary buttons (demo + "Check commissions"). A blue info box repeats "or try the demo". White space under the statements uploader. This is the first frame of the video. | re/1280_01_landing.png; app/streamlit_app.py:626-635, 568 | Hero card (`.cc-box` style): H2 "Find the commissions insurers owe you", one sentence "Drop this month's statements and your receipts export; get the amount to claim, the evidence and the email to send.", demo button `min-height:3.2rem; font-size:1.1rem; padding:0 1.6rem`, and the line "No setup · fictional data · 3 seconds". Make "Check commissions" secondary until both required files are present. Remove the `st.info` need_files box on the landing (keep it only after a failed click). Delete the duplicate tagline under the logo or shorten it to "Commission reconciliation for insurance brokers". |
| UX-R-07 | med | Clarity | **The insurer panel confuses "To invoice €1,880.37" with "Net €17.49".** Why invoice €1,880 while claiming €17? The answer is only in a "?" tooltip. Metrics use default `st.metric` styling (smaller, flat), unlike the hero. | re/1280_03_tall.png (By insurer) | Visible line under the metrics: "Invoice the statement total (€1,880.37) as usual. Claim the €17.49 difference with the email below." Rename the metric "Net (to settle in your favour)" to "Net to claim". Style the metric row as a light `.cc-ba`-like card with 1.6 rem values. |
| UX-R-08 | low | Polish | **The insurer selector wraps.** At 1280 the 5th insurer ("Tejo Vida & Não Vida · +€436.78") drops to a second line. | re/1280_03_tall.png | `st.segmented_control` (wraps as pills, looks deliberate) or `st.selectbox` "Insurer" with the net in the option label. |
| UX-R-09 | low | Polish | **Table cells wrap.** "Tejo Vida & Não Vida" and "Policy without collected receipt" wrap onto two lines, giving uneven row heights. The client column takes width but adds little in the demo. | re/1920_02_after_demo.png | `td{white-space:nowrap}` for Insurer and Type. Move Client to the detail panel. Shorten the label "Policy without collected receipt" to "Not collected by you" (EN UI only). |
| UX-R-10 | low | Polish | **The headline breakdown wraps mid-phrase** ("· €187.92 / overpaid by insurers"). | re/1280_02_after_demo.png | Two deliberate lines: `<div>+€1,276.88 missing or underpaid</div><div>−€187.92 overpaid by insurers</div>`. |
| UX-R-11 | low | Trust | **The before/after footnote says "estimate — to be validated with brokers".** This is honest, but it invites "so you haven't validated it?". | re/1280_02_after_demo.png | Before Monday, ask at least one real broker/agency how long October's reconciliation took, then replace the line with "1.5 min/line: from N brokers interviewed (Nov 2026)". If not possible, keep the current line. Do not hide it. |
| UX-R-12 | low | Trust (email) | PT email nits: "0,00 € a vosso favor" appears when nothing is in the insurer's favour (Atlântica). The subject has no broker identifier. The EN preview opens "Dear Sirs". | core/report.py (email_draft_pt/en) | Drop the "a vosso favor" clause when 0. Subject: "Divergências no extrato de comissões de outubro de 2026 — Mediadora Silva & Filhos, Lda". EN: "Dear Sir or Madam". |
| UX-R-13 | low | A11y | The expander "keyboard_arrow_right" ligature is in accessible names. Upload buttons are named "upload Upload" (icon ligature). | Probe kbd sequence | Framework-level (B-08). Verify fonts offline on the pitch laptop. |
| UX-R-14 | low | Clarity | The error for an unreadable receipts file is technically accurate but gives no next step: "required columns not found (insurer, policy, receipt, commercial premium)". | re/1280_11_all_broken.png | Append: "Export the 'recibos cobrados' list from your management system as CSV/Excel with these columns, or try the demo." |

What is now genuinely strong: the results frame at 1280x720 and 1920x1080 (net amount, honest breakdown, before/after, first table rows all in one shot); evidence with file + sheet/page + row, verified against the raw files; the "What to do" line; per-file isolation with clear warnings; the PT-PT insurer email with an English preview labelled "not sent"; the focus ring; contrast; the `?demo=1` deep link.

## What gets each failing dimension to ≥ 8.5

| Dimension | Now | Changes required (in order) |
|---|---|---|
| Trust | 8.0 | UX-R-01 (picker key) **must** ship. Then UX-R-12 email nits. UX-R-11 if a broker can be asked. Optional +0.5: show the raw source row in the detail panel ("What the file says: `Saúde;AG988773;81290659;…;9,65`"); founders trust what they can see. |
| Visual polish | 7.5 | UX-R-06 landing hero (biggest gain: first video frame), UX-R-05 button row, UX-R-07 insurer metric card + line, UX-R-08 segmented insurer selector, UX-R-09 nowrap / drop Client column, UX-R-10 two-line breakdown. All CSS/layout; ~1-2 h. |
| Demo readiness | 7.5 | UX-R-02 deploy + verify on the pitch laptop at 1280x720 with `?demo=1` (blocker). UX-R-03 detail beside or above the table. UX-R-01. Re-record the screenshots/video after. |
| Accessibility | 8.0 | UX-R-04 (hide the lang iframe from the tab order) and re-run the probe; that alone gets to 8.5. Then UX-R-13 offline font check. |
| Clarity | 8.5 | Holds. UX-R-07 and UX-R-14 would make it 9. |

## Blockers before Monday

1. **UX-R-01**: stale detail-picker label (trust bug, visible on stage).
2. **UX-R-02**: no deployed live link; the Cloud behaviour is unverified.
3. **UX-R-03**: the evidence panel is two screens below the headline.
4. **UX-R-04**: keyboard focus loop at the end of the page.
5. **UX-R-06 / UX-R-05**: the landing and email action row are not "ace" yet.
