# Shared long-term memory for the agent farm

Every agent MUST read these files at start and append to them before finishing. Append-only; never delete another agent's entries. Prefix each entry with `[YYYY-MM-DD HH:MM] [agent-name]`.

| File | What goes in it |
|---|---|
| `decisions.md` | Design decisions and why (interfaces, libraries, trade-offs) |
| `issues.md` | Open problems found by audits or builders. Format: `- [ ] ID | severity(high/med/low) | area | description | file:line | found-by`. Mark fixed as `- [x] ... | fixed-by | commit` |
| `lessons.md` | Self-improvement: mistakes made, what to do differently next time, checks to add |
| `status.md` | Current state per component, what works, how to run, what's next |

Rules: SPEC.md is the contract. If you need to change a contract, write the reason in decisions.md and update SPEC.md in the same commit. Commit your work with git (small commits, clear messages) so any agent can recover from a failure by reading `git log` + these files.
