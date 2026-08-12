from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

import yaml


def collision(label: str, current: object, expected: object) -> None:
    if current is not None and current != expected:
        raise ValueError(f"managed field collision: {label}")


def prepare_mapping(parent: dict, key: str, label: str) -> dict:
    value = parent.get(key)
    if value is None:
        parent[key] = {}
        return parent[key]
    if not isinstance(value, dict):
        raise ValueError(f"managed field collision: {label}")
    return value


def managed_value(mapping: dict, key: str, expected: object, label: str) -> None:
    collision(label, mapping.get(key), expected)
    mapping[key] = copy.deepcopy(expected)


def main() -> None:
    contract_path = os.environ.get("POLICY_CONTRACT")
    profile_name = os.environ.get("POLICY_PROFILE")
    if not contract_path or not profile_name:
        raise ValueError("policy contract and profile are required")
    contract = json.loads(Path(contract_path).read_text(encoding="utf-8"))
    profiles = contract.get("profiles", {})
    if profile_name not in profiles:
        raise ValueError(f"unknown policy profile: {profile_name}")
    profile = profiles[profile_name]
    documents = [item for item in yaml.safe_load_all(sys.stdin.read()) if item is not None]
    deployments = [item for item in documents if item.get("apiVersion") == "apps/v1" and item.get("kind") == "Deployment"]
    if not deployments:
        raise ValueError("no Deployment found in render stream")

    result = copy.deepcopy(documents)
    annotation_keys = contract["managed_annotations"]
    tier_key = contract["managed_labels"]["service_tier"]
    security = contract["container_security"]
    container_security = {
        "readOnlyRootFilesystem": security["read_only_root_filesystem"],
        "allowPrivilegeEscalation": security["allow_privilege_escalation"],
        "capabilities": {"drop": security["drop_capabilities"]},
    }
    pod_security = {"seccompProfile": {"type": contract["seccomp_profile"]}}

    for document in result:
        if document.get("apiVersion") != "apps/v1" or document.get("kind") != "Deployment":
            continue
        name = document.get("metadata", {}).get("name", "unknown")
        metadata = prepare_mapping(document, "metadata", f"{name}.metadata")
        annotations = prepare_mapping(metadata, "annotations", f"{name}.metadata.annotations")
        managed_value(annotations, annotation_keys["policy_revision"], contract["revision"], f"{name}.metadata.policy-revision")
        managed_value(annotations, annotation_keys["change_ticket"], profile["change_ticket"], f"{name}.metadata.change-ticket")

        spec = prepare_mapping(document, "spec", f"{name}.spec")
        selector = spec.get("selector", {}).get("matchLabels")
        if not isinstance(selector, dict) or not selector:
            raise ValueError(f"invalid Deployment selector: {name}")
        template = prepare_mapping(spec, "template", f"{name}.spec.template")
        template_metadata = prepare_mapping(template, "metadata", f"{name}.spec.template.metadata")
        template_annotations = prepare_mapping(template_metadata, "annotations", f"{name}.spec.template.metadata.annotations")
        managed_value(template_annotations, annotation_keys["policy_revision"], contract["revision"], f"{name}.template.policy-revision")
        managed_value(template_annotations, annotation_keys["change_ticket"], profile["change_ticket"], f"{name}.template.change-ticket")
        template_labels = prepare_mapping(template_metadata, "labels", f"{name}.spec.template.metadata.labels")
        managed_value(template_labels, tier_key, profile["service_tier"], f"{name}.template.service-tier")

        pod_spec = prepare_mapping(template, "spec", f"{name}.spec.template.spec")
        managed_value(pod_spec, "securityContext", pod_security, f"{name}.pod.securityContext")
        topology = [{
            "maxSkew": profile["max_skew"],
            "topologyKey": contract["topology_key"],
            "whenUnsatisfiable": profile["when_unsatisfiable"],
            "labelSelector": {"matchLabels": copy.deepcopy(selector)},
        }]
        managed_value(pod_spec, "topologySpreadConstraints", topology, f"{name}.topologySpreadConstraints")
        containers = pod_spec.get("containers")
        if not isinstance(containers, list) or not containers:
            raise ValueError(f"Deployment has no containers: {name}")
        for container in containers:
            container_name = container.get("name", "unknown")
            managed_value(container, "securityContext", container_security, f"{name}.{container_name}.securityContext")

    sys.stdout.write(yaml.safe_dump_all(result, sort_keys=False, allow_unicode=True, explicit_start=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
