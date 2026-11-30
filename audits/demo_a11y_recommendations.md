# Right Account: demo-readiness and accessibility recommendations

Author: demo-a11y-advisor, 2026-11-25. Scope: the working tree as of ~14:10 (builder mid-edit, snapshot copied to /tmp so the run was stable), `RUN_MODE=embedded` (the way the live link runs), Streamlit 1.67, system Chrome via Playwright.
Re-run the probe any time: `python pitch/tools/a11y_probe.py http://localhost:8501 /tmp/da_out` (needs `npm i axe-core` in `/tmp/da`, see the script header).

## 0. Re-check of the latest working tree (14:40) — read this first

The builder shipped most of section 2 while this audit was being written. I re-ran the full probe on a fresh snapshot of the working tree (`pitch/screens/da_*` now show this version; `da_1280x720_05_PT.png`, `da_1280x720_06_PT_landing.png` added).

| Item | Status now | Evidence |
|---|---|---|
| P0-01 English default, `?lang=pt` | **Fixed** | Landing EN; `<html lang>` switches to `pt-PT` in PT |
| P0-02 Email PT-PT + English preview | **Fixed** | "Email to the insurer — Portuguese (PT-PT), editable" + "English preview (for you, not sent)" |
| P0-03 Filters after language switch | **Fixed** | PT→EN: labels translated, "Show" radio keeps its selection |
| P0-04 Uploader text | **Fixed** | EN native "Upload"; PT "Escolher ficheiros" via `::after`, no glued text |
| P0-05 Demo-first landing | **Fixed** | "▶ Run the October demo (5 insurers, 216 receipts)" primary; Tab stop #5 (was #12) |
| P0-06 Before/after card | **Fixed** | "~5.4 h → ~12 min", estimate footnote visible |
| P1-01 Headline | **Fixed** | Amount on one line, 66.6 px at 1280, 68 px at 1920 |
| P1-03/04/09/10 Table, keyboard detail, sign legend, EN evidence | **Fixed** | HTML table, 7 columns, sorted by amount, "Show details and evidence for issue" selectbox, "receipt row 45" in EN |
| P1-05 Focus ring + borders | **Fixed** | 3 px solid ring on every control in the Tab walk |
| P1-07 Timer | **Fixed** | "under 1 s to check" |
| P0-07 Deploy + offline fallback | Open (deploy owner) | see `pitch/demo_runbook.md` |

