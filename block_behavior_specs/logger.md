# Behavior Spec: logger

## Purpose
An explicit, standalone logging block for use in a chain where a
dedicated logging step is needed beyond the automatic audit_log()
entry/exit hooks every block already does. Not yet built as of this
spec -- this documents intended behavior for when it's generated.

## Behavioral description
- Distinct from the built-in audit_log() helper: audit_log() is called
  automatically by every block on entry/exit for the standard audit
  trail (block name, event, trace_id, flow_id). This logger BLOCK is
  for cases where a flow needs an extra, explicit logging step with
  custom detail beyond that standard hook -- e.g. logging a specific
  field, or logging at a point in the chain where no other block
  naturally sits.
- Pipeline block: logs, then returns the envelope unchanged. Never
  mutates payload, never references or calls another block --
  flow_runtime.py's orchestrator owns what runs before/after this
  instance.
- destination config key determines where output goes -- for
  hackathon scope, "stdout" is the only supported value; other
  destinations (file, remote log aggregator) are config-declared but
  may raise "not implemented" rather than silently going to stdout
  instead.
- Emits structured JSON-per-line log entries (timestamp, level, event,
  flow_id, transaction_id, plus whichever of the stamped fields below
  are configured) rather than a fixed unstructured string -- this is
  what makes log output parseable by a dashboard beyond grep. flow_id
  and transaction_id come straight from the envelope (flow_id set by
  flow_runtime.py's run_pipeline() to the flow's interface_id;
  transaction_id set once per envelope in block_runtime.py, a fresh
  UUID unless supplied) -- this block doesn't compute either itself,
  just reads and includes them so every line is correlatable.

### fields -- generic key/value log metadata (optional)
A list of entries, each either `{name, constant}` or `{name, source}`
-- the SAME constant/source pattern mapper's own mapping spec already
uses, deliberately, so the Interface Developer Agent configures logger
metadata the same way it configures mapper's field mappings:
- `{name: <key>, constant: <value>}` -- a fixed value, stamped onto
  every log line this instance emits (e.g. `{name: country, constant: SG}`,
  `{name: direction, constant: inbound}`).
- `{name: <key>, source: <dotted.path>}` -- resolved from
  `envelope.payload` at each `handle()` call (e.g.
  `{name: message, source: GrpHdr.MsgId}`). Missing from the payload ->
  that key is simply omitted from the line, not an error and not null.
This is intentionally generic rather than a fixed set of named config
keys (country=, version=, ...) -- it resolves what was originally an
open question about a specific `message` field by letting it be either
a constant or a source, per interface, via the same mechanism as every
other field, rather than a special case.

### status -- via {name, from_audit_log} field mode (added 2026-07-22)
A field entry `{name: status, from_audit_log: true}` derives
`"success"`/`"failed"` from the most recent `envelope.audit_log` entry
that carries a `status_code` (http-egress now records EVERY outcome
there, not just failures -- see http-egress.md v3). If no such entry
exists yet -- e.g. an inbound-side logger positioned before any
downstream call has happened -- the field is simply omitted, not
guessed at.

This only reports what's already in `audit_log` by the time THIS
logger instance runs. An outbound-side logger positioned immediately
after `http-egress` (before any response-reshaping mapper) sees that
call's outcome correctly. A logger meant to observe the FINAL, whole-
chain outcome (e.g. after a response-reshaping step that might itself
fail) needs to be positioned after that step instead in the flow
spec's block list -- since the Pipeline orchestrator (not any block)
decides how many blocks run, this needs no special flag on this block
at all; simply being last in the list is sufficient (see Revision
history v5). That positioning is flow-spec wiring (the Interface
Developer Agent's job, per-interface), not something this block does
on its own.

## Assumptions (explicit -- revise if wrong)
- log_level follows standard levels (DEBUG/INFO/WARN/ERROR); config
  sets a minimum level, entries below it are skipped, not buffered.
- No PII/credential redaction logic beyond what's already true of the
  envelope (creds_ref values are references, not raw secrets, so
  logging the envelope should already be safe by construction -- this
  block does not add its own separate redaction layer).

## Edge cases this block MUST handle
- destination unreachable/unwritable (for non-stdout destinations) ->
  fail loudly rather than silently dropping log entries

## Non-goals (explicitly out of scope for this block)
- Replacing the automatic audit_log() hooks -- those stay as-is on
  every block regardless of whether a logger block is also present
- Log aggregation, rotation, or retention policy

## Revision history
- v1 (2026-07-21): initial spec, not yet built, stdout-only for hackathon scope
- v2 (2026-07-22): built. Structured JSON-per-line output (was a fixed
  string) plus named country/external_app/internal_app/version/
  direction config keys, per a certification gap raised while drafting
  an interface needing audit/dashboard-friendly logging. message and
  status deliberately NOT added -- both flagged as open decisions.
- v3 (2026-07-22): replaced the named per-field config keys with a
  generic `fields` list (constant/source entries, mirroring mapper's
  own pattern) per product decision -- resolves the message-field
  ambiguity by letting it be either, rather than choosing one. status
  explicitly deferred, held off entirely, not implemented in any form.
- v4 (2026-07-22): status gap addressed. Added `from_audit_log` as a
  third field-resolution mode (derives success/failed from
  envelope.audit_log, which http-egress v3 now populates for every
  outcome, not just failures) and an optional `terminal` flag mirroring
  mapper's, so a logger instance CAN be repositioned to observe a
  whole-chain outcome when an interface's flow spec needs that --
  repositioning itself stays the Interface Developer Agent's job.
- v5 (2026-07-22): migrated from Chain of Responsibility to Pipeline --
  dropped the terminal flag entirely (added only one revision earlier).
  handle() now always just returns the envelope; flow_runtime.py's
  orchestrator owns sequencing, so positioning this logger last in a
  flow spec's block list is sufficient on its own, no flag needed. See
  mapper.md's v5 note for the full rationale (a block_enter/block_exit
  trace surfaced the underlying problem directly: nested, not
  sequential, output).
- v6 (2026-07-22): now includes flow_id and transaction_id on every
  log line. Root cause of both being absent before this: nothing ever
  set envelope.flow_id except router's dispatch(), which isn't wired
  into any running flow, so it was always None; there was no
  transaction_id concept anywhere in the codebase at all. Fixed
  upstream in block_runtime.py (transaction_id) and flow_runtime.py
  (flow_id) -- this block just reads and includes both, it doesn't
  compute either itself.
