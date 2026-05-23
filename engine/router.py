#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
router.py
---------
Core Provio engine. Converts a validated and resolved request
into an OpenTofu/Terraform JSON configuration file.

Flow:
  1. Reads request YAML files (targeted or full reconcile)
  2. Validates each request via validator.py
  3. Resolves project + network details via resolver.py
  4. Looks up module source URL from module-catalog.json
  5. Generates a .auto.tf.json file per resource
  6. Writes sidecar files alongside each .auto.tf.json:
       *.cloud   — target cloud (azure | aws | gcp)
       *.sub     — Azure subscription ID (Azure only)
       *.key     — full OpenTofu state key with __PREFIX__ placeholder

State key format:
  __PREFIX__/<env>/<kind>/<resource-name>.tfstate

Typical usage:
  python router.py \
    --request-glob  "requests/provision/**/*.yml" \
    --project-map   "ops/project-map.yml" \
    --network-map   "ops/network-map.yml" \
    --catalog-file  "catalog/module-catalog.json" \
    --tf-root       "infra" \
    --changed-files ".changed_requests.txt"

Exit codes:
  0 = success
  1 = error
"""

import argparse
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Set

try:
    import yaml
except ModuleNotFoundError:
    print("[router] ERROR: PyYAML not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

# Import Provio engine modules
sys.path.insert(0, os.path.dirname(__file__))
from validator import validate
from resolver  import resolve


# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────

ALLOWED_ENVS   = {"dev", "qa", "uat", "preprod", "prod", "sandbox", "poc"}
ALLOWED_CLOUDS = {"azure", "aws", "gcp"}

# Normalize kind aliases — users may write key-vault or keyvault
KIND_ALIASES: Dict[str, str] = {
    "resource-group":       "resource_group",
    "resourcegroup":        "resource_group",
    "resource_group":       "resource_group",

    "key-vault":            "key_vault",
    "keyvault":             "key_vault",
    "key_vault":            "key_vault",

    "storage-account":      "storage_account",
    "storageaccount":       "storage_account",
    "storage_account":      "storage_account",

    "storage-container":    "storage_container",
    "storagecontainer":     "storage_container",
    "storage_container":    "storage_container",

    "virtual-network":      "virtual_network",
    "virtualnetwork":       "virtual_network",
    "virtual_network":      "virtual_network",

    "keyvault-permissions": "keyvault_permissions",
    "keyvault_permissions": "keyvault_permissions",

    "storage-permissions":  "storage_permissions",
    "storage_permissions":  "storage_permissions",

    "s3-bucket":            "s3_bucket",
    "s3bucket":             "s3_bucket",
    "s3_bucket":            "s3_bucket",

    "iam-role":             "iam_role",
    "iam_role":             "iam_role",

    "storage-bucket":       "storage_bucket",
    "storage_bucket":       "storage_bucket",

    "vpc-network":          "vpc_network",
    "vpc_network":          "vpc_network",

    "compute-instance":     "compute_instance",
    "compute_instance":     "compute_instance",

    "cloud-sql":            "cloud_sql",
    "cloud_sql":            "cloud_sql",
}


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def fail(message: str) -> None:
    print(f"[router] ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def load_json(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        fail(f"File not found: {path}")
    with open(path, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            fail(f"Invalid JSON in {path}: {e}")


def normalize_kind(kind_raw: str) -> str:
    """Normalize kind to a standard underscore format."""
    key = kind_raw.strip().lower().replace(" ", "_")
    return KIND_ALIASES.get(key, key)


def load_changed_files(path: str) -> Optional[Set[str]]:
    """
    Load list of changed files from a newline-delimited file.
    Returns None if path is empty or file does not exist (full reconcile mode).
    """
    if not path or not os.path.isfile(path):
        return None
    with open(path, "r") as f:
        lines = {line.strip() for line in f if line.strip()}
    return lines or None


def read_requests_by_glob(pattern: str) -> List[str]:
    """Find all request YAML files matching a glob pattern."""
    files = glob.glob(pattern, recursive=True)
    return sorted(files)


# ─────────────────────────────────────────────
# Resource name generation
# ─────────────────────────────────────────────

def generate_resource_name(context: Dict[str, Any]) -> str:
    """
    Generate a unique resource name from context.

    Format: <project>-<env>-<kind>-<instance>
    Example: payments-dev-key-vault-01

    Each cloud/module may apply its own naming convention on top of this.
    The name is passed to the module as a base identifier.
    """
    project  = context["project"].lower().replace("_", "-")
    env      = context["env"].lower()
    kind     = context["kind"].lower().replace("_", "-")
    instance = str(context["instance"]).strip().zfill(2)

    return f"{project}-{env}-{kind}-{instance}"


# ─────────────────────────────────────────────
# OpenTofu JSON generation
# ─────────────────────────────────────────────

def build_module_inputs(context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build the full set of inputs to pass to the OpenTofu module.

    Merges:
      - Auto-injected project fields (location, cost_center, tags etc.)
      - Auto-injected network fields (subnet, vnet, vpc etc.)
      - User-supplied inputs from the request YAML
      - Resource name

    User inputs always take precedence over auto-injected values,
    allowing overrides when needed.
    """
    cloud = context["cloud"]

    # Start with auto-injected base inputs
    inputs: Dict[str, Any] = {
        "environment":  context["env"],
        "location":     context["location"],
        "cost_center":  context["cost_center"],
        "business_unit": context["business_unit"],
        "tags":         context.get("tags", {}),
        "name":         generate_resource_name(context),
    }

    # Inject cloud-specific project fields
    if cloud == "azure":
        inputs["resource_group_name"] = context.get("resource_group_name", "")
        inputs["subscription"]        = context.get("subscription", "")

    elif cloud == "aws":
        inputs["account_id"] = context.get("account_id", "")

    elif cloud == "gcp":
        inputs["project_id"] = context.get("project_id", "")

    # Inject network fields (flattened from network dict)
    network = context.get("network", {})
    for key, value in network.items():
        inputs[key] = value

    # Merge user-supplied inputs last — user can override anything
    user_inputs = context.get("inputs", {}) or {}
    inputs.update(user_inputs)

    return inputs


