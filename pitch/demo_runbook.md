# Right Account — live demo runbook

For the Nova SBE pitch, Mon 30 Nov (afternoon), and for recording the video. Assumes the P0 items in `audits/demo_a11y_recommendations.md` are shipped; where a step depends on one, it says so.

## T-24 h (Sunday)

- [ ] `git pull`; `make test` green; `make eval` prints `RESULT: PASS`, 15/15, 0/5 noise, owed 1276.88, overpaid 187.92.
- [ ] Live link (Streamlit Community Cloud, `RUN_MODE=embedded`) opens with **no** "server unavailable" banner. Open `<live-url>/?demo=1&lang=en` and check the headline says **€1,088.96**.
- [ ] Video exported, copied to the laptop desktop as `RightAccount_demo.mp4`, and uploaded (unlisted). Plays offline in VLC/QuickTime.
- [ ] `pitch/screens/` stills copied to the laptop (`da_1920x1080_02_after_demo.png`, `da_1280_tall_results.png`) — last-resort fallback.
- [ ] Local install on the presenting laptop: `pip install -r requirements.txt` done, `make app` works **with wifi off** (proves fonts/icons load offline — check expanders don't show the text "keyboard_arrow_right").
- [ ] Every [VALIDATE] number in `pitch_script.md` either confirmed (write the source next to it) or replaced by its fallback wording.

## T-30 min (in the room)

1. Power: laptop on charger; disable sleep, screen saver, notifications (macOS Focus / Windows Do Not Disturb), auto-updates.
2. Display: connect the projector, **mirror** (not extend). Set the output to 1920x1080 if the projector accepts it, else 1280x720. Never present at a resolution you have not rehearsed.
3. Terminal A: `cd right-account && make app` (local backup, embedded mode: `RUN_MODE=embedded make app` if `API_URL` is set in the shell). Leave it running.
4. Chrome, clean profile, one window, **three tabs** in this order:
   - Tab 1: live link `<live-url>/` (landing, EN)
   - Tab 2: live link `<live-url>/?demo=1&lang=en` (pre-run result, the fallback if the click fails)
   - Tab 3: local `http://localhost:8501/?demo=1&lang=en` (offline backup)
5. Warm-up: reload tabs 1-3 once each (wakes Community Cloud from sleep — a sleeping app shows "Zzz" and needs 30-60 s; also loads pdfplumber). Then on tab 1 click the demo once, then click **New check** to reset it to the landing.
6. Zoom: `Ctrl/Cmd + 0`, then to **110%** at 1920x1080, **100%** at 1280x720. Check from the back of the room that the headline amount is one line and readable, and that the before/after card is visible next to it without scrolling.
7. Hide the bookmarks bar (`Ctrl/Cmd+Shift+B`), enter full screen (`F11` / `Ctrl+Cmd+F`), close everything else (Slack, mail, password manager pop-ups).
8. Video file open and paused at 0:00 in a separate app, one `Alt/Cmd+Tab` away.
9. Phone hotspot ready in case venue wifi is captive-portal or blocks Streamlit Cloud.

## Click path (matches `pitch_script.md`)

| # | Action | Expected on screen | If it does not happen |
|---|---|---|---|
| 1 | Tab 1, landing in EN | H1 "Right Account", demo button visible | Wrong language → click "EN" (top right) |
| 2 | Click **Run the October demo** | ≤ 3 s: headline **€1,088.96**, breakdown €1,276.88 / €187.92, before/after card | Spinner > 10 s → switch to Tab 2 (already computed). Error → Tab 3 (local) |
| 3 | Scroll to the detail panel under the table ("Show details and evidence for issue" defaults to #1 Atlântica Seguros, Missing commission, **+€468.80**) | Receipt 265103834, due €468.80, paid €0.00; evidence: receipt row 45, statement: no matching line, agreed rate 8% | Different issue shown → pick #1 in that selectbox |
| 4 | Open "3 policies written differently … not errors" | AU-0804508 ↔ AU804508 etc. | Skip if behind time |
| 5 | Scroll to **By insurer**, click **Algarve Garantia** tab | Amounts + Portuguese email + English preview | — |
| 6 | Click **Copy email** | Button shows "Copied ✓" | Clipboard blocked → say "copies it to the clipboard" and move on |
| 7 | (Q&A only) EN→PT switch, CSV download, upload own files from `data/raw/` | — | — |

Keep `data/raw/` open in Finder/Explorer for the Q&A "can I see it with files?": drag the 5 statements + `recibos_cobrados_2026-10.csv` into the uploaders and click **Check commissions**. Same result, ~1 s.

## Recovery playbook (do not debug on stage)

| Symptom | Action (≤ 5 s) | Say |
|---|---|---|
| Live link sleeping / "Zzz" / blank | Tab 3 (local) | "Let me switch to the local copy." |
| Wifi dead | Tab 3 (local, works offline) | nothing |
| Local app also broken | `Alt/Cmd+Tab` to the video, jump to 0:32 | "Here's the recording of exactly this." |
| Laptop dead / projector refuses laptop | Play the video from the unlisted link on the organisers' machine; or show `pitch/screens/` stills from a USB stick | "Same flow, in pictures." |
| Wrong number on screen (not €1,088.96) | Stop the live demo, switch to the video | "That's not the demo data — let me show the recorded run." Investigate after |
| Language flips to PT | Click EN top right | — |
| Browser zoom wrong / headline wraps | `Ctrl/Cmd + -` once | — |
| Question you can't answer | "I don't know yet — that's exactly what the pilot month will tell us." | — |

## After the pitch

- Note every question asked (add to `pitch/jury_qa.md`).
- Stop the local server (`Ctrl+C` in Terminal A).
