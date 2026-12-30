"""Reads the hourly list prices of the accelerator's network resources from the public Azure Retail Prices API."""
import json, os, time, urllib.error, urllib.parse, urllib.request

METERS = {  # service name: meters used by the hub-and-spoke examples
    "Azure Firewall": ["Premium Deployment", "Basic Deployment"],
    "VPN Gateway": ["VpnGw1AZ", "VpnGw2AZ"],
    "ExpressRoute": ["ErGw1AZ Gateway", "ErGw2AZ Gateway"],
    "Azure Bastion": ["Standard Gateway"],
    "Virtual Network": ["Standard IPv4 Static Public IP"],
    "Azure DDOS Protection": ["Network Protection Plan", "IP Protection Resource"],
}


def items(service, region):
    query = f"serviceName eq '{service}' and armRegionName eq '{region}' and priceType eq 'Consumption'"
    url = "https://prices.azure.com/api/retail/prices?$filter=" + urllib.parse.quote(query)
    found = []
    while url:
        for attempt in range(10):
            try:
                time.sleep(2)
                page = json.load(urllib.request.urlopen(url, timeout=60))
                break
            except urllib.error.HTTPError as error:
                if error.code != 429:
                    raise
                time.sleep(10 * (attempt + 1))
        else:
            raise SystemExit("rate limited")
        found += page["Items"]
        url = page.get("NextPageLink")
    return found


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    config = json.load(open(os.path.join(here, "config.json")))
    for region in config["azure_regions"]:
        for service, meters in METERS.items():
            prices = {i["meterName"]: i["retailPrice"] for i in items(service, region) if i["unitOfMeasure"] == "1 Hour" and i["meterName"] in meters}
            for meter, hourly in sorted(prices.items()):
                print(f"{region:20} {service:22} {meter:32} {hourly:>9} USD/h {hourly * config['hours_per_month']:>10.2f} USD/month", flush=True)
