# cloud-landing-zone-benchmark

Counting scripts for the article **[What Is a Landing Zone? I Counted What Azure, AWS and Google Ship in Theirs](https://www.alekseialeinikov.com/en/blog/topics/cloud/what-belongs-in-a-cloud-landing-zone-2026)**.

The scripts read the official landing zone code of the three clouds and count what a team receives on day one: groups and accounts, policies, how many of them can block a request, and the central network. Nothing is deployed and no cloud account is needed.

## What is read

| Cloud | Repository | Version |
| --- | --- | --- |
| Azure | Azure-Landing-Zones-Library | platform/alz/2026.11.0 (the version pinned by the accelerator) |
| Azure | alz-terraform-accelerator | v17.7.0 |
| Azure | azure-policy (built-in definitions) | one commit, see `config.json` |
| AWS | lza-universal-configuration | v1.4.1 |
| Google Cloud | terraform-example-foundation | v8.0.0 |

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
bash fetch.sh ./data
.venv/bin/python -I count_azure.py ./data          # add --list for one line per assignment
.venv/bin/python -I count_aws.py ./data
.venv/bin/python -I count_google.py ./data
.venv/bin/python -I azure_prices.py                # public Azure Retail Prices API, slow because of rate limits
```

`fetch.sh` makes shallow clones and turns git hooks off. The scripts parse JSON, YAML and Terraform files. They run nothing from the cloned repositories.

## Counting rules

- **Azure:** one unit is a policy assignment on a management group. An assignment is classed by the strongest effect inside it: deny or denyAction, then change or deploy, then report. `enforcementMode: DoNotEnforce` is counted separately, because it does not block a deployment.
- **AWS:** one unit is a policy document or a statement. Service control policies and resource control policies are counted from the JSON files, Config rules from the YAML.
- **Google Cloud:** one unit is an organization policy constraint in the organization stage. Stages 0 to 3 are counted, the sample workload projects in stage 4 are not.
- An assignment, a statement and a constraint are different units. The totals describe each template and do not rank the clouds.

## Limits

The scripts read default values and example configurations. A real deployment can differ after you change variables, and a later release can change every number.

## License

MIT, see [LICENSE](LICENSE). To cite, see [CITATION.cff](CITATION.cff).
