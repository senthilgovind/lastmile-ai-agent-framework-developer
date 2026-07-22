# Behavior Spec: mapper

## Purpose
Generic, spec-driven field transformation block. Reads a
mapping_spec_ref YAML file and transforms envelope.payload from source
shape to target shape -- this is the SAME mapper class reused across
every interface (NEFT, BillPayment, etc.), never interface-specific
code. Already implemented and tested in the working prototype
(mapper.py) -- this spec documents that behavior for future
regeneration/regression, not a new design.

## Behavioral description
- Config's mapping_spec_ref points to a YAML file (e.g.
  mapping_spec_neft.yaml) with a `mappings` list, each entry one of:
  - `{source, target}` -- direct field copy
  - `{source, target, transform}` -- see "Transform resolution" below
  - `{source, target, lookup}` -- e.g. currency_code_table
  - `{constant, target}` -- fixed value, no source field
  - `{custom_service, source_data, target_data}` -- whole-object escape
    hatch, see "Whole-object custom step" below
- target uses dotted-path notation (e.g. "pacs008.msgId") to build
  nested output structure.
- Pipeline block: `handle()` transforms `envelope.payload` and always
  just returns the envelope -- it never references or calls another
  block. (Earlier revisions of this spec required forwarding to a
  `next_block` directly and guarded against forgetting to; that
  concern no longer applies -- see Revision history v5.)

