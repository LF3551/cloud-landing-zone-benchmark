"""Counts what terraform-example-foundation creates in stages 0 to 3 with default variables. Reads files only."""
import glob, json, os, re, sys

ENVIRONMENTS = 3  # development, nonproduction, production (production_only_deploy defaults to false)


def read(path):
    with open(path) as handle:
        text = handle.read()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^\s*(#|//).*$", "", text, flags=re.M)


def blocks(text, head):
    """Yields (name, body) of top-level HCL blocks that match head, for example 'module'."""
    for match in re.finditer(rf'^{head} "([^"]+)"(?: "([^"]+)")? \{{\n(.*?)^\}}', text, re.M | re.S):
        yield match.group(2) or match.group(1), match.group(3)


def default(path, variable):
    body = dict(blocks(read(path), "variable"))[variable]
    return re.search(r"^\s*default\s*=\s*(\S+)", body, re.M).group(1)


def folder_text(path):
    return "\n".join(read(p) for p in sorted(glob.glob(path + "/*.tf")))


def main(data):
    root = os.path.join(data, "google_foundation")
    org, env = f"{root}/1-org/envs/shared", f"{root}/2-environments/modules/env_baseline"
    base_env = f"{root}/3-networks-svpc/modules/base_env"
    folders = {
        "bootstrap": len(re.findall(r'^resource "google_folder"', folder_text(f"{root}/0-bootstrap"), re.M)),
        "org": len(re.findall(r'^resource "google_folder"', folder_text(org), re.M)),
        "environments": len(re.findall(r'^resource "google_folder"', folder_text(env), re.M)) * ENVIRONMENTS,
    }
    hub_and_spoke = default(org + "/variables.tf", "enable_hub_and_spoke") == "true"
    factory = [n for n, b in blocks(read(org + "/projects.tf"), "module") if "project-factory" in b]
    projects = {
        "bootstrap": [n for n, b in blocks(folder_text(f"{root}/0-bootstrap"), "module")
                      if '"terraform-google-modules/bootstrap/google"' in b or "tf_cloudbuild_source" in b],
        "common_and_network": [n for n in factory if n != "network_hub" or hub_and_spoke],
        "shared_vpc_per_environment": ENVIRONMENTS,
        "environments": [n for n, b in blocks(folder_text(env), "module") if "project-factory" in b],
    }
    total = (len(projects["bootstrap"]) + len(projects["common_and_network"]) + projects["shared_vpc_per_environment"]
             + len(projects["environments"]) * ENVIRONMENTS)
    policy = read(org + "/org_policy.tf")
    booleans = re.search(r"boolean_type_organization_policies = toset\(compact\(\[(.*?)\]\)\)", policy, re.S).group(1)
    enforced = [c for c in re.findall(r'"([a-z]+\.[A-Za-z0-9]+)"', booleans) if c != "googleapis.com"]
    lists = [n for n, b in blocks(policy, "module") if "org-policy" in b and n != "organization_policies_type_boolean"]
    pools = default(org + "/variables.tf", "enforce_allowed_worker_pools") == "true"
    network = read(base_env + "/main.tf")
    return {
        "folders": folders, "folders_total": sum(folders.values()),
        "projects": projects, "projects_total": total,
        "boolean_org_policies": enforced, "boolean_org_policies_total": len(enforced),
        "list_org_policies": [n for n in lists if n != "allowed_worker_pools" or pools],
        "vpc_service_controls_enforced": default(f"{root}/1-org/modules/service_control/variables.tf", "enforce_vpcsc") == "true",
        "network": {
            "shared_vpcs": ENVIRONMENTS,
            "ncc_hub_created_per_environment": bool(re.search(r"create_hub\s*=\s*true", network)),
            "ncc_spokes": ENVIRONMENTS * 2,
            "psc_endpoints_for_google_apis": ENVIRONMENTS,
            "cloud_nat_enabled": default(base_env + "/variables.tf", "nat_enabled") == "true",
            "dedicated_interconnect_enabled": default(base_env + "/variables.tf", "enable_dedicated_interconnect") == "true",
        },
        "log_sinks": len(re.findall(r'logging_sink_name\s*=', read(org + "/log_sinks.tf"))),
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=2))
