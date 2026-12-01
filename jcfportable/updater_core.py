"""Comparaison des numéros de version (commun au PC et à Android, sans Qt)."""
import re


def parse_version(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def is_newer(remote, local):
    return parse_version(remote) > parse_version(local)
