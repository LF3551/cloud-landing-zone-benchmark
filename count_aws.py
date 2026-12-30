"""Counts what the AWS LZA Universal Configuration (base + hub-and-spoke network) sets up. Reads files only."""
import collections, json, os, re, sys

import yaml


def load(path):
    """Replacement variables look like {{ Name }}; turn them into plain words so the file parses."""
    with open(path) as handle:
        return yaml.safe_load(re.sub(r"\{\{\s*(\w+)\s*\}\}", r"\1", handle.read()))


def statements(base, item):
    with open(os.path.join(base, item["policy"])) as handle:
        found = json.loads(re.sub(r"\$?\{\{?\s*(\w+)\s*\}?\}", r"\1", handle.read())).get("Statement", [])
    return found if isinstance(found, list) else [found]


def network(path):
    config = load(path)
    vpcs = config["vpcs"]
    endpoints = [v["interfaceEndpoints"] for v in vpcs if v.get("interfaceEndpoints")]
    firewalls = config["centralNetworkServices"]["networkFirewall"]["firewalls"]
    return {
        "central_vpcs": len(vpcs),
        "vpc_templates_for_workload_accounts": len(config.get("vpcTemplates", [])),
        "transit_gateways": len(config["transitGateways"]),
        "transit_gateway_attachments": sum(len(v.get("transitGatewayAttachments") or []) for v in vpcs),
        "nat_gateways": sum(len(v.get("natGateways") or []) for v in vpcs),
        "network_firewall_endpoints": sum(len(f["subnets"]) for f in firewalls),
        "interface_endpoints": sum(len(e["endpoints"]) for e in endpoints),
        "interface_endpoint_network_interfaces": sum(len(e["endpoints"]) * len(e["subnets"]) for e in endpoints),
    }


def main(data):
    modules = os.path.join(data, "aws_config", "modules")
    base = os.path.join(modules, "base", "default")
    organization = load(base + "/organization-config.yaml")
    accounts = load(base + "/accounts-config.yaml")
    security = load(base + "/security-config.yaml")
    general = load(base + "/global-config.yaml")
    scps = organization["serviceControlPolicies"]
    attached = [p for p in scps if any(p["deploymentTargets"].get(k) for k in ("organizationalUnits", "accounts"))]
    central = security["centralSecurityServices"]
    rules = [r for s in security["awsConfig"]["ruleSets"] for r in s["rules"]]
    return {
        "control_tower_version": general["controlTower"]["landingZone"]["version"],
        "organizational_units": [o["name"] for o in organization["organizationalUnits"]],
        "accounts": [a["name"] for a in accounts["mandatoryAccounts"] + accounts["workloadAccounts"]],
        "service_control_policies": len(scps),
        "service_control_policies_attached_from_the_start": len(attached),
        "scp_statements_by_effect": dict(collections.Counter(s["Effect"] for p in scps for s in statements(base, p))),
        "resource_control_policies": len(organization["resourceControlPolicies"]),
        "rcp_statements_by_effect": dict(collections.Counter(
            s["Effect"] for p in organization["resourceControlPolicies"] for s in statements(base, p))),
        "declarative_policies": len(organization["declarativePolicies"]),
        "tagging_policies": len(organization["taggingPolicies"]),
        "backup_policies": len(organization["backupPolicies"]),
        "config_rules": len(rules),
        "config_rules_with_remediation": sum(1 for r in rules if r.get("remediation")),
        "optional_control_tower_controls": len(general["controlTower"]["controls"]),
        "security_hub_standards_enabled": sum(1 for s in central["securityHub"]["standards"] if s["enable"]),
        "guardduty": central["guardduty"]["enable"], "macie": central["macie"]["enable"],
        "network_hub_and_spoke": network(modules + "/network/hub-and-spoke/network-config.yaml"),
        "network_shared_vpc": network(modules + "/network/shared-vpc/network-config.yaml"),
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=2))
