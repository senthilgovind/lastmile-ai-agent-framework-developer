"""
LastMile.AI -- Framework Developer Agent

Generates block implementations across the full block catalog
(connectors: http-ingress/egress, mq-ingress/egress, sftp-client,
solace-ingress/egress; core: mapper, logger, router).

Connectivity model: ingress blocks own their own listener, egress
blocks own their own outbound connection -- uniformly, no assumption
that nginx or any external component handles this. Forbidden
imports/patterns are scoped PER block_type (see schema_contract.json)
so that e.g. http-ingress legitimately using socket/ssl isn't flagged,
while a mapper block using socket/ssl correctly IS flagged.

Usage:
    python3 agent.py --block-type http-ingress --description "HTTP ingress block, owns its own listener on bind_host/bind_port, single path, optional TLS termination if tls_mode=terminate"
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import urllib.request
import yaml


# ---------------------------------------------------------------------------
# LLM client -- swappable backend, unchanged pattern from developer_agent
# ---------------------------------------------------------------------------

class LLMClient:
    def __init__(self, config: dict):
        self.provider = config["llm"]["provider"]
        self.cfg = config["llm"][self.provider]

    def call(self, system_prompt: str, user_prompt: str) -> str:
        if self.provider == "anthropic":
            return self._call_anthropic(system_prompt, user_prompt)
        elif self.provider == "local_openai_compatible":
            return self._call_local_openai_compatible(system_prompt, user_prompt)
        else:
            raise ValueError(f"Unknown llm provider: {self.provider}")

    def _call_anthropic(self, system_prompt: str, user_prompt: str) -> str:
        api_key = os.environ.get(self.cfg["api_key_env"], "")
        if not api_key:
            raise RuntimeError(f"Set env var {self.cfg['api_key_env']} with your Anthropic API key.")
        payload = {
            "model": self.cfg["model"],
            "max_tokens": self.cfg["max_tokens"],
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        req = urllib.request.Request(
            self.cfg["base_url"],
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
        return "".join(b.get("text", "") for b in data.get("content", []))

    def _call_local_openai_compatible(self, system_prompt: str, user_prompt: str) -> str:
        api_key = os.environ.get(self.cfg["api_key_env"], "")
        payload = {
            "model": self.cfg["model"],
            "max_tokens": self.cfg["max_tokens"],
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(
            self.cfg["base_url"],
            data=json.dumps(payload).encode(),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
        return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------------------
# Framework Developer Agent -- propose / validate / self-test / retry
# ---------------------------------------------------------------------------

class FrameworkDeveloperAgent:
    def __init__(self, config_path="config.yaml"):
        with open(config_path) as f:
            self.config = yaml.safe_load(f)
        with open("schema_contract.json") as f:
            self.schema = json.load(f)
        with open("tools_registry.yaml") as f:
            self.tools = yaml.safe_load(f)
        with open("prompt_template.md") as f:
            self.prompt_template = f.read()
        with open("SKILLS.md") as f:
            self.skills_doc = f.read()

        self.llm = LLMClient(self.config)
        self.max_attempts = self.tools.get("max_attempts", 3)
        self.output_dir = self.config["agent"]["output_dir"]
        self.state_log_path = self.config["agent"]["state_log"]
        os.makedirs(self.output_dir, exist_ok=True)

    def _block_spec(self, block_type: str) -> dict:
        spec = self.schema["block_type_specs"].get(block_type)
        if spec is None:
            valid = ", ".join(self.schema["block_type_specs"].keys())
            raise ValueError(f"Unknown block_type '{block_type}'. Valid types: {valid}")
        return spec

    def _load_behavior_spec(self, block_type: str) -> tuple[str, str]:
        """
        Loads the PERSISTENT behavior spec for this block_type from
        block_behavior_specs/<block_type>.md. This is where "how should
        it behave / what are the assumptions / what edge cases matter"
        lives across calls -- NOT retyped each time via --description.

        Returns (spec_text, spec_version_tag) so the version actually
        used can be recorded in state_log.jsonl for traceability: you
        can always answer "which spec was live when this block was
        generated" by reading the attempt's logged spec_version.
        """
        path = os.path.join("block_behavior_specs", f"{block_type}.md")
        if not os.path.exists(path):
            print(f"  [warning] no behavior spec found at {path} -- "
                  f"copy block_behavior_specs/_TEMPLATE.md to fill one in. "
                  f"Proceeding with --description only for this call.")
            return "(none on file yet -- see block_behavior_specs/_TEMPLATE.md)", "none"

        with open(path) as f:
            text = f.read()
        # version tag = mtime + short deterministic content hash, so
        # state_log can pin exactly which revision of the spec produced
        # a given generated block, stable across process restarts.
        # NOTE: Python's built-in hash() is randomized per-process by
        # design -- must use hashlib here, not hash(), or this tag
        # would silently change every run even for an unchanged file.
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path)).isoformat()
        content_hash = hashlib.sha256(text.encode()).hexdigest()[:8]
        return text, f"{mtime}-{content_hash}"

    # -- skill: generate_block_code -----------------------------------
    def generate_block_code(self, block_type: str, description: str, retry_feedback: str = "") -> dict:
        spec = self._block_spec(block_type)
        behavior_spec_text, behavior_spec_version = self._load_behavior_spec(block_type)
        self._last_behavior_spec_version = behavior_spec_version  # picked up by build_block for logging

        system_prompt = (
            "You are the Framework Developer Agent described below. Follow these "
            "skill boundaries exactly.\n\n" + self.skills_doc
        )
        user_prompt = self.prompt_template.format(
            target_language=self.tools.get("target_language", "python"),
            block_interface_contract=json.dumps(self.schema["block_interface_contract"], indent=2),
            block_type=block_type,
            block_type_config_keys=json.dumps(spec["required_config_keys"]),
            block_behavior_spec=behavior_spec_text,
            constraints=json.dumps({
                "forbidden_imports": spec["forbidden_imports"],
                "forbidden_patterns": spec["forbidden_patterns"],
                "notes": spec["notes"],
            }, indent=2),
            allowed_dependencies=json.dumps(spec["allowed_dependencies"]),
            response_schema=json.dumps(self.schema["response_envelope"], indent=2),
            block_description=(description if description.strip()
                                else "(none -- behavior spec above covers this block type)"),
            reference_code_snippets="(none provided in this hackathon-scope run)",
            retry_feedback_section=(f"PREVIOUS ATTEMPT FAILED: {retry_feedback}" if retry_feedback else ""),
        )
        raw = self.llm.call(system_prompt, user_prompt).strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            raw = raw[raw.find("\n") + 1:]
        return json.loads(raw)

    # -- skill: validate_syntax -----------------------------------------
    def validate_syntax(self, code: str) -> tuple[bool, str]:
        try:
            compile(code, "<generated>", "exec")
            return True, ""
        except SyntaxError as e:
            return False, f"SyntaxError: {e}"

    # -- skill: self_test_import (forbidden imports/patterns scoped per block_type) --
    def self_test_import(self, code: str, class_name: str, block_type: str) -> tuple[bool, str]:
        spec = self._block_spec(block_type)

        # Generated blocks import their shared Block/Envelope contract from
        # block_runtime.py in the target app (one directory above output_dir),
        # not from a copy bundled in this repo -- make that importable here
        # too, or every candidate would fail self-test on that import alone.
        target_app_dir = os.path.dirname(os.path.abspath(self.output_dir))
        if target_app_dir not in sys.path:
            sys.path.insert(0, target_app_dir)

        namespace = {}
        try:
            exec(code, namespace)
        except Exception as e:
            return False, f"Import/exec error: {e}"

        cls = namespace.get(class_name)
        if cls is None:
            return False, f"Class {class_name} not found in generated code"

        for method in self.schema["block_interface_contract"]["required_methods"]:
            if not hasattr(cls, method["name"]):
                return False, f"Missing required method: {method['name']}"

        for forbidden in spec["forbidden_imports"]:
            if f"import {forbidden}" in code:
                return False, f"Forbidden import for block_type '{block_type}': {forbidden}"
        for pattern in spec["forbidden_patterns"]:
            if pattern.lower() in code.lower():
                return False, f"Forbidden pattern found: {pattern}"

        return True, ""

    # -- capability: register_block --------------------------------------
    def _register_block(self, block_type: str, file_name: str, class_name: str) -> None:
        """
        Updates block_registry.yaml (next to block_runtime.py, one
        directory above output_dir) so flow_runtime.py's generic
        per-interface flow-spec loader can find this block_type by name
        alone. This is what makes "add an interface" mean "write a flow
        spec YAML" (Interface Developer Agent's job), not "write new
        Python wiring code" -- every block this agent successfully
        writes registers itself here.
        """
        target_app_dir = os.path.dirname(os.path.abspath(self.output_dir))
        registry_path = os.path.join(target_app_dir, "block_registry.yaml")

        registry = {}
        if os.path.exists(registry_path):
            with open(registry_path) as f:
                registry = yaml.safe_load(f) or {}

        module_name = os.path.splitext(file_name)[0]
        blocks_package = os.path.basename(os.path.abspath(self.output_dir))
        registry[block_type] = {"module": f"{blocks_package}.{module_name}", "class_name": class_name}

        with open(registry_path, "w") as f:
            yaml.safe_dump(registry, f, sort_keys=True)

    # -- skill: record_attempt -----------------------------------------
    def record_attempt(self, block_type, attempt_num, status, reason, file_name=None, spec_version=None):
        entry = {
            "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
            "block_type": block_type,
            "attempt": attempt_num,
            "status": status,
            "reason": reason,
            "file_name": file_name,
            "behavior_spec_version": spec_version,  # traces which spec revision produced this attempt
        }
        with open(self.state_log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")

    # -- orchestration loop: propose -> validate -> self-test -> retry --
    def build_block(self, block_type: str, description: str) -> dict:
        self._block_spec(block_type)  # validates block_type up front, fails fast
        self._last_behavior_spec_version = None

        feedback = ""
        for attempt in range(1, self.max_attempts + 1):
            print(f"[attempt {attempt}/{self.max_attempts}] generating {block_type}...")
            try:
                candidate = self.generate_block_code(block_type, description, feedback)
            except Exception as e:
                self.record_attempt(block_type, attempt, "fail", f"LLM call error: {e}",
                                     spec_version=self._last_behavior_spec_version)
                feedback = str(e)
                continue

            spec_version = self._last_behavior_spec_version

            if candidate.get("status") == "needs_review":
                self.record_attempt(block_type, attempt, "needs_review", candidate.get("notes", ""),
                                     spec_version=spec_version)
                print(f"  -> agent flagged for human review: {candidate.get('notes')}")
                return candidate

            code = candidate["code"]
            ok, reason = self.validate_syntax(code)
            if not ok:
                self.record_attempt(block_type, attempt, "fail", reason, spec_version=spec_version)
                feedback = reason
                print(f"  -> failed syntax: {reason}")
                continue

            ok, reason = self.self_test_import(code, candidate["class_name"], block_type)
            if not ok:
                self.record_attempt(block_type, attempt, "fail", reason, spec_version=spec_version)
                feedback = reason
                print(f"  -> failed self-test: {reason}")
                continue

            file_path = os.path.join(self.output_dir, candidate["file_name"])
            with open(file_path, "w") as f:
                f.write(code)
            self._register_block(block_type, candidate["file_name"], candidate["class_name"])
            self.record_attempt(block_type, attempt, "pass", "", candidate["file_name"], spec_version=spec_version)
            print(f"  -> PASS (candidate, not yet certified). Written to {file_path}")
            print(f"  -> generated using behavior_spec_version: {spec_version}")
            print("  -> NOTE: this is a CANDIDATE block. Certification for production "
                  "use is the Framework Testing Agent's job, not this agent's.")
            return candidate

        self.record_attempt(block_type, self.max_attempts, "fail", "max attempts exhausted")
        return {"status": "needs_review", "notes": "max attempts exhausted, needs human review"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--block-type", required=True,
                         help="One of: http-ingress, http-egress, mq-ingress, mq-egress, "
                              "sftp-client, solace-ingress, solace-egress, mapper, logger, router")
    parser.add_argument("--description", default="",
                         help="Optional, call-specific notes ONLY -- e.g. 'this instance also "
                              "needs to log request size'. Do NOT restate what's already in "
                              "block_behavior_specs/<block_type>.md -- that's loaded automatically. "
                              "Leave blank if the persistent spec already covers everything.")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    agent = FrameworkDeveloperAgent(config_path=args.config)
    result = agent.build_block(args.block_type, args.description)
    print(json.dumps(result, indent=2))
