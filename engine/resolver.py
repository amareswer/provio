#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
resolver.py
-----------
Resolves project and network details from mapping files.

Given a validated request YAML, the resolver:
  1. Looks up project details from project-map.yml
     (subscription/account_id/project_id, resource_group, location, cost_center, tags)
  2. Looks up network details from network-map.yml
     (subnet, vnet, vpc, security groups etc.)
  3. Returns a merged context dictionary ready for the router

Lookup paths:
  project_map[project][cloud][env]
  network_map[project][cloud][location][env][kind] → fallback to [default]

Exit codes:
  0 = success
  1 = resolution error
"""

import os
import sys
from typing import Any, Dict, Optional

try:
    import yaml
except ModuleNotFoundError:
    print("[resolver] ERROR: PyYAML not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def fail(message: str) -> None:
    """Print error message and exit with code 1."""
    print(f"[resolver] ERROR: {message}", file=sys.stderr)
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


# ─────────────────────────────────────────────
# Project resolution
# ─────────────────────────────────────────────

def resolve_project(
    project:     str,
    cloud:       str,
    env:         str,
    project_map: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Look up project details from project-map.yml.

    Returns a flat dictionary with all project-level details.
    """
    try:
        entry = project_map[project][cloud][env]
    except KeyError:
        fail(
            f"Cannot resolve project '{project}' / cloud '{cloud}' / env '{env}' "
            f"in project-map.yml. Check that this combination is configured."
        )

    # Build a clean project context
    context: Dict[str, Any] = {
        "project":       project,
        "cloud":         cloud,
        "env":           env,
        "location":      entry.get("location", ""),
        "cost_center":   str(entry.get("cost_center", "")),
        "business_unit": entry.get("business_unit", ""),
        "tags":          entry.get("tags", {}),
    }

    # Cloud-specific fields
    if cloud == "azure":
        context["subscription"]         = entry.get("subscription", "")
        context["resource_group_name"]  = entry.get("resource_group_name", "")

        if not context["subscription"]:
            fail(
                f"project-map.yml: missing 'subscription' for "
                f"project '{project}' / cloud 'azure' / env '{env}'"
            )
        if not context["resource_group_name"]:
            fail(
                f"project-map.yml: missing 'resource_group_name' for "
                f"project '{project}' / cloud 'azure' / env '{env}'"
            )

    elif cloud == "aws":
        context["account_id"] = str(entry.get("account_id", ""))

        if not context["account_id"]:
            fail(
                f"project-map.yml: missing 'account_id' for "
                f"project '{project}' / cloud 'aws' / env '{env}'"
            )

    elif cloud == "gcp":
        context["project_id"] = entry.get("project_id", "")

        if not context["project_id"]:
            fail(
                f"project-map.yml: missing 'project_id' for "
                f"project '{project}' / cloud 'gcp' / env '{env}'"
            )

    return context


# ─────────────────────────────────────────────
# Network resolution
# ─────────────────────────────────────────────

def resolve_network(
    project:     str,
    cloud:       str,
    location:    str,
    env:         str,
    kind:        str,
    network_map: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Look up network details from network-map.yml.

    Tries kind-specific block first, falls back to default.
    Returns empty dict if no network config found — some resources
    may not need network injection.
    """
    # Navigate to project → cloud → location → env
    try:
        env_block = network_map[project][cloud][location][env]
    except KeyError:
        # Network map is optional — not all resources need it
        print(
            f"[resolver] WARNING: No network config found for "
            f"project '{project}' / cloud '{cloud}' / "
            f"location '{location}' / env '{env}'. "
            f"Skipping network injection.",
            file=sys.stderr
        )
        return {}

    # Try kind-specific block first, then fall back to default
    network: Optional[Dict[str, Any]] = env_block.get(kind) or env_block.get("default")

    if not network:
        print(
            f"[resolver] WARNING: No network block found for kind '{kind}' "
            f"and no 'default' block in network-map.yml for "
            f"project '{project}' / cloud '{cloud}' / "
            f"location '{location}' / env '{env}'. "
            f"Skipping network injection.",
            file=sys.stderr
        )
        return {}

    source = "kind-specific" if kind in env_block else "default"
    print(f"[resolver] Network resolved from '{source}' block for kind '{kind}'")

    return dict(network)


# ─────────────────────────────────────────────
# Main resolve function
# ─────────────────────────────────────────────

def resolve(
    request:          Dict[str, Any],
    project_map_file: str,
    network_map_file: str
) -> Dict[str, Any]:
    """
    Resolve all project and network details for a validated request.

    Returns a merged context dictionary containing:
      - All project details (subscription, rg, location, cost_center, tags etc.)
      - All network details (subnet, vnet, vpc etc.)
      - Original request data (kind, instance, inputs, metadata)

    This context is passed directly to the router to generate
    the OpenTofu configuration.
    """
    # Load mapping files
    project_map = load_yaml(project_map_file)
    network_map = load_yaml(network_map_file)

    # Extract request fields
    project  = str(request.get("project",  "")).strip()
    cloud    = str(request.get("cloud",    "")).strip().lower()
    env      = str(request.get("env",      "")).strip().lower()
    kind     = str(request.get("kind",     "")).strip().lower().replace("-", "_")
    instance = str(request.get("instance", "")).strip()
    inputs   = request.get("inputs",   {}) or {}
    metadata = request.get("metadata", {}) or {}

    # Resolve project details
    print(f"[resolver] Resolving project: {project} / cloud: {cloud} / env: {env}")
    project_context = resolve_project(project, cloud, env, project_map)

    location = project_context.get("location", "")

    # Resolve network details
    print(f"[resolver] Resolving network for kind: {kind} / location: {location}")
    network_context = resolve_network(project, cloud, location, env, kind, network_map)

    # Build final merged context
    context: Dict[str, Any] = {
        # Request fields
        "project":  project,
        "cloud":    cloud,
        "env":      env,
        "kind":     kind,
        "instance": instance,
        "inputs":   inputs,
        "metadata": metadata,

        # Project details — injected automatically
        "location":      project_context.get("location", ""),
        "cost_center":   project_context.get("cost_center", ""),
        "business_unit": project_context.get("business_unit", ""),
        "tags":          project_context.get("tags", {}),

        # Network details — injected automatically
        "network": network_context,
    }

    # Merge cloud-specific project fields into context
    if cloud == "azure":
        context["subscription"]        = project_context.get("subscription", "")
        context["resource_group_name"] = project_context.get("resource_group_name", "")

    elif cloud == "aws":
        context["account_id"] = project_context.get("account_id", "")

    elif cloud == "gcp":
        context["project_id"] = project_context.get("project_id", "")

    print(f"[resolver] ✓ Resolution complete for {project}/{cloud}/{env}/{kind}")
    return context


# ─────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(
        description="Resolve project and network details for a Provio request"
    )
    parser.add_argument(
        "--request-file",
        required=True,
        help="Path to the validated request YAML file"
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
    args = parser.parse_args()

    # Load request
    with open(args.request_file, "r") as f:
        request_data = yaml.safe_load(f) or {}

    # Resolve
    result = resolve(
        request=request_data,
        project_map_file=args.project_map,
        network_map_file=args.network_map
    )

    # Print resolved context as JSON
    print(json.dumps(result, indent=2))