"""Cloud-init launch wrapper. Resolves Lockbox values using the VM's service account."""
import json
import os
import sys
from urllib.request import Request, urlopen

metadata = "http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token"
with urlopen(Request(metadata, headers={"Metadata-Flavor": "Google"}), timeout=5) as response:
    token = json.load(response)["access_token"]
url = f'https://payload.lockbox.api.cloud.yandex.net/lockbox/v1/secrets/{os.environ["LOCKBOX_ID"]}/payload'
with urlopen(Request(url, headers={"Authorization": f"Bearer {token}"}), timeout=10) as response:
    entries = json.load(response)["entries"]
for entry in entries:
    os.environ[entry["key"]] = entry["textValue"]
os.execv(sys.executable, [sys.executable, "-u", *sys.argv[1:]])
