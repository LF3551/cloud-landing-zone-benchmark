"""Counts what the Azure landing zone accelerator assigns on day one. Reads files only."""
import collections, glob, json, os, re, sys

import hcl2
import yaml

ORDER = ["deny", "denyaction", "deployifnotexists", "modify", "append", "audit", "auditifnotexists", "manual", "disabled"]
GROUP = {"deny": "blocks", "denyaction": "blocks", "deployifnotexists": "changes", "modify": "changes",
         "append": "changes", "enforcesetting": "changes", "audit": "reports", "auditifnotexists": "reports", "manual": "reports", "disabled": "off"}


def load_json(path):
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def parameter_ref(value):
    if not isinstance(value, str):
        return None
    if value.lower().startswith("[if("):  # [if(contains(<resource types>, ...), parameters('effect'), 'Disabled')]
        found = re.findall(r"parameters\('([^']*effect)'\)", value, re.I)
        return found[0] if found else None
    match = re.fullmatch(r"\[+parameters\('([^']+)'\)\]", value.strip())
    return match.group(1) if match else None


def resolve(value, given, declared):
    """Follows [parameters('x')] through the values given and then the declared default."""
    name = parameter_ref(value)
    if name is None:
        return value
    lookup = {key.lower(): item for key, item in given.items()}
    if name.lower() in lookup:
        return lookup[name.lower()]
    for key, item in declared.items():
        if key.lower() == name.lower():
            return item.get("defaultValue")
    return None


def values(parameters):
    return {key: item.get("value") for key, item in (parameters or {}).items()}


class Library:
    def __init__(self, library, builtin):
        self.base = os.path.join(library, "platform", "alz")
        self.definitions, self.sets = {}, {}
        for path in glob.glob(self.base + "/policy_definitions/*.json"):
            item = load_json(path)
            self.definitions[item["name"].lower()] = item["properties"]
        for path in glob.glob(self.base + "/policy_set_definitions/*.json"):
            item = load_json(path)
            self.sets[item["name"].lower()] = item["properties"]
        root = os.path.join(builtin, "built-in-policies")
        for folder, target in (("policyDefinitions", self.definitions), ("policySetDefinitions", self.sets)):
            for path in glob.glob(f"{root}/{folder}/**/*.json", recursive=True):
                item = load_json(path)
                if "properties" in item and "name" in item:
                    target.setdefault(item["name"].lower(), item["properties"])
        self.assignments = {}
        for path in glob.glob(self.base + "/policy_assignments/*.json"):
            item = load_json(path)
            self.assignments[item["name"]] = item["properties"]
        self.archetypes = {}
        for path in glob.glob(self.base + "/archetype_definitions/*.json"):
            item = load_json(path)
            self.archetypes[item["name"]] = set(item["policy_assignments"])

    def effects(self, assignment, overrides):
        given = values(assignment.get("parameters"))
        given.update(overrides)
        for override in assignment.get("overrides") or []:
            if override["kind"] == "policyEffect" and not override.get("selectors"):
                return [override["value"].lower()]
        kind, name = assignment["policyDefinitionId"].split("/")[-2:]
        if kind.lower() == "policydefinitions":
            return [self.rule_effect(name, given)]
        initiative = self.sets[name.lower()]
        found = []
        for member in initiative["policyDefinitions"]:
            passed = {key: resolve(value, given, initiative.get("parameters", {}))
                      for key, value in values(member.get("parameters")).items()}
            found.append(self.rule_effect(member["policyDefinitionId"].split("/")[-1], passed))
        return found

    def rule_effect(self, name, given):
        definition = self.definitions.get(name.lower())
        if definition is None:
            return "unknown"
        effect = resolve(definition["policyRule"]["then"]["effect"], given, definition.get("parameters", {}))
        return str(effect).lower()


SCENARIOS = {
    "full_single_region": "full-single-region/hub-and-spoke-vnet.tfvars",
    "smb_single_region": "smb-single-region/hub-and-spoke-vnet.tfvars",
    "management_only": "management-only/management.tfvars",
}


