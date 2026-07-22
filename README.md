# Framework Developer Agent -- LastMile.AI

Generates candidate block implementations across the full block
catalog. Propose -> validate syntax -> self-test -> retry, same loop
pattern as the original single-block-type prototype, generalized to
handle all 11 block types with per-type config specs.

## Block catalog

**Connectors** (own their own connectivity -- no external gateway assumed):
`http-ingress`, `http-egress`, `mq-ingress`, `mq-egress`, `sftp-client`,
`solace-ingress`, `solace-egress`

**Core** (never touch raw networking):
`mapper`, `logger`, `router`, `schema-validator`

`mapper` transforms field-to-field (JSON or XML wire format, via
optional `input_format`/`output_format` config); `schema-validator` is
a separate passthrough block that checks structural conformance
(mandatory fields, types, cardinality) against an XSD or JSON Schema --
kept out of `mapper` so it stays a single-purpose, generically reusable
transform block. See `block_behavior_specs/mapper.md` and
`block_behavior_specs/schema-validator.md`.

`logger` emits structured JSON-per-line log entries via an optional
`fields` list -- each entry `{name, constant}`, `{name, source}` (dotted-
path into `envelope.payload`), or `{name, from_audit_log}` (derives
"success"/"failed" from the most recent `audit_log` entry carrying a
`status_code` -- `http-egress` records one for every outcome, not just
failures). See `block_behavior_specs/logger.md` and
`block_behavior_specs/http-egress.md`.

**Execution model: Pipeline, not Chain of Responsibility.** Every block
implements only `handle(envelope) -> envelope` -- it does its own work
and returns the result, and MUST NOT reference, hold, or call another
block. `flow_runtime.py`'s orchestrator (`run_pipeline`) alone owns
sequencing. This project migrated to this model from an earlier design
where each block held a `next_block` and called it directly, because
that leaked sequencing concerns into individual blocks (a `mapper`/
`logger` needing a `terminal` flag to know if it was last; `http-egress`
needing an optional `next_block` bolted on for one interface's
reshaping need) -- see `block_behavior_specs/mapper.md`'s v5 entry for
the full rationale. `http-ingress` is the one special case: it's a
Pipeline *trigger*, not a transform -- see its own behavior spec.

## Connectivity model

Every `-ingress` block owns its own listen/receive mechanism. Every
`-egress` block owns its own connect/send mechanism -- uniformly across
protocols. `http-ingress` is not special-cased through nginx or any
other pre-existing gateway; it opens and manages its own listener from
`bind_host`/`bind_port`/`path` in config, exactly like `solace-ingress`
manages its own subscription. Whether TLS/port/listening ends up
handled inside the block or by something in front of it in a given
deployment is left open at deploy time via `tls_mode` config
(`none`/`terminate`/`passthrough`) -- it is not a fixed assumption
baked into the agent.

This means forbidden-imports checking is **scoped per block_type** in
`schema_contract.json`: `socket`/`ssl` are expected and allowed for
connector blocks, but still forbidden for core blocks (mapper, logger,
router), where their presence is a real red flag, not a feature.

## Run it

If a behavior spec already exists for the block type (as it does for
`http-ingress` -- see `block_behavior_specs/http-ingress.md`), you
don't need `--description` at all. It's loaded automatically:

```bash
export ANTHROPIC_API_KEY=your-key-here
python3 agent.py --block-type http-ingress
```

Only pass `--description` for something genuinely call-specific that
ISN'T already in the persistent spec -- e.g. a one-off variant:

```bash
python3 agent.py --block-type http-ingress \
  --description "this instance also needs to log request body size in bytes"
```

Don't restate the block's general behavior (listener ownership,
bind_host/bind_port, tls_mode, etc.) in `--description` -- that
belongs in `block_behavior_specs/<block_type>.md` once, not retyped
per call. If no spec file exists yet for a block_type, the agent warns
you and proceeds on `--description` alone for that call.

Valid `--block-type` values: see the list above, or check
`tools_registry.yaml`'s `block_types` list.

## Switch to your org's local LLM

