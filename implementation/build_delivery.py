from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent
REQUIRED = {
    "README.txt",
    "policy_contract.json",
    "environment_values/staging.yaml",
    "environment_values/production.yaml",
    "environment_values/production-conflict.yaml",
    "vendor-chart/Chart.yaml",
    "vendor-chart/values.yaml",
    "vendor-chart/templates/configmap.yaml",
    "vendor-chart/templates/deployments.yaml",
    "vendor-chart/templates/services.yaml",
}


def run(command: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, capture_output=True, timeout=180, env=env)


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def identity(document: dict) -> tuple[str, str, str]:
    metadata = document.get("metadata", {})
    return document.get("kind", ""), metadata.get("namespace", ""), metadata.get("name", "")


def load_documents(text: str) -> list[dict]:
    documents = [item for item in yaml.safe_load_all(text) if item is not None]
    identities = [identity(item) for item in documents]
    if len(identities) != len(set(identities)) or not documents:
        raise ValueError("渲染对象为空或复合身份重复")
    return documents


def container_map(deployment: dict) -> dict[str, dict]:
    containers = deployment["spec"]["template"]["spec"]["containers"]
    result = {item["name"]: item for item in containers}
    if len(result) != len(containers):
        raise ValueError("容器名称重复")
    return result


def validate_inputs(input_root: Path) -> dict:
    present = {path.relative_to(input_root).as_posix() for path in input_root.rglob("*") if path.is_file()}
    if not REQUIRED.issubset(present):
        raise ValueError("交接材料不完整")
    contract = json.loads((input_root / "policy_contract.json").read_text(encoding="utf-8"))
    if set(contract.get("profiles", {})) != {"staging", "production"}:
        raise ValueError("策略环境定义不完整")
    if not contract.get("protected_deployment_fields") or not contract.get("protected_kinds"):
        raise ValueError("受保护字段合同不完整")
    return contract


def helm_render(helm: str, chart: Path, values: Path, name: str, namespace: str, post_renderer: Path | None, contract: Path, profile: str) -> subprocess.CompletedProcess[str]:
    command = [helm, "template", name, str(chart), "--namespace", namespace, "--values", str(values)]
    environment = os.environ.copy()
    if post_renderer is not None:
        command.extend(["--post-renderer", str(post_renderer)])
        environment["POLICY_CONTRACT"] = str(contract)
        environment["POLICY_PROFILE"] = profile
    return run(command, environment)