axe-core on the new version: landing — `heading-order` (moderate), `presentation-role-conflict` (minor, Streamlit internal). Results — `heading-order` (moderate) and **`scrollable-region-focusable` (serious)** on the English preview box. Measured text contrast: every pair ≥ 6.5:1 (lowest: white on #0E6B47 buttons and #0E6B47 tab labels, 6.54:1).

**Still open (new IDs in memory/issues.md):**

| ID | Pri | Fix |
|---|---|---|
| DA-13 | P0 (a11y, 2 min) | Add `tabindex="0"` to `<div class='cc-preview' role='region' …>` so keyboard users can scroll it (axe serious, WCAG 2.1.1) |
| DA-14 | P1 | Tab order ends in a loop IFRAME→BODY ×4: copy-button iframes inside **hidden** insurer tabs (width 0) take focus. Render the copy button only for the visible insurer (replace `st.tabs` with an insurer `st.segmented_control`/`selectbox` so only one panel exists), or give hidden iframes `tabindex=-1` |
| DA-15 | P1 | Headings: h1 → h3. Use h2 for "Upload files", "Issues", "By insurer" (`st.header(..., anchor=False)` styled to 1.45 rem) |
| DA-16 | P1 (demo) | At 1280x720 the top band ends at y=411 and the header is 165 px tall because "New check" sits under the language radio; the table header lands at y≈690 with no rows visible. Put "New check" on the same line as the language control and trim the "Language / Idioma" label (`label_visibility="collapsed"` with an `aria-label`) so 2-3 issue rows are in the wow frame |
| DA-17 | P2 | Uploader hint duplicated (dropzone "10MB per file • PDF, XLSX, CSV" and the note under it); Copy email button smaller and styled differently from "Open in email app"/"Download (.txt)" — match 40 px height, 1 rem text |
| DA-18 | P2 | "keyboard_arrow_right" still in expander accessible names (Streamlit); verify icons offline on the demo laptop |

Sections 1-2 below are the original audit of the earlier tree, kept for the record and for the CSS/palette, which still applies.

## 1. What I measured (earlier tree, ~13:45)

| Check | Result | Verdict |
|---|---|---|
| Cold load 1280x720 / 1920x1080 | 1.8 s / 1.7 s | OK |
| Demo click → headline rendered | 2.4-3.6 s wall clock (in-app timer says 0.6-0.8 s; eval pipeline 590 ms) | OK, but the in-app number varies between runs (see P1-07) |
| `?demo=1` deep link → headline | 3.1 s | OK, the safest pitch entry point |
| Headline above the fold at 1280x720 | Yes: headline box y=114-220, before/after box y=97-252 | **UX-01 is fixed** |
| Headline above the fold at 125% zoom (1024x576 CSS px) | Yes (y=114-274) | OK |
| Headline font size | 49 px (2.9 rem at 17 px base) | Legible to ~10 m on a 2 m-wide projected image; aim for 56-64 px (P1-01) |
| Default UI language | **Portuguese** (`st.session_state.get("lang","PT")`) | **Violates the user requirement "English primary"** (P0-01) |
| Email draft shown in EN mode | **The English draft** is put in the editable box, Copy, mailto and .txt | **Violates "insurer email stays PT-PT with an English preview"** (P0-02) |
| Switch PT→EN after a run | Filters keep PT labels ("Todas", "Todos"), the "Show" radio loses its selection (none checked) | Visible bug on stage (P0-03) |
| Landing uploader button | Renders "UploadEscolher ficheiros" (both texts glued); accessible name stays English "Upload" | Visible bug + WCAG 2.5.3 Label in Name (P0-04) |
| Main table at 1280 px | 9 columns overflow sideways; "Gravidade/Severity" cut to "G", "Pago/Paid" truncated at 1920 EN | Scroll hunt (P1-03) |
| axe-core 4.x (wcag2a/aa, 21a/aa, 22aa, best-practice), landing | 1 violation: `presentation-role-conflict` (minor, 3 nodes: Streamlit's own uploader dropzone `role=presentation` + `aria-label`) | Framework issue, not fixable in app code; low |
| axe-core, results page | 0 violations | Good, but axe cannot see inside the canvas grid or the 5 copy-button iframes |
| Measured text contrast (computed styles) | All app text ≥ 6.7:1. Headline #0B3D2E on #F3FAF6 = 11.5:1; body #111827 on white = 17.7:1; primary button white on #0B5D3B = 7.95:1; info alert #244FB4 on #EDF5FF = 6.7:1 | Pass AA (and AAA except the info alert) |
| Non-text contrast (WCAG 1.4.11) | Select/textarea fill #EEF5F1 vs page = **1.11:1**, no visible border; card border #C7DDD1 = 1.43:1; secondary button border rgba(17,24,39,.2) ≈ 1.5:1 | **Fail** for form-field boundaries (P1-05) |
| Keyboard: Tab from load to the demo button | **12 Tab presses** (skip link, main, language radio, heading anchor, 3× help "?", 3× uploader, Run) | Works; Enter runs the demo. Too far for a keyboard user and for a presenter (P1-02) |
| Keyboard: focus indicator | Buttons/links: 3.4 px green ring (good). Select boxes: border goes from grey to 1 px green, barely visible. Text area: no ring | Weak (P1-05) |
| Keyboard: results page | Data grid = 9 consecutive canvas tab stops with no accessible name; the detail panel only follows a mouse row selection | No keyboard/screen-reader path to the evidence (P1-04) |
| Expander accessible names | Start with "keyboard_arrow_right" (icon ligature) | Known Streamlit issue (UX-19); low |
| iframes (copy buttons) | 5 iframes all titled "st.iframe" | Non-descriptive frame title (P2-03) |
| Document language | `<html lang="en">` in both PT and EN modes | Fine once EN is default; PT mode needs `lang="pt-PT"` (WCAG 3.1.1, P1-06) |
| Heading structure | No `<h1>`; brand is a `<p>`; sections are `<h3>` | WCAG 1.3.1/2.4.6 best practice (P1-06) |
| Reflow at 320 px (WCAG 1.4.10) | No horizontal page scroll, but the headline breaks mid-word ("regulariza / r") | P2-01 |

Screenshots: `pitch/screens/` (`da_1280x720_*`, `da_1920x1080_*`, `da_zoom125_after_demo.png`, `da_kbd_*`, `da_reflow_320.png`, `da_1280_tall_results.png`). They double as the offline still-image fallback for the pitch.

## 2. Prioritised changes

P0 = must ship before recording the video (Sat 28 Nov). P1 = before the live pitch. P2 = if time allows.

### P0 — blocks the demo or breaks a stated requirement

**P0-01 English is the default language.** `app/streamlit_app.py:449,457`.
```python
lang = "pt" if st.session_state.get("lang", "EN") == "PT" else "en"
...
st.segmented_control("Language", ["EN", "PT"], default="EN", key="lang", label_visibility="collapsed")
# segmented_control can be deselected (value None): treat None as EN.
```
`segmented_control` reads as a toggle ("EN | PT") rather than two radios that both say a language (UX-22). Also accept `?lang=pt` so the PT view can be deep-linked for a Portuguese audience. Test: AppTest default render contains "to settle in your favour".

**P0-02 The insurer email is always PT-PT, with an English preview beside it.** `app/streamlit_app.py:386-397`. In EN mode:
- Editable text area label: **"Email to the insurer — Portuguese (PT-PT), editable"**, value = `s.email_draft_pt`. Key must NOT contain `lang` (edits survive the language switch; fixes UX-09 remainder): `key=f"email_{res.run_id}_{s.insurer}"`.
- Right column (`st.columns([3, 2])`): **"English preview (for you, not sent)"** rendered as plain text in a bordered container (`st.container(border=True)` + `st.markdown`) from `s.email_draft_en`. Caption under it: "The insurer receives the Portuguese version on the left."
- Copy / Open in email app / Download always use the PT text.
- In PT mode hide the preview column.
This is the strongest "would actually get used" proof in the pitch: a Lisbon broker sends Portuguese to a Portuguese insurer, and the jury can still read it.

**P0-03 Language switch must not corrupt the filters.** `app/streamlit_app.py:327-332`. Either add `lang` to the filter keys (`key=f"f_ins_{lang}"`, `f"f_type_{lang}"`, `f"f_dir_{lang}"`) or clear them in an `on_change` of the language control. Seen: EN page shows "Todas"/"Todos" and a "Show" radio with nothing selected (`pitch/screens/da_1920x1080_03_after_demo_EN.png`). Test: AppTest, run demo, switch language, assert the filter values render "All".

**P0-04 Uploader button text.** The CSS at `app/streamlit_app.py:241-242` sets `font-size:0` on the button, but the inner `<p>Upload</p>` has its own size, so the landing shows "UploadEscolher ficheiros". Fix: only replace the text in PT mode, and hide the right node:
```css
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p {display:none;}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after {content:"Escolher ficheiros"; font-size:1rem;}
```
In EN mode inject nothing: Streamlit's own "Upload" / "Drag and drop files here" is already English, and the "200MB per file" small text is already hidden. Chrome includes `::after` content in the accessible name, so the name then matches the visible label (WCAG 2.5.3).

**P0-05 One click (or zero) to the wow moment, and a demo-first landing.** When there is no result, the landing should lead with the demo, not three uploaders:
- Hero card above the uploaders: H1 "Right Account", subtitle **"Check every insurer commission statement against the receipts you collected, in seconds."**, then two buttons side by side: primary **"▶ Run the October demo (5 insurers, 216 receipts)"** and secondary **"Use my own files ↓"** (anchors to the upload card).
- Put the demo button first in DOM order so it is Tab stop #2 after the skip link (today #12).
- Keep `?demo=1` (works, 3.1 s). Add `?demo=1&lang=en` to the runbook bookmark.

**P0-06 Before/after shown as one honest comparison, readable from the back.** Replace the strikethrough line (strikethrough over digits is hard to read on a projector and reads as "fake") with a two-column comparison card next to the headline:
```
BY HAND (estimate*)            WITH RIGHT ACCOUNT
~5.4 h                         ~12 min
216 lines × 1.5 min            0.7 s to check + ~11 min to review 15 issues
* 1.5 min per line and 0.75 min per issue are estimates to be validated with brokers.
```
Big numbers 40 px/800 weight; "~5.4 h" in neutral #374151, "~12 min" in brand green #0B3D2E; labels 14 px uppercase letter-spaced. The honest "after" is review time, not 0.7 s; the jury's CEO will attack 0.7 s vs 5.4 h, but cannot attack 12 min vs 5.4 h if the per-line estimate is validated. Keep the footnote visible on screen (not a tooltip).

**P0-07 Live link and offline fallback ready.** (Owner: whoever deploys, B-06/UX-15.) Deployed Community Cloud URL in `RUN_MODE=embedded` (no banner), a local `make app` on the presenting laptop, the recorded video file on the laptop desktop, and `pitch/screens/` stills. See `pitch/demo_runbook.md`.

### P1 — before the live pitch

**P1-01 Headline scale and hierarchy for a projector.** At 1280x720 a 49 px headline wraps to two lines ("€1,088.96 to settle in / your favour"). Split the number from the label so the number never wraps:
```html
<div class="cc-kicker">Net amount to settle in your favour · October 2026</div>
<div class="cc-amount">€1,088.96</div>
<div class="cc-break"><b>€1,276.88</b> missing or underpaid · <b>€187.92</b> overpaid by insurers</div>
<div class="cc-meta">15 issues · 216 lines checked · 5 insurers</div>
```
`.cc-amount{font-size:clamp(2.6rem,5.2vw,4rem);font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1}`. At 1280 px this gives ~64 px, one line.

**P1-02 Tab order and skip noise.** Pass `anchor=False` to every `st.subheader`/`st.header` (removes the "Link to heading" tab stops). Put help text in the visible label hint instead of `help=` "?" buttons on the uploaders (3 tab stops saved, and the "?" tooltips are invisible on a projector anyway). Target: demo button ≤ 3 Tab presses from load.

**P1-03 Fit the table on screen; no sideways scroll.** Main table columns: Insurer · Issue · In your favour (€, signed) · Policy · Client · Severity. Move Receipt, Due, Paid into the detail panel (they are already in the explanation). Use `column_config` widths (`"In your favour": st.column_config.NumberColumn(width="small")`). Sort by `abs(delta)` descending so the €468.80 and €460.00 missing commissions are rows 1-2, which is what the demo clicks.

**P1-04 Keyboard and screen-reader path to the detail.** The glide data grid is a canvas: 9 unnamed tab stops, and row selection is mouse-first. Add above the detail panel: `st.selectbox("Show details for", rows, format_func=lambda d: f"{d.insurer} · {labels[d.type]} · {E(d.delta, True)}", key=f"detail_{lang}")`, synced with the grid selection (grid selection wins when present). The detail panel then works by keyboard and is announced. Give the grid an `aria-label` via a preceding visually-hidden text "Issues table, 15 rows; use 'Show details for' to read each one".

**P1-05 Visible focus and field boundaries (WCAG 2.4.7, 1.4.11).**
```css
:root{--cc-focus:#0B3D2E;}
*:focus-visible{outline:3px solid var(--cc-focus)!important;outline-offset:2px!important;box-shadow:0 0 0 2px #fff!important;}
[data-baseweb="select"] > div, [data-baseweb="textarea"], [data-baseweb="input"]{border:1px solid #7A8A82!important;background:#FFFFFF!important;}
[data-baseweb="select"] > div:focus-within, [data-baseweb="textarea"]:focus-within{outline:3px solid var(--cc-focus);outline-offset:2px;}
button[kind="secondary"]{border:1px solid #7A8A82!important;}
.cc-box, .cc-ba, [data-testid="stVerticalBlockBorderWrapper"]{border-color:#7A8A82!important;}
```
#7A8A82 on white = 3.63:1 (≥3:1). Focus ring #0B3D2E on white = 12.2:1, white gap keeps it visible on the green primary button.

**P1-06 Semantics.** One `<h1>` (brand), `<h2>` for "Issues" and "By insurer". In PT mode set the document language: `st.components.v1.html("<script>parent.document.documentElement.lang='pt-PT'</script>", height=0)` (and `'en'` in EN mode). The email textarea in EN mode gets `lang="pt-PT"` the same way (WCAG 3.1.2), optional.

**P1-07 Deterministic on-screen numbers.** Every number on screen is deterministic except the timer (0.6-0.8 s across my runs). For the pitch, show "under 1 second" when < 1 s (`"<1 s"`), and the exact ms only in a tooltip/log. The script then never contradicts the screen.

**P1-08 Email text area legibility.** Currently 14.9 px in a 330 px box. Set `[data-testid="stTextArea"] textarea{font-size:1rem;line-height:1.5;}` and height 380. The email is the second "wow".

**P1-09 Status, not colour.** Signed amounts already carry "+"/"−". Add the words in the table: "In your favour" header plus a small legend line: "+ = the insurer owes you · − = you were overpaid". Severity stays icon + word.

**P1-10 Evidence and warnings are Portuguese in EN mode.** The detail panel in EN shows `Recibo: recibos_cobrados_2026-10.csv linha 45`, `Extrato: sem linha correspondente`, `Taxa acordada: 8%`. Either add `evidence_en` in core (builder) or map in the UI: "Recibo:"→"Receipt:", "Recibos:"→"Receipts:", "Extrato:"→"Statement:", "linha"→"row", "folha"→"sheet", "página"→"page", "sem linha correspondente"→"no matching line", "sem correspondência"→"no match", "Taxa acordada"→"Agreed rate". The jury will read this panel during the demo.

### P2 — polish

- **P2-01** Headline mid-word break at 320 px: `.cc-amount,.cc-headline{overflow-wrap:normal;word-break:normal;hyphens:manual}`; the clamp() in P1-01 also fixes it.
- **P2-02** "Nova conferência / New check" button moves to the top-right next to the language control once a result exists.
- **P2-03** Copy buttons: 5 iframes titled "st.iframe". Render only the active tab's copy button (one iframe), and set `aria-label="Copy the Portuguese email for <insurer>"` on the inner `<button>`. If `st.iframe` exposes no title, accept as known limitation.
- **P2-04** Fuzzy-match expander title in EN: "3 policies written differently, matched automatically (not errors)". This is a trust line worth saying out loud in the demo.
- **P2-05** Favicon/page title: `page_title="Right Account — commission check"`, `page_icon` a small green "€" SVG for the browser tab that appears in the video.
- **P2-06** Self-host/verify the Material Symbols font on the demo laptop offline (UX-19); otherwise "keyboard_arrow_right" renders as text in expanders.

## 3. Visual design direction ("polished product")

Mood: calm, bank-grade, Portuguese green. Few colours, big numbers, generous white space, one accent. Everything below is implementable with `.streamlit/config.toml` + one CSS block.

### Palette (contrast measured, WCAG relative luminance)

| Token | Hex | Use | Contrast |
|---|---|---|---|
| `ink` | #111827 | Body text | 17.7:1 on white, 16.6:1 on `surface` |
| `ink-2` | #374151 | Secondary text, "before" numbers | 10.3:1 on white, 9.6:1 on `surface` |
| `ink-3` | #4B5563 | Captions (minimum for any text) | 7.6:1 on white |
| `brand-900` | #0B3D2E | Headline amount, H1, focus ring | 12.2:1 on white, 11.4:1 on `surface` |
| `brand-700` | #0E6B47 | Primary button bg, active tab, links | white text on it 6.5:1; 5.7:1 on `brand-50` |
| `brand-50` | #E7F3EC | Selected row, chips | — |
| `surface` | #F4F8F5 | Page band / cards | — |
| `line` | #7A8A82 | Field + card borders (non-text) | 3.6:1 on white |
| `accent` | #FBBF24 | Highlight bar on the headline card only (never text on white) | 7.3:1 against `brand-900` |
| `against` | #9A3412 | Amounts in the insurer's favour (with "−" sign) | 7.3:1 on white, 6.8:1 on #FFF4ED |
| `warn` | #92400E on #FFF7E6 | Warnings | 6.7:1 |

Do not use `#6B7280` (Streamlit caption grey, 4.8:1) for anything that matters on a projector: it passes AA on a monitor and washes out at 2-3 m on a cheap projector.

`config.toml`:
```toml
[theme]
base = "light"
primaryColor = "#0E6B47"
backgroundColor = "#FFFFFF"
secondaryBackgroundColor = "#F4F8F5"
textColor = "#111827"
font = "sans serif"
baseFontSize = 17
baseRadius = "10px"
```

### Type scale (base 17 px, ratio ~1.25)

| Role | Size | Weight | Note |
|---|---|---|---|
| Headline amount | clamp(2.6rem, 5.2vw, 4rem) → ~64 px | 800 | tabular numerals, letter-spacing −0.02em |
| Before/after numbers | 2.35rem (40 px) | 800 | |
| H1 brand | 1.75rem (30 px) | 800 | brand-900 |
| H2 section | 1.45rem (25 px) | 700 | |
| Kicker / labels | 0.82rem (14 px) uppercase, letter-spacing .06em | 700 | ink-2; only for short labels |
| Body / table | 1rem (17 px) | 400 | |
| Footnote | 0.9rem (15 px) | 400 | ink-3 minimum |

### Spacing and layout

- 8 px grid: 8 / 16 / 24 / 32 / 48. Cards: padding 24 px, radius 14 px, 1 px `line` border, no shadows except a subtle `0 1px 2px rgba(17,24,39,.06)`.
- Max content width 1200 px; at 1280x720 the top band (H1 + headline card + before/after card) must end above y = 400 so the first table rows are also visible in the wow frame.
- Headline card: `surface` background, 6 px `accent` bar on the left edge (`border-left:6px solid #FBBF24`), amount in `brand-900`.
- Tabs: active tab underline 3 px `brand-700`, label weight 700; tab label = "Algarve Garantia · €17.49" (net) instead of the issue count only.

### CSS block (drop-in, replaces the colours in `inject_css`)
```css
.block-container{padding-top:1rem;max-width:1200px;}
h1.cc-brand{font-size:1.75rem;font-weight:800;color:#0B3D2E;margin:0;}
.cc-box{background:#F4F8F5;border:1px solid #7A8A82;border-left:6px solid #FBBF24;border-radius:14px;padding:1.4rem 1.5rem;}
.cc-kicker{font-size:.82rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#374151;}
.cc-amount{font-size:clamp(2.6rem,5.2vw,4rem);font-weight:800;line-height:1;color:#0B3D2E;font-variant-numeric:tabular-nums;letter-spacing:-.02em;margin:.35rem 0;}
.cc-amount.neg{color:#9A3412;}
.cc-ba{border:1px solid #7A8A82;border-radius:14px;padding:1.2rem 1.4rem;display:grid;grid-template-columns:1fr 1fr;gap:1rem;}
.cc-ba .num{font-size:2.35rem;font-weight:800;font-variant-numeric:tabular-nums;line-height:1.05;}
.cc-ba .before .num{color:#374151;} .cc-ba .after .num{color:#0B3D2E;}
.cc-ba .foot{grid-column:1/-1;font-size:.9rem;color:#4B5563;}
[data-testid="stTab"][aria-selected="true"] p{font-weight:700;}
```

## 4. Demo-flow acceptance checks (add to AppTest / probe)

1. Fresh load, no query string: page language EN, H1 "Right Account", demo button is Tab stop ≤ 3.
2. `?demo=1` at 1280x720: amount, breakdown, before/after card and the first 3 table rows visible without scrolling; amount on one line.
3. Switch EN→PT→EN after a run: filters show "All", email edits persist, no PT strings in EN mode except the email body.
4. EN mode: the editable email is Portuguese; the English preview is labelled "not sent".
5. axe-core: 0 serious/critical violations; focus ring visible on every control (screenshot `da_kbd_*`).
6. Offline (wifi off) local run: demo works, icons render (no "keyboard_arrow_right" text).
