import requests
import subprocess


def read(url, items):
    subprocess.run(["true"], timeout=5)
    items.get("key")
    return requests.get(url, timeout=30)
