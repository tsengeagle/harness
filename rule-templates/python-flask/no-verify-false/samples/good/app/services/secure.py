import requests


def badge(url, ca):
    return requests.get(url, verify=ca, timeout=60)
