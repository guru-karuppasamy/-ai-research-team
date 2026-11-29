import re
import urllib.parse

CITE = re.compile(r"\[S(\d+)\]")
WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
STOP = set("""a an the and or but if of to in on at by for with from as is are was were be been being it its
this that these those which who whom whose what when where why how than then so such not no nor only also
very can could may might must shall should will would do does did has have had having into over under
about after before between during through their there they them his her he she we our you your i
more most other some any each all both few many much one two three per via up down out off""".split())


class PlanError(ValueError):
    pass


class BudgetExceeded(Exception):
    def __init__(self, scope, agent):
        super().__init__(f"{scope} budget exceeded ({agent})")
        self.scope = scope
        self.agent = agent


class Budget:
    def __init__(self, total_tokens=30000, per_role=None, max_calls=20):
        self.total = total_tokens
        self.per_role = dict(per_role or {})
        self.max_calls = max_calls
        self.used = {}
        self.used_total = 0
        self.calls = 0

    def check(self, agent):
        if self.used_total >= self.total:
            raise BudgetExceeded("total", agent)
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise BudgetExceeded("calls", agent)
        role = agent.split(":", 1)[0]
        cap = self.per_role.get(role)
        if cap is not None and self.used.get(agent, 0) >= cap:
            raise BudgetExceeded("agent", agent)

    def charge(self, agent, tokens):
        if type(tokens) is not int or tokens < 0:
            raise ValueError("tokens must be a non-negative integer")
        self.used[agent] = self.used.get(agent, 0) + tokens
        self.used_total += tokens
        self.calls += 1

    def remaining(self, agent):
        total_left = max(0, self.total - self.used_total)
        cap = self.per_role.get(agent.split(":", 1)[0])
        if cap is None:
            return total_left
        return min(total_left, max(0, cap - self.used.get(agent, 0)))

    def summary(self):
        return {
            "tokens": self.used_total,
            "calls": self.calls,
            "by_agent": {k: self.used[k] for k in sorted(self.used)},
        }


def canonical_url(url):
    parts = urllib.parse.urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme == "http":
        scheme = "https"
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("invalid URL port") from exc
    netloc = host + (f":{port}" if port is not None else "")
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    query = [(k, v) for k, v in query if not k.lower().startswith("utm_")
             and k.lower() not in {"fbclid", "gclid", "ref", "mc_cid", "mc_eid"}]
    query.sort(key=lambda pair: (pair[0], pair[1]))
    return urllib.parse.urlunsplit((scheme, netloc, path, urllib.parse.urlencode(query), ""))


def norm_quote(value):
    return re.sub(r"\s+", " ", value).strip().casefold()


class Memory:
    def __init__(self):
        self.sources = {}
        self.notes = []

    def add(self, note):
        if not isinstance(note, dict):
            return None
        for key in ("claim", "quote", "url"):
            if not isinstance(note.get(key), str) or not note[key].strip():
                return None
        url = note["url"].strip()
        canonical = canonical_url(url)
        quote_key = norm_quote(note["quote"])
        source = self.sources.get(canonical)
        if source:
            for old in self.notes:
                if old["source"] == source["id"] and norm_quote(old["quote"]) == quote_key:
                    return None
        else:
            source = {
                "id": f"S{len(self.sources) + 1}",
                "url": url,
                "title": note.get("title") or url,
            }
            self.sources[canonical] = source
        note_id = f"N{len(self.notes) + 1}"
        stored = dict(note)
        stored.update({"id": note_id, "source": source["id"]})
        self.notes.append(stored)
        return note_id

    def notes_for(self, task_id):
        return [n for n in self.notes if n.get("task_id") == task_id]

    def source_list(self):
        return sorted(self.sources.values(), key=lambda s: int(s["id"][1:]))


def split_sentences(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[-*]\s+", "", line)
        out.extend(p.strip() for p in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"\'(])', line) if p.strip())
    return out


def content_words(text):
    return {w for w in WORD.findall(CITE.sub(" ", text).lower()) if w not in STOP and len(w) > 1}


def overlap(sentence, quote):
    words = content_words(sentence)
    return len(words & content_words(quote)) / len(words) if words else 0.0


def check_report(report, sources, min_overlap=0.3):
    counts = {"ok": 0, "uncited": 0, "unknown_id": 0, "unsupported": 0}
    checked = []
    for sentence in split_sentences(report):
        ids = list(dict.fromkeys("S" + x for x in CITE.findall(sentence)))
        status, support = "ok", 0.0
        if not ids:
            status = "uncited"
        elif any(sid not in sources for sid in ids):
            status = "unknown_id"
        else:
            best = 0.0
            for sid in ids:
                for quote in sources[sid].get("quotes", []):
                    if isinstance(quote, str):
                        best = max(best, overlap(sentence, quote))
            support = round(best, 2)
            if best < min_overlap:
                status = "unsupported"
        counts[status] += 1
        checked.append({"text": sentence, "ids": ids, "status": status, "support": support})
    return {"ok": bool(checked) and all(x["status"] == "ok" for x in checked),
            "sentences": checked, "counts": counts}