def check_environment(profile_name: str, profile: dict, contract: dict, base_text: str, final_text: str) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    base_docs = load_documents(base_text)
    final_docs = load_documents(final_text)
    base = {identity(item): item for item in base_docs}
    final = {identity(item): item for item in final_docs}
    if set(base) != set(final):
        raise ValueError("PostRenderer改变了对象身份集合")
    changes: list[dict[str, object]] = []
    protection: list[dict[str, object]] = []
    annotation_keys = contract["managed_annotations"]
    tier_key = contract["managed_labels"]["service_tier"]
    deployments = 0
    for key in sorted(base):
        before, after = base[key], final[key]
        kind, _, name = key
        if kind in contract["protected_kinds"]:
            if before != after:
                raise ValueError(f"受保护对象发生变化:{kind}/{name}")
            continue
        if kind != "Deployment":
            if before != after:
                raise ValueError(f"非目标对象发生变化:{kind}/{name}")
            continue
        deployments += 1
        before_spec, after_spec = before["spec"], after["spec"]
        selector_match = before_spec["selector"] == after_spec["selector"]
        before_containers = container_map(before)
        after_containers = container_map(after)
        container_set_match = set(before_containers) == set(after_containers)
        protected_fields = ["image", "args", "env", "ports"]
        container_fields_match = container_set_match and all(
            before_containers[item].get(field) == after_containers[item].get(field)
            for item in before_containers for field in protected_fields
        )
        if not selector_match or not container_fields_match:
            raise ValueError(f"Deployment受保护字段发生变化:{name}")
        service_key = ("Service", key[1], name)
        service_selector_match = service_key in final and final[service_key]["spec"]["selector"] == after_spec["selector"]["matchLabels"]
        if not service_selector_match:
            raise ValueError(f"Service选择器未闭合:{name}")
        annotations = after["metadata"]["annotations"]
        pod = after_spec["template"]
        pod_annotations = pod["metadata"]["annotations"]
        pod_labels = pod["metadata"]["labels"]
        pod_spec = pod["spec"]
        if annotations[annotation_keys["policy_revision"]] != contract["revision"] or annotations[annotation_keys["change_ticket"]] != profile["change_ticket"]:
            raise ValueError(f"Deployment注解不符合策略合同:{name}")
        if pod_annotations[annotation_keys["policy_revision"]] != contract["revision"] or pod_annotations[annotation_keys["change_ticket"]] != profile["change_ticket"] or pod_labels[tier_key] != profile["service_tier"]:
            raise ValueError(f"Pod元数据不符合策略合同:{name}")
        topology = pod_spec.get("topologySpreadConstraints")
        expected_topology = [{
            "maxSkew": profile["max_skew"],
            "topologyKey": contract["topology_key"],
            "whenUnsatisfiable": profile["when_unsatisfiable"],
            "labelSelector": {"matchLabels": copy.deepcopy(after_spec["selector"]["matchLabels"])},
        }]
        if topology != expected_topology or pod_spec.get("securityContext", {}).get("seccompProfile", {}).get("type") != contract["seccomp_profile"]:
            raise ValueError(f"Pod策略不符合合同:{name}")
        expected_security = {
            "readOnlyRootFilesystem": contract["container_security"]["read_only_root_filesystem"],
            "allowPrivilegeEscalation": contract["container_security"]["allow_privilege_escalation"],
            "capabilities": {"drop": contract["container_security"]["drop_capabilities"]},
        }
        if any(item.get("securityContext") != expected_security for item in after_containers.values()):
            raise ValueError(f"容器安全字段不符合合同:{name}")
        changes.append({
            "environment": profile_name,
            "deployment": name,
            "policy_revision": contract["revision"],
            "change_ticket": profile["change_ticket"],
            "service_tier": profile["service_tier"],
            "max_skew": profile["max_skew"],
            "when_unsatisfiable": profile["when_unsatisfiable"],
        })
        protection.append({
            "environment": profile_name,
            "deployment": name,
            "selector_match": "true",
            "container_fields_match": "true",
            "service_selector_match": "true",
            "protected_objects_match": "true",
        })
    if deployments == 0:
        raise ValueError("供应商Chart没有可处理的Deployment")
    return changes, protection


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--helm", required=True)
    args = parser.parse_args()
    input_root = Path(args.input).resolve()
    output = Path(args.output).resolve()
    if output.exists():
        shutil.rmtree(output)
    temp = Path(tempfile.mkdtemp(prefix="vendor-relay-", dir=output.parent))
    try:
        contract = validate_inputs(input_root)
        chart = temp / "chart/vendor-relay"
        post_renderer = temp / "post-renderer"
        renders = temp / "renders"
        results = temp / "results"
        shutil.copytree(input_root / "vendor-chart", chart)
        post_renderer.mkdir(parents=True)
        renders.mkdir()
        results.mkdir()
        shutil.copy2(ROOT / "policy_injector.py", post_renderer / "policy_injector.py")
        shutil.copy2(ROOT / "policy-injector.cmd", post_renderer / "policy-injector.cmd")
        lint = run([args.helm, "lint", str(chart)])
        if lint.returncode != 0:
            raise RuntimeError(lint.stdout + lint.stderr)

        all_changes: list[dict[str, object]] = []
        all_protection: list[dict[str, object]] = []
        summaries: list[dict[str, object]] = []
        for profile_name in ["staging", "production"]:
            values = input_root / f"environment_values/{profile_name}.yaml"
            base = helm_render(args.helm, chart, values, "vendor-relay", "relay-system", None, input_root / "policy_contract.json", profile_name)
            final = helm_render(args.helm, chart, values, "vendor-relay", "relay-system", post_renderer / "policy-injector.cmd", input_root / "policy_contract.json", profile_name)
            if base.returncode != 0 or final.returncode != 0:
                raise RuntimeError(base.stdout + base.stderr + final.stdout + final.stderr)
            changes, protection = check_environment(profile_name, contract["profiles"][profile_name], contract, base.stdout, final.stdout)
            all_changes.extend(changes)
            all_protection.extend(protection)
            (renders / f"{profile_name}.yaml").write_text(final.stdout, encoding="utf-8")
            summaries.append({
                "environment": profile_name,
                "change_ticket": contract["profiles"][profile_name]["change_ticket"],
                "service_tier": contract["profiles"][profile_name]["service_tier"],
                "deployment_count": len(changes),
                "status": "READY",
            })

        conflict = helm_render(args.helm, chart, input_root / "environment_values/production-conflict.yaml", "vendor-relay", "relay-system", post_renderer / "policy-injector.cmd", input_root / "policy_contract.json", "production")
        if conflict.returncode == 0 or "managed field collision" not in conflict.stderr:
            raise ValueError("变更单冲突没有阻止候选清单生成")
        conflict_result = {
            "environment": "production",
            "return_code_nonzero": True,
            "stdout_empty": not conflict.stdout.strip(),
            "reason": "managed_field_collision",
            "managed_field": "platform.example/change-ticket",
            "existing_value": "CHG-OLD-712",
            "contract_value": contract["profiles"]["production"]["change_ticket"],
        }
        if not conflict_result["stdout_empty"]:
            raise ValueError("冲突运行产生了部分YAML")
        (results / "conflict_result.json").write_text(json.dumps(conflict_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_csv(results / "policy_changes.csv", all_changes, ["environment", "deployment", "policy_revision", "change_ticket", "service_tier", "max_skew", "when_unsatisfiable"])
        write_csv(results / "protected_fields.csv", all_protection, ["environment", "deployment", "selector_match", "container_fields_match", "service_selector_match", "protected_objects_match"])
        write_csv(results / "environment_summary.csv", summaries, ["environment", "change_ticket", "service_tier", "deployment_count", "status"])
        (temp / "README.txt").write_text(
            "这份候选包交给内容转发服务的版本负责人。chart保留供应商基线，post-renderer在Helm渲染阶段补充平台策略，renders保存两个环境的候选清单，results记录策略变化、受保护字段和冲突处理。\n\n"
            "版本负责人可按environment_summary.csv找到对应变更单，并用protected_fields.csv确认Service选择器与容器启动配置保持原样。conflict_result.json记录production-conflict.yaml中的旧变更单没有被静默覆盖。\n",
            encoding="utf-8",
        )
        temp.rename(output)
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        if output.exists():
            shutil.rmtree(output)
        raise


if __name__ == "__main__":
    main()
