# Behavior Spec: schema-validator

## Purpose
Structural-conformance check, separate from mapper's field-transform
job. Given an XSD or JSON Schema reference, confirms envelope.payload
has every mandatory field, correct types, and correct cardinality
before letting it continue down the chain -- e.g. confirming an
inbound XML message actually satisfies the regulator's XSD before
mapper touches it, or confirming mapper's output actually satisfies
the target schema before egress sends it out.

## Behavioral description
- Pipeline block, same shape as logger: validates, then returns the
  envelope unchanged. Never mutates payload -- reshaping is mapper's
  job, not this block's -- and never references or calls another
  block; flow_runtime.py's orchestrator owns what runs before/after.
- schema_type: "xsd" -- payload is expected to be a raw XML string;
  validated via the xmlschema library (stdlib has no XSD validator).
- schema_type: "json_schema" -- payload is expected to be a dict;
  validated via the jsonschema library.
- Can sit anywhere in a flow spec's block list -- typically right after
  an ingress (validate what arrived) and/or right before an egress
  (validate what's about to be sent), per interface need.

## Assumptions (explicit -- revise if wrong)
- schema_ref points to a single schema file already on disk at block
  init time -- this block does not fetch/refresh schemas at runtime.
- One block instance validates against exactly ONE schema and one
  schema_type. Validating input against one schema and output against
  another in the same flow means two schema-validator instances in the
  flow spec, not one instance handling both.
- The XSD/JSON Schema file itself is the interface-specific artifact
  (Interface Developer Agent's job to write/maintain), same as
  mapping_spec_ref -- this block only knows how to load and apply
  whatever schema_ref points to.

## Edge cases this block MUST handle
- schema_ref file missing/unreadable -> fail block init clearly, same
  as mapper's mapping_spec_ref requirement
- Malformed schema file itself (invalid XSD/JSON Schema syntax) -> fail
  block init clearly, do not defer to handle() time
- Payload fails validation (missing mandatory field, wrong type,
  cardinality violation) -> raise at handle() time with a clear error
  naming the specific violated rule/path, not a generic "invalid" message

## Non-goals (explicitly out of scope for this block)
- Transforming/reshaping payload to fix validation failures -- that's
  mapper's job; this block only reports conformance, it never repairs data
- XML<->dict conversion -- mapper owns that (input_format/output_format);
  this block validates whatever representation it's handed (raw XML
  string for schema_type: xsd, dict for schema_type: json_schema)
- Deciding WHICH schema applies to a given flow -- that's flow-spec
  configuration (Interface Developer Agent's job), not this block's

## Revision history
- v1 (2026-07-22): initial spec
- v2 (2026-07-22): migrated from Chain of Responsibility (required
  next_block/set_next_block, called directly) to Pipeline: handle()
  now always just returns the envelope. flow_runtime.py's orchestrator
  owns sequencing -- see mapper.md's v5 note for the full rationale.
