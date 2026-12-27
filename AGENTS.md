# AGENTS.md

Repository-wide guidance for AI-assisted development and documentation in AFP Lab. Read the relevant source files and [CONTRIBUTING.md](CONTRIBUTING.md) before making changes.

## Project principles

- Start with what we want to know, not with technology. Use existing technology when it meets the requirements; develop only what is necessary for a concrete need or research question.
- Prefer small, reproducible experiments. Preserve working baselines and keep the next experiment easy to perform.
- Distinguish research goals, proposed designs, implemented capabilities, and measured results. Do not present assumptions or predictions as verified results.

- Design for both people and AI-assisted use: keep machine-readable inputs/outputs, documented units and provenance, callable interfaces, examples and tests; show feasible alternatives and their limits rather than forcing an unexplained optimum. See [network planning](docs/network-planning.md).

## Documentation maintenance

- **Integrate, do not append.** Read the whole affected document and related documents before editing. Incorporate new decisions into the appropriate existing sections, tables and diagrams. Remove superseded or redundant text; reorganize when necessary.
- **Maintain a single source of truth.** Put detailed information in the document responsible for it and link to it from other documents. Do not maintain multiple copies of the same specification, configuration or design decision.
- **Describe the current state.** Keep living documents coherent and current. Do not create date-stamped addenda, chronological update sections, or duplicate headings merely to record a change. Use Git history for change history. Dated experiment records and explicit historical documents are exceptions.
- **Simplify continuously.** Treat each update as an opportunity to reduce duplication and complexity. Add sections or files only when they have a distinct purpose; preserve relevant information and stable identifiers.
- Keep the English and Japanese READMEs aligned in meaning, scope, status and links. Verify affected references, examples and diagrams.

### Document ownership

| Document | Responsibility |
| --- | --- |
| `README.md`, `README.ja.md` | Project purpose, current capabilities, overview and entry points |
| `docs/architecture.md` | Implemented architecture and contracts |
| `docs/protocol-research.md` | Protocol research objectives and experiment plans |
| `docs/application-research.md` | Application requirements and research questions |
| `docs/physical-implementation.md` | Current physical implementation plan, candidate hardware and integration boundaries |
| `docs/field-engineering.md` | Equipment roles, evaluation methods, installation, safety and maintenance principles |
| `hardware/` | Detailed equipment designs, CAD models, dimensions and assembly records |
| `docs/history/` | Historical records, not the source of current requirements |

## Implementation and review

- Preserve the boundaries between applications, AFP host logic, radio adapters and observation tools. Keep radio-specific behavior and capabilities explicit; do not assume different radios are interoperable or invent unavailable measurements.
- Keep changes within the requested scope. Avoid speculative abstractions, unnecessary dependencies and unrelated refactoring.
- On Cardputer and other embedded displays, separate state updates from LCD rendering. Do not periodically clear or repaint the live screen; compose changes offscreen (e.g. M5Canvas), transfer only changed regions, and leave unchanged screens untouched. Allocate bounded buffers once and handle allocation failure explicitly. Keep display work out of active radio TX and independent of input, acquisition and radio polling. Test idle/no-change, partial updates, time-driven fields and screen switching; verify the absence of visible flicker on-device before accepting UI changes.
- Follow CONTRIBUTING.md for validation. Review the final diff for duplication, stale statements, broken references and unintended changes. Report what was tested, what was not tested, and any remaining assumptions or limitations.
- Keep credentials, private locations and personal communications out of public artifacts. Do not claim regulatory compliance or field readiness without appropriate verification.
