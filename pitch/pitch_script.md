# Right Account — 3-minute pitch script (live, Nova SBE, Mon 30 Nov)

Audience: FRANK's co-founders (CEO, CTO, AI-agents co-founder). Language: English. Screen: the app at 1280x720 or 1920x1080, browser zoom 100-110%, opened at `?demo=1&lang=en` *only after* the problem beat (start on the landing page).

## Number rules (read before rehearsing)

- **[APP]** = shown by the app on the demo data; deterministic; safe to say.
- **[EVAL]** = output of `make eval` on the synthetic set; safe to say *with the word "synthetic"*.
- **[VALIDATE]** = an estimate that must be confirmed with at least one real broker (or replaced) before going on stage. If it is not validated by Sunday night, say the fallback wording given in brackets.
- Never say a number that is not tagged here.

| Number | Tag | Source / how to validate |
|---|---|---|
| 216 receipts / lines checked, 5 insurers, October 2026 | [APP] | Demo data |
| 15 issues; €1,276.88 missing or underpaid; €187.92 overpaid; net €1,088.96 in the broker's favour | [APP] | Demo headline |
| "under a second" to check | [APP] | In-app timer 0.6-0.8 s; eval 590 ms. Do not say a precise ms figure |
| 15/15 seeded errors found, 0 false alarms, 0/5 look-alike cases flagged, totals exact to the cent | [EVAL] | `make eval` → RESULT: PASS. Re-run Monday morning |
| 1.5 minutes per statement line by hand → ~5.4 hours a month for this broker | **[VALIDATE]** | Ask a broker to time 20 lines of one real statement in Excel. Fallback: "hours of Excel work every month — the brokers we spoke to will tell you how many" |
| ~0.75 min review per flagged issue → ~11-12 min | **[VALIDATE]** | Time a broker reviewing 5 flagged issues in the app. Fallback: "minutes, not hours" |
| Number of insurers a typical broker deals with (5 in the demo) | **[VALIDATE]** | Ask the broker how many statements they receive per month |
| Any market size (number of mediadores in Portugal, commission volume) | **[VALIDATE]** | Only from the ASF public register / ASF annual report, cited on the slide. Otherwise do not say one |
| How often statements contain errors in real life | **[VALIDATE]** | Only from a broker's own words ("in my experience, X statements a month have a mistake"). The 15 errors in the demo are seeded, say so |

---

## Beat 1 — The problem (0:00 – 0:25)

*Screen: landing page, EN. Presenter faces the jury.*

> "Every month, an insurance broker in Portugal gets a commission statement from each insurer they work with. Every insurer sends it in its own format: a PDF here, an Excel there, a CSV in Latin-1 from a third.
> The broker then has to check every line against the receipts they actually collected, in Excel, by hand, before issuing the commission invoice to each insurer.
> If a commission is missing or paid at the wrong rate, nobody tells them. The money just doesn't arrive."

*(Optional if validated:)* "One broker told us this takes them **[VALIDATE: X hours]** a month."

## Beat 2 — What it is (0:25 – 0:35)

> "Right Account — 'the right count' — does that check in under a second, and tells the broker how much they are owed and what to send each insurer."

## Beat 3 — Live demo (0:35 – 1:40)

| Time | Click / screen | Say |
|---|---|---|
| 0:35 | Click **"Run the October demo"** (or load `?demo=1&lang=en`) | "This is a fictional brokerage, October: five insurers, five different file layouts, and the receipts export from their management system." |
| 0:42 | Headline appears. Point at the amount | "**€1,088.96** net in the broker's favour. Under a second. Behind it: **€1,276.88** missing or underpaid, and **€187.92** the insurers overpaid — we show both, because a broker who only claims what's in their favour loses the insurer's trust." |
| 0:58 | Point at the before/after card | "By hand that's about **[VALIDATE] 5.4 hours** of Excel for these 216 lines. With Right Account it's the time to review fifteen flagged lines: about **[VALIDATE] 12 minutes**." |
| 1:08 | Point at row 1 (Atlântica Seguros, Missing commission, +€468.80); the detail panel below already shows it ("Show details and evidence for issue" = 1) | "Every issue says what's wrong, what to do, and *where it is*: this receipt, row 45 of the receipts export, has no line in Atlântica's PDF. Expected commission: the agreed rate times the premium." |
| 1:22 | Open the "3 policies written differently" expander for 2 seconds | "And it doesn't cry wolf: 'AU-0804508' in the receipts and 'AU804508' on the statement are the same policy. Those are matched, not flagged." |
| 1:28 | Scroll to **By insurer**, open the Algarve Garantia tab | "Per insurer: the amount to invoice, and a ready email to the insurer — in Portuguese, because that's who reads it, with an English preview for you. Nothing is sent automatically: the broker reviews, edits, and clicks send." |
| 1:38 | Click **Copy email** | (Silent click — let them see "Copied ✓".) |

## Beat 4 — Trust and accuracy (1:40 – 2:05)

> "Brokers will only use this if it's never silently wrong. So three things.
> One: the money logic is deterministic code, not an LLM. Decimal arithmetic, rounded to the cent, every number traceable to a file and a row.
> Two: we tested it. On our synthetic month it finds **15 out of 15** seeded errors, with **zero** false alarms, and totals exact to the cent **[EVAL]**. We also ran a mutation harness — reordered columns, duplicate uploads, wrong month, negative clawback lines — and fixed every case that produced a wrong answer instead of a warning.
> Three: the data is synthetic and the insurers are fictional. That's deliberate. The next step is a real broker's real month."

## Beat 5 — Before / after (2:05 – 2:20)

> "So the before/after: **[VALIDATE] hours** of Excel a month becomes **minutes** of review. And the second number matters more than the first: the **€1,088** that would otherwise have stayed with the insurers."

*(If the per-line estimate is not validated, say exactly: "We assumed a minute and a half per line, and we're asking brokers to time it this week.")*

## Beat 6 — Why FRANK (2:20 – 2:45)

> "Why this belongs inside FRANK. Commission reconciliation is the bridge between the broker's operations and their finance: receipts collected on one side, commissions and invoices on the other.
> It's built as a pure Python core behind an API, so it can sit as a finance module next to the integrations a broker already has — reading the receipts export from their management system, like Libax or Gemese, instead of a file upload.
> New insurer layouts are a parser plus a test, and for formats we've never seen there's an optional LLM extractor — off by default, and clearly flagged, because client data shouldn't leave the machine without the broker saying so."

*(Do not claim an existing integration with FRANK, Libax or Gemese. Say "can read the export", which the app does today with CSV/XLSX.)*

## Beat 7 — The ask (2:45 – 3:00)

> "What we'd like: one broker from FRANK's network and one real month of statements. We'll run it side by side with their Excel and come back with the real before/after.
> Right Account: every commission, accounted for. Thank you."

---

## Delivery notes

- Rehearse with a stopwatch three times; the demo beat is the one that overruns. If at 1:40 you are late, skip the fuzzy-match expander and the Copy click.
- Say the amounts the way the screen shows them (EN format: €1,088.96).
- If the live app fails at any point: say "Let me show you the recording" and play `pitch/` video from the laptop desktop at the matching timestamp (see `demo_runbook.md`). Do not debug on stage.
- Hand-off line for Q&A: "Happy to open any of the files and show you where a number comes from."
