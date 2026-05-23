#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validator.py
------------
Validates request YAML files before the router processes them.

Checks:
  - Required fields are present
  - env is one of the allowed values
  - cloud is one of the allowed values
  - kind is not empty
  - instance is not empty
  - inputs is a dictionary
  - project exists in project-map.yml
  - cloud + env combination exists in project-map.yml
  - kind exists in module-catalog.json for the specified cloud

Exit codes:
  0 = valid
  1 = validation error
"""

import json
import os
import sys
from typing import Any, Dict

try:
    import yaml
except ModuleNotFoundError:
    print("[validator] ERROR: PyYAML not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)


# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────

ALLOWED_ENVS   = {"dev", "qa", "uat", "preprod", "prod", "sandbox", "poc"}
ALLOWED_CLOUDS = {"azure", "aws", "gcp"}

REQUIRED_FIELDS = ["project", "env", "cloud", "kind", "instance"]


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def fail(message: str) -> None:
    """Print error message and exit with code 1."""
    print(f"[validator] ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def load_yaml(path: str) -> Dict[str, Any]:
    """Load and parse a YAML file."""
    if not os.path.isfile(path):
        fail(f"File not found: {path}")
    with open(path, "r") as f:
        try:
            return yaml.safe_load(f) or {}
        except yaml.YAMLError as e:
            fail(f"Invalid YAML in {path}: {e}")


def load_json(path: str) -> Dict[str, Any]:
    """Load and parse a JSON file."""
    if not os.path.isfile(path):
        fail(f"File not found: {path}")
    with open(path, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            fail(f"Invalid JSON in {path}: {e}")


# ─────────────────────────────────────────────
# Validation functions
# ─────────────────────────────────────────────

def validate_required_fields(data: Dict[str, Any], filepath: str) -> None:
    """Check all required fields are present and not empty."""
    for field in REQUIRED_FIELDS:
        value = data.get(field)
        if not value or not str(value).strip():
            fail(f"{filepath}: missing or empty required field '{field}'")


def validate_env(data: Dict[str, Any], filepath: str) -> None:
    """Check env is one of the allowed values."""
    env = str(data.get("env", "")).strip().lower()
    if env not in ALLOWED_ENVS:
        fail(
            f"{filepath}: invalid env '{env}'. "
            f"Allowed values: {', '.join(sorted(ALLOWED_ENVS))}"
        )


def validate_cloud(data: Dict[str, Any], filepath: str) -> None:
    """Check cloud is one of the allowed values."""
    cloud = str(data.get("cloud", "")).strip().lower()
    if cloud not in ALLOWED_CLOUDS:
        fail(
            f"{filepath}: invalid cloud '{cloud}'. "
            f"Allowed values: {', '.join(sorted(ALLOWED_CLOUDS))}"
        )


def validate_inputs(data: Dict[str, Any], filepath: str) -> None:
    """Check inputs field is a dictionary if present."""
    inputs = data.get("inputs")
    if inputs is not None and not isinstance(inputs, dict):
        fail(f"{filepath}: 'inputs' must be a dictionary (key: value pairs)")


def validate_metadata(data: Dict[str, Any], filepath: str) -> None:
    """Check metadata field is a dictionary if present."""
    metadata = data.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        fail(f"{filepath}: 'metadata' must be a dictionary (key: value pairs)")


def validate_project_exists(
    data: Dict[str, Any],
    project_map: Dict[str, Any],
    filepath: str
) -> None:
    """Check project exists in project-map.yml."""
    project = str(data.get("project", "")).strip()
    if project not in project_map:
        known = ", ".join(sorted(project_map.keys()))
        fail(
            f"{filepath}: project '{project}' not found in project-map.yml. "
            f"Known projects: {known}"
        )


def validate_cloud_env_exists(
    data: Dict[str, Any],
    project_map: Dict[str, Any],
    filepath: str
) -> None:
    """Check cloud + env combination exists in project-map.yml for this project."""
    project = str(data.get("project", "")).strip()
    cloud   = str(data.get("cloud",   "")).strip().lower()
    env     = str(data.get("env",     "")).strip().lower()

    project_entry = project_map.get(project, {})

    if cloud not in project_entry:
        known_clouds = ", ".join(sorted(project_entry.keys()))
        fail(
            f"{filepath}: cloud '{cloud}' not configured for project '{project}' "
            f"in project-map.yml. Configured clouds: {known_clouds}"
        )

    cloud_entry = project_entry[cloud]
    if env not in cloud_entry:
        known_envs = ", ".join(sorted(cloud_entry.keys()))
        fail(
            f"{filepath}: env '{env}' not configured for project '{project}' "
            f"on cloud '{cloud}' in project-map.yml. Configured envs: {known_envs}"
        )


def validate_kind_exists(
    data: Dict[str, Any],
    catalog: Dict[str, Any],
    filepath: str
) -> None:
    """Check kind exists in module-catalog.json for the specified cloud."""
    cloud = str(data.get("cloud", "")).strip().lower()
    kind  = str(data.get("kind",  "")).strip().lower().replace("-", "_")

    cloud_catalog = catalog.get(cloud, {})
    if not cloud_catalog:
        fail(
            f"{filepath}: cloud '{cloud}' has no modules defined "
            f"in module-catalog.json"
        )

    if kind not in cloud_catalog:
        known_kinds = ", ".join(sorted(cloud_catalog.keys()))
        fail(
            f"{filepath}: kind '{kind}' not found in module-catalog.json "
            f"for cloud '{cloud}'. Known kinds: {known_kinds}"
        )


# ─────────────────────────────────────────────
# Main validation function
# ─────────────────────────────────────────────

def validate(
    request_file: str,
    project_map_file: str,
    catalog_file: str
) -> Dict[str, Any]:
    """
    Run all validations on a request YAML file.

    Returns the parsed request data if valid.
    Exits with code 1 if any validation fails.
    """
    print(f"[validator] Validating: {request_file}")

    # Load files
    data        = load_yaml(request_file)
    project_map = load_yaml(project_map_file)
    catalog     = load_json(catalog_file)

    # Run validations in order
    validate_required_fields(data, request_file)
    validate_env(data, request_file)
    validate_cloud(data, request_file)
    validate_inputs(data, request_file)
    validate_metadata(data, request_file)
    validate_project_exists(data, project_map, request_file)
    validate_cloud_env_exists(data, project_map, request_file)
    validate_kind_exists(data, catalog, request_file)

    print(f"[validator] ✓ {request_file} is valid")
    return data


# ─────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Validate a Provio request YAML file"
    )
    parser.add_argument(
        "--request-file",
        required=True,
        help="Path to the request YAML file"
    )
    parser.add_argument(
        "--project-map",
        required=True,
        help="Path to ops/project-map.yml"
    )
    parser.add_argument(
        "--catalog-file",
        required=True,
        help="Path to catalog/module-catalog.json"
    )
    args = parser.parse_args()

    validate(
        request_file=args.request_file,
        project_map_file=args.project_map,
        catalog_file=args.catalog_file
    )