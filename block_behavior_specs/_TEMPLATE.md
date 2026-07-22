# Behavior Spec: <block_type>

Copy this file to <block_type>.md in this same folder and fill it in.
This is the persistent, versioned source of truth for BEHAVIOR --
structural config keys stay in schema_contract.json.

## Purpose
(one or two sentences -- what does this block do, in plain terms)

## Behavioral description
(how it actually behaves -- ordering guarantees, sync vs async,
timeout behavior, retry behavior, anything a developer reading this
6 months from now would need to know that isn't obvious from the code)

## Assumptions (explicit -- revise if wrong)
(anything you're assuming true about the environment/requirement that
isn't verified elsewhere -- these are exactly the things that cause
review-comment surprises later if left unstated)

## Edge cases this block MUST handle
(list them -- malformed input, downstream failure, timeout, empty
payload, whatever applies to this block_type)

## Non-goals (explicitly out of scope for this block)
(what this block should NOT try to do, even if it could -- keeps scope
creep out of generated code)

## Revision history
- v1 (YYYY-MM-DD): initial spec
