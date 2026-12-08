"""Topology helpers on top of backend.enrichment (the team's loader + YAML files).

A topology YAML lists components with `dependencies` (what each one relies on), plus optional
`external` services that do not log. Names match case-insensitively.
"""
from pathlib import Path

from backend.enrichment.topology_loader import load_topology_config


class Topology:
    def __init__(self, path: str | Path | None):
        cfg = {}
        if path:
            try:
                cfg = load_topology_config(path)
            except FileNotFoundError:
                cfg = {}
        self.path = str(path) if path else None
        self.components = {str(k).lower(): (v or {}) for k, v in (cfg.get("components") or {}).items()}
        self.external = {str(k).lower(): (v or {}) for k, v in (cfg.get("external") or {}).items()}
        self.defaults = cfg.get("defaults") or {}
        self.names = {str(k).lower(): str(k) for k in list((cfg.get("components") or {})) + list((cfg.get("external") or {}))}

    def name(self, c: str) -> str:
        return self.names.get(str(c).lower(), str(c))

    def deps(self, c: str) -> list[str]:
        return [str(d).lower() for d in (self.components.get(str(c).lower(), {}).get("dependencies") or [])]

    def all_deps(self, c: str) -> set[str]:
        """Everything `c` depends on, directly or through others."""
        seen, todo = set(), self.deps(c)
        while todo:
            d = todo.pop()
            if d not in seen:
                seen.add(d)
                todo.extend(self.deps(d))
        return seen

    def related(self, a: set[str], b: set[str]) -> bool:
        """True if any component in `a` depends on one in `b`, or the other way round."""
        a, b = {x.lower() for x in a}, {x.lower() for x in b}
        return any(y in self.all_deps(x) for x in a for y in b) or any(x in self.all_deps(y) for x in a for y in b)

    def hosts(self, c: str) -> list[str]:
        """Hosts the topology lists for a component (OpenStack: the single compute host)."""
        hosts = self.components.get(str(c).lower(), {}).get("hosts")
        return [str(h) for h in hosts] if isinstance(hosts, list) else []   # BGL topology stores a host COUNT

    def info(self, c: str) -> dict:
        d = self.components.get(str(c).lower()) or self.external.get(str(c).lower()) or {}
        return {"role": d.get("component_role", self.defaults.get("component_role", "unknown")),
                "layer": d.get("layer", self.defaults.get("layer", "unknown")),
                "dependencies": [self.name(x) for x in self.deps(c)],
                "logs": str(c).lower() in self.components}

    def upstream_share(self, c: str, affected: list[str]) -> float:
        """Share of the OTHER affected components that depend on `c` (0..1)."""
        others = [x for x in affected if x.lower() != str(c).lower()]
        if not others:
            return 0.0
        return sum(str(c).lower() in self.all_deps(o) for o in others) / len(others)

    def silent_dependencies(self, c: str, observed: set[str]) -> list[str]:
        """Dependencies of `c` that wrote no abnormal lines here (e.g. libvirt, glance): suspects without logs."""
        obs = {o.lower() for o in observed}
        return [self.name(d) for d in self.deps(c) if d not in obs]