Same as before -- edit `config.yaml`, flip `provider` to
`local_openai_compatible`, fill in `base_url`/`model`. No code changes
if your local server exposes a standard OpenAI-style
`/v1/chat/completions` endpoint.

## Output

- Candidate code written to `<config.yaml agent.output_dir>/<file_name>.py`
  -- ONLY if it passes `validate_syntax` + `self_test_import` for that
  block_type's specific forbidden-imports/patterns rules. `output_dir`
  points at a **target application repo's** blocks folder, not
  anywhere inside this tool's own repo -- see "Target application
  layout" below.
- Full JSON result printed to stdout
- Every attempt (pass/fail/reason) appended to `state_log.jsonl`, which
  stays local to this repo regardless of where `output_dir` points --
  it's this tool's own operational log, not the app's.

## Target application layout

Generated blocks are one piece of a real running app, not standalone
programs -- they're wired together at runtime by whatever orchestration
code the target app provides. That app is expected to look like:

```
<target-app>/
  block_runtime.py       # shared Block base class + Envelope -- every
                          # generated block imports these instead of
                          # each redefining its own local copy
  block_registry.yaml     # block_type -> {module, class_name}, auto-updated
                          # by this agent every time it writes a block --
                          # this is what makes blocks loadable by name from
                          # a flow spec, with no per-block wiring code
  blocks/                 # this agent's output_dir
    http_ingress_block.py
    mapper_block.py
    ...
  flows/                  # Interface Developer Agent's per-interface flow
                          # specs -- one YAML file per interface, listing
                          # which blocks it uses (with aliases), in what
                          # order. See flows/demo_neft.yaml for the shape.
  mapping_specs/<interface_id>/
                          # Interface Developer Agent's artifacts for ONE
                          # interface, grouped in one folder: mapping.yaml
                          # (required), plus input_schema.xsd|json and/or
                          # output_schema.json|xsd (optional -- only if
                          # that interface needs structural conformance
                          # checking via a schema-validator block)
  config/<interface_id>/<environment>.yaml
                          # per-interface, per-environment runtime values
                          # (bind_host, bind_port, target_url, timeout_ms,
                          # ...), keyed by each block's ALIAS -- referenced
                          # from the flow spec as ${alias.key}
  custom_transforms/      # Interface Developer Agent's interface-specific code
  flow_runtime.py         # generic loader: reads a flow spec, resolves
                          # ${alias.key} placeholders against environment
                          # config, instantiates each listed block via
                          # block_registry.yaml, and drives them as a
                          # Pipeline (run_pipeline calls each instance's
                          # handle() in turn -- blocks never call each
                          # other), with automatic structured entry/exit
                          # tracing built into that same loop (see below)
  main.py                 # entry point: python3 main.py <flow_spec.yaml> [environment]
```

`self_test_import` resolves `block_runtime` by adding the directory one
level above `output_dir` to `sys.path` before exec'ing a candidate --
so `output_dir` must always be `<target-app>/blocks` (or equivalent),
with `block_runtime.py` one directory up from it.

**Adding a new interface is YAML-only, no new Python:** copy
`flows/demo_neft.yaml`'s shape, list the blocks it needs in order (each
with an alias), point `mapping_spec_ref`/`schema_ref` at that
interface's own `mapping_specs/<interface_id>/` folder, and add a
matching `config/<interface_id>/<environment>.yaml` for the values that
differ per environment. `flow_runtime.py`'s loader is generic across
every block_type this agent has registered -- it doesn't need to know
an interface exists. `router`'s key-based branching to multiple
downstream chains isn't supported by this linear loader yet -- a known
gap, not silently ignored.

**Aliases -- naming a block INSTANCE, not just its type:** every block
entry in a flow spec has an `alias` (defaults to `block_type` if a
type is only used once, and must be unique within the flow). This is
what lets one interface call the same block_type more than once --
e.g. two separate `http-egress` calls, one to the regulator and one to
an audit endpoint -- each with independent config: give each its own
alias (`http-egress-1`, `http-egress-2`), and each gets its own section
in the environment config file, keyed by that alias.

