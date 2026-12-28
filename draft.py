"""Ordered model membership and explicit default independent of list position."""
from dataclasses import dataclass, field


@dataclass
class Selection:
    enabled: list[str] = field(default_factory=list)
    default: str = ""
    focused: str = ""
    touched: bool = False

    def replace(self, ids):
        self.enabled=list(dict.fromkeys(s for s in ids if s))
        self.default=self.enabled[0] if self.enabled else ""

    def project(self, default, extra):
        default=default.strip()
        others=[s.strip() for s in extra.replace("，",",").split(",")]
        if self.default and self.default!=default:
            others.append(self.default)
        return list(dict.fromkeys(s for s in [default,*others] if s))

    def recommend(self, ids):
        if not self.touched and not self.enabled and ids:
            self.replace(["gpt-6.3-astra" if "gpt-6.3-astra" in ids else next(iter(ids))])
            return True
        return False
