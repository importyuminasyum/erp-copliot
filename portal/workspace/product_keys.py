"""Explicit product aliases only. Never join measurements by date or a partial number."""
import json
import re
import unicodedata
from pathlib import Path

from django.conf import settings
from rest_framework.exceptions import ValidationError

from app.flow.workcase_model import valid_number

KINDS = ("name", "code", "ecn", "ecr", "lot", "serial")
LABELS = {"Box": "박스", "Plate": "플레이트", "Cover": "커버"}
PREFIX = re.compile(
    r"^(제품명|품명|품번|제품번호|ecn|ecr|lot|시리얼|serial|s/n)"
    r"(?:\s*(?:번호|no\.?))?(?:\s*[:#]\s*|\s+)(.+)$", re.I)
NAMES = {"제품명": "name", "품명": "name", "품번": "code", "제품번호": "code",
         "시리얼": "serial", "s/n": "serial"}


def norm(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


class Query:
    def __init__(self, params):
        raw = unicodedata.normalize("NFKC", params.get("q", "")).strip()
        self.kind = params.get("kind", "auto")
        if (self.kind not in ("auto", *KINDS) or not raw or len(raw) > 140
                or not raw.isprintable() or raw in ("%", "_")):
            raise ValidationError("제품명이나 검색할 번호를 입력하세요.")
        self.values = [raw]
        prefix = PREFIX.match(raw)
        if prefix:
            key, value = prefix[1].casefold(), prefix[2].strip()
            kind = NAMES.get(key, key)
            if self.accepts(kind) and value:
                self.kind = kind
                self.values.append(value)
                if kind in ("ecn", "ecr", "lot") and not value.upper().startswith(kind.upper()):
                    self.values.append(kind.upper() + "-" + value)
        self.terms = {norm(x) for x in self.values}

    def accepts(self, kind):
        return self.kind in ("auto", kind)

    def matches(self, kind, value):
        if not value or not self.accepts(kind):
            return False
        key = norm(value)
        return key in self.terms or (kind == "name" and any(t in key for t in self.terms))


def published(source):
    """Optional staff-visible index. Its presence never grants read access to a document."""
    if not settings.PRODUCT_LINKS:
        return {}, ""
    try:
        data = json.loads(Path(settings.PRODUCT_LINKS).read_text(encoding="utf-8"))
        if data["source"] != source or not isinstance(data["products"], list):
            raise ValueError
        result = {}
        for entry in data["products"]:
            key = entry["id"]
            if not valid_number(key) or key in result:
                raise ValueError
            aliases = {}
            for kind in KINDS:
                values = entry.get(kind, [])
                if not isinstance(values, list) or not all(
                        isinstance(v, str) and 0 < len(v.strip()) <= 140 and v.isprintable() for v in values):
                    raise ValueError
                aliases[kind] = list(dict.fromkeys(values))
            if source == "erp":
                documents = entry.get("documents", [])
                if not isinstance(documents, list):
                    raise ValueError
                rows = [(r["team"], r["number"]) for r in documents]
                if not all(t in ("생산","구매","품질","영업") and valid_number(n) for t,n in rows):
                    raise ValueError
                aliases["documents"] = list(dict.fromkeys(rows))
            result[key] = aliases
        return result, ""
    except (KeyError, OSError, ValueError, TypeError, AttributeError):
        return {}, "공유 대응표를 확인할 수 없어 원천 자료에서만 검색했습니다."


def candidate(key, name, code, aliases, query):
    matches = [{"kind": kind, "value": value} for kind in KINDS
               for value in dict.fromkeys(aliases.get(kind, [])) if query.matches(kind, value)]
    if matches:
        return {"id": key, "name": name, "code": code, "matches": matches}