### Transform resolution -- built-in vs custom
A `transform` value is resolved one of two ways, distinguished by prefix:
- `built_in:<name>` (e.g. `built_in:to_decimal`, `built_in:to_upper`)
  -- a GENERIC, reusable transform shipped as part of this block's own
  code. Adding a new built-in is a change to the mapper block itself
  (Framework Developer Agent's job), because it's reusable across every
  interface, not specific to one.
- `custom:<module_path>:<function_name>` (e.g.
  `custom:custom_transforms/neft/settlement_calc.py:compute_settlement_amount`)
  -- an INTERFACE-SPECIFIC function, NOT part of the generic mapper
  block's own codebase. The mapper's job is only to look up and invoke
  it by reference at the given path -- it never contains the custom
  function's logic itself. Writing that custom function is the
  Interface Developer Agent's job (or a human's, for genuinely
  complicated mappings that don't fit the field-list model at all) --
  never the Framework Developer Agent's, since it's interface-specific
  by definition.
- If `transform` has neither prefix, treat as a config error at block
  init -- do not guess which kind was meant.

### Whole-object custom step (escape hatch)
For mappings too complex to express as a field-by-field list (a
developer determining "this interface's logic doesn't fit the generic
model"), a mapping entry may instead be:
```yaml
- custom_service: "custom_transforms/billpayment/complex_fee_logic.py:apply_fee_schedule"
  source_data: "*"    # entire current payload object, not one field
  target_data: "*"    # function returns the entire object to merge into output
```
- The referenced function receives the FULL current payload (or the
  portion already built by prior mapping entries) and returns a full
  object to merge into the output at that point in the mapping list --
  not a single field in, single field out.
- This exists so "the generic mapper block isn't the whole system" --
  when a real interface has logic too intricate for source/target/
  transform/lookup, the escape hatch is an explicit, referenced,
  reviewable file, not a pressure to keep bolting one-off field-level
  features onto the generic mapper block itself.
- The mapper's own code still just does: load reference, call function
  with (source_data, current_output), merge result. It does not know
  or care what the custom function does internally.

### Wire format -- input_format / output_format (optional, default "json")
- Real interfaces vary: some exchange JSON, some exchange XML validated
  against an XSD, and it differs per interface, not per this block's
  design. The field-mapping logic above is IDENTICAL regardless of
  wire format -- only the edges of handle() change.
- `input_format: "xml"` -- envelope.payload arriving is a raw XML
  string; parsed into an internal dict (via stdlib
  xml.etree.ElementTree) before the mapping list is applied.
- `output_format: "xml"` -- after the mapping list builds the output
  dict, it's serialized to an XML string (stdlib ElementTree) instead
  of being left as a dict.
- Default for both is "json" (payload is/stays a plain dict) --
  identical to this block's original behavior, unchanged for any
  interface that doesn't set these keys.
- This block does NOT validate the input or output against an XSD/JSON
  Schema (mandatory fields, cardinality, types) -- that structural
  conformance check is schema-validator's job, kept as a separate block
  so mapper stays a single-purpose, generically reusable transform.
- XML conversion here is structural only (element-per-dotted-path-
  segment) -- it does not attempt namespace-correct or XSD-sequence-
  aware serialization. Known gap for interfaces whose XSD demands exact
  namespace/element-order conformance; not silently faked.

## Assumptions (explicit -- revise if wrong)
- mapping_spec_ref YAML is already validated/well-formed by the time
  this block loads it -- this block does not validate YAML schema
  correctness beyond what's needed to apply it.
- Built-in transforms and lookup tables are a fixed, known set shipped
  with the mapper block (to_decimal, to_upper, currency_code_table,
  etc.) -- adding a new built-in is a deliberate code change to this
  block, not inferred from a spec file.
- Custom transform/custom_service files live under a
  `custom_transforms/<interface_name>/` convention, one folder per
  interface, so it's immediately visible which interface owns which
  custom logic -- never mixed into the generic mapper block's own directory.
- Custom functions are assumed to be pure-ish data transforms (input
  object -> output object). They are still subject to the SAME hard
  boundaries as any block: no hardcoded credentials, no raw networking,
  no TLS/socket handling -- being "custom" does not waive those
  constraints, since custom code still executes in the clearing path.
- Missing source field in the input payload for a field-level mapping
  entry -> the target field is simply omitted from output (not set to
  null/empty string) unless the spec says otherwise.

## Edge cases this block MUST handle
- mapping_spec_ref file missing/unreadable -> fail block init clearly
- Unknown built_in transform or lookup name referenced in the spec ->
  fail block init clearly (do not silently skip that mapping)
- transform value missing the `built_in:`/`custom:` prefix -> fail
  block init clearly, do not guess
- Referenced custom module/function not found at the given path -> fail
  block init clearly, do not defer the failure to handle() time
- Custom function raising an exception at handle() time -> propagate
  clearly with the custom_service reference in the error, so it's
  obvious which interface-specific file is at fault, not the generic
  mapper block
- lookup value not found in the table (e.g. unrecognized currency
  code) -> raise at handle() time with a clear error, do not silently
  pass through the unmapped value

## Non-goals (explicitly out of scope for this block)
- Deciding WHICH mapping_spec to use for a given flow -- that's
  route/flow-spec configuration, not this block's job
- Validating business correctness of the mapping (e.g. "is this the
  right target field for this regulator") -- that's the Interface
  Developer Agent's job when drafting the spec, and the Interface
  Tester Agent's job when validating output
- Writing or containing interface-specific transform logic itself --
  the generic mapper block ONLY knows how to resolve and invoke a
  built_in or custom reference. If you find yourself adding
  interface-specific business logic directly into the mapper block's
  own code to handle "just this one interface's" complicated case,
  that's the escape hatch being used wrong -- it belongs in a
  custom_service file instead, keeping the mapper block itself
  reusable across every interface, per the framework/interface
  boundary in SKILLS.md.

## Revision history
- v1 (2026-07-21): documents the already-working mapper.py implementation
- v2 (2026-07-21): added built_in vs custom transform resolution, and
  the whole-object custom_service escape hatch for mappings too
  complex for the field-list model -- custom logic is always a
  separate, referenced, interface-specific file, never embedded in the
  generic mapper block itself
- v3 (2026-07-22): added optional input_format/output_format
  (json/xml) so the same generic mapper handles interfaces with XML
  wire formats, not just JSON -- structural conversion only, no
  schema-conformance validation (that's the new schema-validator
  block's job, kept separate)
- v4 (2026-07-22): added optional terminal flag so a mapper instance
  can explicitly end a chain (e.g. reshaping a reply into its final
  wire format with nothing after it) -- default false preserves the
  original MUST-forward guard exactly; closes a gap found while
  unblocking an XML-external/JSON-internal interface that needs a
  second mapper after http-egress
- v5 (2026-07-22): migrated from Chain of Responsibility to Pipeline
  (Pipes-and-Filters). Root cause: this block, http-egress, and logger
  had all accumulated sequencing bookkeeping (this block's own v4
  terminal flag; http-egress v2's optional next_block) purely because
  each block was responsible for calling whatever ran after it --
  concerns that belong to an orchestrator, not a transform block. A
  block_enter/block_exit trace (added for a different gap) surfaced
  this directly: it came out fully NESTED instead of sequential,
  because each block's "exit" was mechanically the same event as
  "everything downstream just returned." Fix: this block now
  implements ONLY handle(envelope)->envelope, holds no next_block, and
  the terminal flag is gone entirely -- flow_runtime.py's
  run_pipeline() now owns the ordered block list and calls each
  instance in turn; positioning this mapper last in a flow spec's
  block list is sufficient on its own, no config flag needed on this
  block to express it. Applied identically to http-ingress (now a
  trigger whose handle() is a trivial passthrough; the real per-request
  work calls run_pipeline() directly), http-egress (dropped its
  optional next_block), logger (dropped its terminal flag), and
  schema-validator (dropped its required next_block). No flow spec
  needed to change: flow specs only ever declared block_type/alias/
  config, never wiring directly.