**Automatic entry/exit tracing (no flow-spec wiring needed):** every
block instance in every flow logs structured JSON `block_enter`/
`block_exit` lines automatically, in genuinely sequential order (enter,
exit, enter, exit, ...) -- `run_pipeline()` emits them around each
iteration of its own loop, so this applies uniformly including the
first (`http-ingress`, itself just another pipeline step whose own
`handle()` is a trivial passthrough) and last block, which an inserted
`logger` block instance structurally couldn't reach under the earlier
Chain-of-Responsibility design. Every line carries `flow_id` (which
interface -- set by `run_pipeline()` to the flow spec's `interface_id`)
and `transaction_id` (unique per envelope, a fresh UUID generated once
in `block_runtime.py` unless supplied) so lines are correlatable across
every block and every explicit `logger` instance for the same
transaction. Controlled by `main.py`'s
`--log-payload` flag (default off, threaded down through
`load_flow()`), which decides whether
`envelope.payload` is included in those lines -- a runtime toggle, not
a flow-spec setting. This is separate from and in addition to any
explicit `logger` block instances an interface configures for its own
interface-specific detail.

**What goes in the flow spec vs. environment config:** structural facts
that don't change across dev/staging/prod (`mapping_spec_ref`,
`schema_ref`, `schema_type`, `tls_mode`, `creds_ref`) stay directly in
the flow spec. Values that genuinely differ per environment
(`bind_host`, `bind_port`, `path`, `target_url`, `timeout_ms`, ...) are
written as `${alias.key}` in the flow spec and resolved from
`config/<interface_id>/<environment>.yaml` at load time -- an
unresolvable placeholder (missing alias or key) fails `load_flow()`
clearly rather than passing the literal string through.

## Where behavior/assumptions/edge cases go, and how they're tracked

There are two separate places for "what a block should do," and they
serve different purposes:

- **`schema_contract.json`'s `block_type_specs`** -- STRUCTURAL facts:
  required config keys, allowed dependencies, forbidden imports/patterns.
  Same for every generation call for that block_type.
- **`block_behavior_specs/<block_type>.md`** -- BEHAVIORAL facts:
  purpose, assumptions, edge cases, non-goals. This is the persistent,
  versioned answer to "how should it behave," written once and refined
  over time -- not retyped into `--description` on every call.

All 11 block types in the catalog have a behavior spec on file:
`http-ingress`, `http-egress`, `mq-ingress`, `mq-egress`, `sftp-client`,
`solace-ingress`, `solace-egress`, `mapper`, `logger`, `router`,
`schema-validator`.
`mapper` and `router`'s specs document the already-working prototype
behavior (mapper.py, http_blocks.py's Router) for future
regeneration/regression; the rest are first-draft specs -- read and
revise them as your understanding sharpens, especially the MQ/Solace
ones (real connection semantics, reconnection behavior, QoS defaults)
before relying on generated code for those in anything beyond the demo.

To add a spec for a NEW block type later, copy
`block_behavior_specs/_TEMPLATE.md` to `<block_type>.md`. If none
exists for a given block_type, the agent proceeds using only whatever
you pass via `--description` for that call, and prints a warning so
it's obvious the spec is missing rather than silently generating from
a blank slate.

`--description` on the CLI is for **call-specific, one-off** notes only
(e.g. "this instance also needs to log request size") -- it's not
persisted anywhere. The persistent spec is what future calls reuse.

**Tracking:** every entry in `state_log.jsonl` includes
`behavior_spec_version` -- a deterministic tag (file mtime + content
hash) of exactly which revision of the `.md` spec was live when that
attempt ran. Given any generated block, you can trace back to the exact
spec text that produced it, even after the spec file has since been
edited further.

## Important: this agent does not certify blocks

A block written to `<output_dir>` (the target app's `blocks/`) is a **candidate**, not a
production-ready block. Certification -- proving it's actually safe and
correct to register in the block catalog, including negative tests and
isolation tests -- is the Framework Testing Agent's job, not this
agent's. Don't wire a candidate block into a live flow without it
passing through that step.

## Known limitation

`self_test_import`'s method-presence check uses `hasattr()`, which
passes if a method is inherited from the base `Block` class even when
the generated subclass never overrides it. Worth tightening post-
hackathon (check the class's own `__dict__` instead), not blocking for
the demo.