def build_tf_json(
    module_name:   str,
    module_source: str,
    inputs:        Dict[str, Any]
) -> Dict[str, Any]:
    """
    Build the OpenTofu/Terraform JSON module block.

    Output format:
    {
      "module": {
        "<module_name>": {
          "source": "<module_source>",
          "<input_key>": "<input_value>",
          ...
        }
      }
    }
    """
    block: Dict[str, Any] = {
        "module": {
            module_name: {
                "source": module_source,
                **inputs
            }
        }
    }
    return block


def build_state_key(prefix_placeholder: str, context: Dict[str, Any]) -> str:
    """
    Build the OpenTofu state key for this resource.

    Format: __PREFIX__/<env>/<kind>/<resource-name>.tfstate
    The __PREFIX__ placeholder is replaced at pipeline runtime
    with the actual tower prefix.
    """
    env           = context["env"]
    kind          = context["kind"]
    resource_name = generate_resource_name(context)
    return f"{prefix_placeholder}/{env}/{kind}/{resource_name}.tfstate"


# ─────────────────────────────────────────────
# File writing
# ─────────────────────────────────────────────

def write_tf_json(
    output_dir: str,
    filename:   str,
    tf_block:   Dict[str, Any]
) -> None:
    """Write the OpenTofu JSON file."""
    path = os.path.join(output_dir, filename)
    with open(path, "w") as f:
        json.dump(tf_block, f, indent=2)
    print(f"[router] Written: {path}")


def write_sidecar(output_dir: str, base_name: str, ext: str, content: str) -> None:
    """Write a sidecar file alongside the OpenTofu JSON."""
    path = os.path.join(output_dir, f"{base_name}.{ext}")
    with open(path, "w") as f:
        f.write(content.strip())
    print(f"[router] Written sidecar: {path}")


# ─────────────────────────────────────────────
# Process a single request
# ─────────────────────────────────────────────

