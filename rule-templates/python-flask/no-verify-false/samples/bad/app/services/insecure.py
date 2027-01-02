import requests


def badge(url):
    return requests.get(url, verify=False, timeout=60)
