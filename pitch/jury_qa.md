# Right Account — jury Q&A prep (12 hard questions)

Panel: CEO (ex-J.P. Morgan, Lovys — finance and insurance distribution), CTO (ex-Accenture, SAP — integration, ERP, scale), AI-agents co-founder (ex-Five AI, Bosch — ML reliability, evaluation).
Rule: answer in ≤ 30 seconds, one fact from the app, then stop. Anything tagged **[VALIDATE]** in `pitch_script.md` stays an estimate here too. If you don't know: "I don't know yet; the pilot month will tell us."

---

### CEO

**1. "Your before/after compares 0.7 seconds with 5 hours. Isn't that a straw man?"**
"Fair — the honest 'after' is review time, not compute time. The app shows both: under a second to check, then about [VALIDATE] 11-12 minutes to review 15 flagged lines, against [VALIDATE] ~5.4 hours by hand at 1.5 minutes a line. The 1.5 minutes is our estimate and it's labelled as one on screen; we're asking brokers to time it. Even at a third of that, it's hours to minutes."

**2. "Why would a broker trust a number that says the insurer owes them €1,088?"**
"Because every euro is traceable. Each issue shows the receipt row in their export, the statement line or its absence, the agreed rate and the arithmetic. And we show the other side too: €187.92 the insurers overpaid. The headline is net of that. A tool that only finds money in your favour isn't one you'd send to an insurer."

**3. "Is the problem real? How many brokers, how much money?"**
"The problem is from conversations [VALIDATE: name/number of brokers spoken to]. We deliberately don't quote a market size we haven't sourced; the ASF register is where we'd take it from. What we can say: every broker with more than one insurer receives several statements in different formats every month, and the commission invoice per insurer depends on that check."

**4. "What does the broker actually do with the result?"**
"Two things, both one click: issue the commission invoice per insurer for the statement total — the app shows that amount — and send the insurer a claim email for the differences. The email is a Portuguese draft, editable, never sent automatically."

### CTO

**5. "How does this plug into FRANK and into their management systems — Libax, Gemese?"**
"Today the receipts come from the management-system export, CSV or Excel, which is what brokers can produce now. The logic is a pure Python core with no web imports, wrapped by a FastAPI service: `/reconcile` takes statements plus receipts and returns JSON with every discrepancy and its evidence. Inside FRANK, the upload is replaced by the integration you already have: receipts pulled from the ERP, statements from the broker's mailbox or the insurer portal. We have not built a Libax or Gemese connector — that's the integration work."

**6. "What happens with the 6th, the 20th insurer? Layouts change every year."**
"Extraction is a chain. First, known layouts recognised by content, not filename — confidence 0.99. Second, a generic Portuguese header mapper for any table it hasn't seen — it handles offset headers, merged title rows, decimal commas, Latin-1. With the five known layouts switched off, the generic path alone still finds all 15 errors on the test set. Third, optionally, an LLM extractor. And every file is checked against its own TOTAL row: if what we read doesn't add up to what the insurer printed, the broker gets a warning, not a wrong claim."

**7. "How does it fail? Bad file, wrong month, same file uploaded twice?"**
"Every file is processed independently: a corrupt PDF gives a visible warning, and the other insurers still reconcile. We ran a mutation harness — columns reordered and renamed, duplicate upload, empty receipts export, other month, negative clawback lines, corrupted numbers — and fixed each case that produced a silent wrong answer, so it now produces a warning or a refusal. 'Silently wrong' is the failure we designed against."

**8. "GDPR. These files have client names and policy numbers."**
"By default nothing leaves the server: deterministic parsers only, uploaded files are written to a temporary directory and deleted after each run, request size is capped, and errors don't echo file contents back. The LLM extractor is off unless an API key is configured *and* the request explicitly opts in, and the UI shows a warning when it's on. In a FRANK deployment it would run in FRANK's own EU environment, with the broker as controller and FRANK as processor — that's a DPA question for FRANK, not something we've solved in a hackathon."

**9. "Does it scale?"**
"The demo month — 216 receipts, five files including two PDFs — runs in about 0.6-0.7 seconds, most of it PDF parsing. Matching is a few dictionary lookups per line. The API limits file size, concurrent runs and run time, and runs in killable worker processes. For a broker it's one run a month per insurer; scale is not the bottleneck, layout coverage is."

### AI-agents co-founder

**10. "Where is the AI? This looks like rules."**
"On purpose. The money is computed by deterministic code with Decimal arithmetic, because a claim to an insurer must be reproducible to the cent. AI is used where it earns its keep: reading formats nobody has written a parser for. The natural next step for an agent is around the edges: pulling statements from email, drafting the claim, and following up when the insurer replies — always with the broker approving."

**11. "How do you know the LLM extractor doesn't hallucinate a line?"**
"Three guards. The document goes in as untrusted data inside delimiters, with instructions not to follow anything in it. The output is strict JSON, and every policy and number must appear verbatim in the source text, or the line is dropped. And LLM lines carry confidence 0.7 and a source reference, and the TOTAL-row check still applies. Honest caveat: it's tested with a mocked client; we haven't evaluated it against the live model on real statements yet."

**12. "100% on your own synthetic data is meaningless. How would you evaluate for real?"**
"Agreed that it's not proof — it's a regression test. The synthetic set has 15 seeded errors across all six types and five look-alike cases that must *not* be flagged, and `make eval` fails the build if any changes. The real evaluation is a pilot: one broker, one month, their Excel reconciliation as ground truth; we measure precision and recall per issue type, the euro error, and the broker's actual time."

---

### Short answers to have ready

- **Who built it?** A hackathon build; Python core + FastAPI + Streamlit, tests and an evaluation script in the repo.
- **What's synthetic?** All insurers, clients, NIFs and the brokerage are fictional; layouts are modelled on realistic formats but don't copy any real insurer.
- **DL 28/2019?** The commission invoice is issued per insurer on the statement total; differences are claimed separately in the email. Don't go deeper unless asked. [VALIDATE with an accountant before claiming legal detail]
- **Pricing?** Not designed. If pushed: "as a module of FRANK's offer, per broker per month; we'd price it after the pilot shows the time saved."