def process_request(
    request_file:     str,
    project_map_file: str,
    network_map_file: str,
    catalog:          Dict[str, Any],
    tf_root:          str
) -> None:
    """
    Process a single request YAML file end to end:
      1. Validate
      2. Resolve
      3. Look up module
      4. Generate OpenTofu JSON + sidecar files
    """
    print(f"\n{'━' * 50}")
    print(f"[router] Processing: {request_file}")

    # Step 1 — Validate
    request_data = validate(
        request_file=request_file,
        project_map_file=project_map_file,
        catalog_file=os.path.join(os.path.dirname(__file__), "..", "catalog", "module-catalog.json")
        if not os.path.isabs(request_file) else request_file
    )

    # Normalize kind
    kind_raw = str(request_data.get("kind", "")).strip()
    kind     = normalize_kind(kind_raw)
    request_data["kind"] = kind

    cloud = str(request_data.get("cloud", "")).strip().lower()

    # Step 2 — Resolve
    context = resolve(
        request=request_data,
        project_map_file=project_map_file,
        network_map_file=network_map_file
    )

    # Step 3 — Look up module source
    cloud_catalog = catalog.get(cloud, {})
    module_source = cloud_catalog.get(kind)
    if not module_source:
        fail(
            f"{request_file}: module source not found for "
            f"cloud '{cloud}' / kind '{kind}' in module-catalog.json"
        )

    # Step 4 — Generate names
    resource_name = generate_resource_name(context)
    module_name   = f"{cloud}__{context['env']}__{kind}__{resource_name}"

    # Clean module name for OpenTofu (no hyphens allowed in module names)
    module_name_clean = re.sub(r"[^a-zA-Z0-9_]", "_", module_name)

    # Step 5 — Build OpenTofu JSON
    inputs   = build_module_inputs(context)
    tf_block = build_tf_json(module_name_clean, module_source, inputs)

    # Step 6 — Determine output directory and filename
    env           = context["env"]
    base_filename = f"{env}__{kind}__{resource_name}"
    tf_filename   = f"{base_filename}.auto.tf.json"

    ensure_dir(tf_root)

    # Step 7 — Write OpenTofu JSON
    write_tf_json(tf_root, tf_filename, tf_block)

    # Step 8 — Write sidecar files
    # .cloud — target cloud
    write_sidecar(tf_root, base_filename, "cloud", cloud)

    # .key — state key with placeholder
    state_key = build_state_key("__PREFIX__", context)
    write_sidecar(tf_root, base_filename, "key", state_key)

    # .sub — Azure subscription (Azure only)
    if cloud == "azure":
        subscription = context.get("subscription", "")
        if subscription:
            write_sidecar(tf_root, base_filename, "sub", subscription)

    print(f"[router] ✓ Done: {resource_name}")


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Provio Router — converts request YAMLs to OpenTofu JSON"
    )
    parser.add_argument(
        "--request-glob",
        required=True,
        help="Glob pattern for request YAML files (e.g. 'requests/provision/**/*.yml')"
    )
    parser.add_argument(
        "--project-map",
        required=True,
        help="Path to ops/project-map.yml"
    )
    parser.add_argument(
        "--network-map",
        required=True,
        help="Path to ops/network-map.yml"
    )
    parser.add_argument(
        "--catalog-file",
        required=True,
        help="Path to catalog/module-catalog.json"
    )
    parser.add_argument(
        "--tf-root",
        required=True,
        help="Directory to write OpenTofu JSON files into (e.g. 'infra')"
    )
    parser.add_argument(
        "--changed-files",
        default="",
        help=(
            "Path to a newline-delimited file listing changed YAML paths. "
            "When provided, only those files are processed (targeted mode). "
            "When omitted, all glob-matched files are processed (full reconcile)."
        )
    )
    args = parser.parse_args()

    # Load catalog
    catalog = load_json(args.catalog_file)

    # Determine which files to process
    changed_files: Optional[Set[str]] = load_changed_files(args.changed_files)

    if changed_files is not None:
        # Targeted mode — only process changed files
        print(f"[router] Targeted mode: {len(changed_files)} changed file(s)")
        req_files = [f for f in sorted(changed_files) if os.path.isfile(f)]
        skipped   = len(changed_files) - len(req_files)
        if skipped:
            print(f"[router] Skipped {skipped} path(s) not on disk (may be deleted)")
    else:
        # Full reconcile mode — process all matching files
        print("[router] Full reconcile mode: processing all request files")
        req_files = read_requests_by_glob(args.request_glob)

    if not req_files:
        print("[router] No request files to process. Nothing to do.")
        return

    print(f"[router] Processing {len(req_files)} request file(s)")

    errors: List[str] = []

    for rf in req_files:
        try:
            process_request(
                request_file=rf,
                project_map_file=args.project_map,
                network_map_file=args.network_map,
                catalog=catalog,
                tf_root=args.tf_root
            )
        except SystemExit:
            errors.append(rf)

    print(f"\n{'━' * 50}")
    if errors:
        print(f"[router] FAILED: {len(errors)} file(s) had errors:")
        for e in errors:
            print(f"  ✗ {e}")
        sys.exit(1)
    else:
        print(f"[router] ✓ All {len(req_files)} request(s) processed successfully")


if __name__ == "__main__":
    main()