def plain(value):
    """python-hcl2 keeps quotes around keys and strings; drop them."""
    if isinstance(value, dict):
        return {str(k).strip('"'): plain(v) for k, v in value.items() if not str(k).startswith("__")}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value.strip('"') if isinstance(value, str) else value


def inherited(rows, chain):
    mine = [r for r in rows if r[0] in chain]
    on = [r for r in mine if r[2] == "Default"]
    return {"assignments": len(mine), "do_not_enforce": len(mine) - len(on),
            "enforced_and_blocking": sum(1 for r in on if GROUP.get(r[3]) == "blocks")}


def scenario(library, archetypes, groups, path, listing):
    with open(path) as handle:
        settings = plain(hcl2.load(handle))
    management = settings["management_group_settings"]
    modify = management.get("policy_assignments_to_modify", {})
    rows = []
    for group in groups:
        changes = modify.get(group["id"], {}).get("policy_assignments", {})
        for archetype in group["archetypes"]:
            for name in sorted(archetypes[archetype]):
                change = changes.get(name, {})
                if change.get("creation_enabled") is False:
                    continue
                assignment = library.assignments[name]
                mode = change.get("enforcement_mode") or assignment.get("enforcementMode", "Default")
                effects = library.effects(assignment, change.get("parameters", {}))
                strongest = min((e for e in effects if e in ORDER), key=ORDER.index, default="unknown")
                rows.append((group["id"], name, mode, strongest, effects))
    if listing:
        for group, name, mode, strongest, effects in rows:
            print(f"{group:15}{name:28}{mode:14}{strongest:20}{dict(collections.Counter(effects))}")
    on = [r for r in rows if r[2] == "Default"]
    off = [r for r in rows if r[2] != "Default"]
    names = settings["custom_replacements"]["names"]
    defender = modify.get("alz", {}).get("policy_assignments", {}).get("Deploy-MDFC-Config-H224", {}).get("parameters", {})
    return {
        "management_groups": len(groups),
        "management_groups_without_own_assignment": [g["id"] for g in groups if not any(r[0] == g["id"] for r in rows)],
        "subscriptions_placed": sorted(management["subscription_placement"]),
        "assignments": len(rows),
        "assignments_per_group": dict(collections.Counter(r[0] for r in rows)),
        "enforced": len(on),
        "enforced_by_strongest_effect": dict(collections.Counter(GROUP.get(r[3], "unknown") for r in on)),
        "do_not_enforce": len(off),
        "do_not_enforce_by_strongest_effect": dict(collections.Counter(GROUP.get(r[3], "unknown") for r in off)),
        "rules_inside": dict(collections.Counter(GROUP.get(e, "unknown") for r in rows for e in r[4])),
        "inherited_by_an_online_app_subscription": inherited(rows, {"alz", "landingzones", "online"}),
        "defender_settings_switched_on": sum(1 for v in defender.values() if v == "DeployIfNotExists"),
        "network_switches": {k: v for k, v in names.items() if k.endswith(("_enabled", "_sku_tier"))},
    }


def main(data, listing=False):
    library = Library(os.path.join(data, "azure_library"), os.path.join(data, "azure_builtin"))
    template = os.path.join(data, "azure_accelerator", "templates", "platform_landing_zone")
    with open(template + "/lib/architecture_definitions/alz_custom.alz_architecture_definition.yaml") as handle:
        groups = yaml.safe_load(handle)["management_groups"]
    archetypes = dict(library.archetypes)
    for path in glob.glob(template + "/lib/archetype_definitions/*.yaml"):
        with open(path) as handle:
            item = yaml.safe_load(handle)
        archetypes[item["name"]] = (library.archetypes[item["base_archetype"]] | set(item["policy_assignments_to_add"] or [])) - set(
            item["policy_assignments_to_remove"] or [])
    return {name: scenario(library, archetypes, groups, f"{template}/examples/{path}", listing and name == "full_single_region")
            for name, path in SCENARIOS.items()}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], "--list" in sys.argv), indent=2))
