# Behavior Spec: sftp-client

## Purpose
Transfers files to/from a remote SFTP server -- used for batch-style
interfaces where the legacy system exchanges files rather than
real-time messages (e.g. end-of-day batch clearing files).

## Behavioral description
- Owns its own SFTP session/connection handling -- see SKILLS.md
  connectivity model.
- mode determines direction: "read" (download/poll for files matching
  a pattern) or "write" (upload the envelope's payload as a file) --
  this block_type is bidirectional via config, unlike the split
  ingress/egress naming used for HTTP/MQ/Solace. Validate mode is
  either "read" or "write" at init, reject anything else.
- For mode "read": envelope.payload becomes the file contents (as
  text, or base64 if binary -- document which in generated code).
- For mode "write": envelope.payload is written as the remote file's
  contents at remote_path.

## Assumptions (explicit -- revise if wrong)
- Uses paramiko for the SFTP session (no native binary client
  dependency the way pymqi has, so this is comparatively low-friction).
- creds_ref may resolve to either a password or a key-based credential
  -- the block should support both, not assume password-only.
- remote_path for "read" mode may include a glob-style pattern (e.g.
  "*.txt") for polling; for "write" mode it's a single exact target path.
- No local filesystem caching/staging assumed -- transfers happen
  directly to/from the remote path each call.

## Edge cases this block MUST handle
- Remote host unreachable / auth failure -> fail clearly at connection
  time, not partway through a transfer
- mode "read" finds zero matching files -> this is a normal "nothing
  to process" outcome, not an error; return the envelope as-is (or with
  an empty payload, document which choice was made) -- Pipeline block,
  never calls another block itself regardless
- Partial transfer / connection drop mid-transfer -> do not leave a
  partially-written remote file if avoidable (write to a temp remote
  name and rename on completion, if the SFTP server supports it)
- File already exists at remote_path in "write" mode -> fail rather
  than silently overwrite, unless config explicitly allows overwrite

## Non-goals (explicitly out of scope for this block)
- Scheduling/polling interval logic -- this block performs one
  transfer attempt per handle() call; scheduling is the caller's job
- Compression/encryption of file contents beyond what SFTP itself
  provides

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single-file transfer per call
- v2 (2026-07-22): clarified Pipeline execution model (this block_type
  was never actually generated, so this is a spec correction, not a
  code migration) -- see block_behavior_specs/mapper.md's v5 entry
