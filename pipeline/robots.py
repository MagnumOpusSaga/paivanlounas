"""robots.txt rules for the fetch paths (L-022, T15 dry run; production wiring = T32).

RFC 9309 (the Robots Exclusion Protocol), not urllib.robotparser: the standard library takes the FIRST matching line instead
of the longest one (Antell: "Disallow: /wp-admin/" + "Allow: /wp-admin/admin-ajax.php"), has no "*" / "$" wildcards and treats
401/403 as "everything forbidden", where RFC 9309 says any 4xx answer means there are no rules.

No own bot name (Branu 30.11.: "joo mut ei bot nimee"): pages are fetched as a generic crawler, so the "*" group (or the absence
of one) decides what may be fetched. A page whose robots.txt shuts out Anthropic's agents may still be read by the rule reader
but is not sent to Claude (AI_AGENTS).

    rb = Robots()                 # one cache per run: robots.txt is fetched once per site
    rb.fetch_ok(url)              # may the page be fetched at all ("*")
    rb.ai_ok(url)                 # may its text be sent to Claude (fetch_ok and no Anthropic agent shut out)
    rb.status(url)                # "rules" | "none" (no robots.txt / 4xx) | "unreachable" (5xx, 429, network)
"""
import re, threading, urllib.error, urllib.parse, urllib.request

# same browser-like header the readers already send (L-022: no new user agent)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "fi,en;q=0.8"}
AI_AGENTS = ("claudebot", "anthropic-ai", "claude-web", "claude-user", "claude-searchbot")
MAX_BYTES = 500 * 1024  # RFC 9309 2.5: parse at least the first 500 KiB


class Groups(dict):
    """{agent: [(allow, pattern), ...]} + .signals {agent: {"ai-input": "no", ...}} (Content-Signal lines, e.g. Cloudflare's
    managed robots.txt: "Content-Signal: search=yes,ai-train=no"; ai-input = content fed to an AI model, which is what the
    AI reader does)."""
    signals = None


def parse(text):
    """{agent (lower case): [(allow, pattern), ...]}; groups for the same agent are merged (RFC 9309 2.2.1)."""
    groups, agents, in_rules = Groups(), [], False
    groups.signals = {}
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, val = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            tok = re.split(r"[/\s]", val.lower(), 1)[0]
            if tok:
                agents.append(tok)
                groups.setdefault(tok, [])
        elif key in ("allow", "disallow"):
            in_rules = True
            if val and agents:  # an empty Disallow forbids nothing
                for a in agents:
                    groups[a].append((key == "allow", val))
        elif key == "content-signal":
            for a in agents:
                for kv in val.split(","):
                    k, _, v = kv.partition("=")
                    if k.strip():
                        groups.signals.setdefault(a, {})[k.strip().lower()] = v.strip().lower()
        # sitemap, crawl-delay etc. do not end a group and set no rules
    return groups


def _rx(pattern):
    body = pattern[:-1] if pattern.endswith("$") else pattern
    rx = ".*".join(re.escape(_norm(p)) for p in body.split("*"))
    return re.compile(rx + ("$" if pattern.endswith("$") else ""))


def _norm(p):
    # compare with percent-encoding of non-ASCII made uniform (RFC 9309 2.2.2)
    return urllib.parse.quote(urllib.parse.unquote(p), safe="/?&=:;@!$'()*+,~%-._")


def allowed(groups, agents, path):
    """agents = product tokens the crawler answers to, most specific first; "*" is used only when none of them has a group.
    The longest matching rule wins, Allow wins a tie (RFC 9309 2.2.2). /robots.txt itself is always allowed."""
    if path.split("?")[0] == "/robots.txt":
        return True
    rules = None
    for a in agents:
        if a in groups:
            rules = groups[a]
            break
    if rules is None:
        rules = groups.get("*", [])
    p = _norm(path or "/")
    best = (-1, True)
    for allow, pat in rules:
        if _rx(pat).match(p):
            n = len(pat)
            if n > best[0] or (n == best[0] and allow):
                best = (n, allow)
    return best[1]


def _fetch(url, timeout):
    """(status, text, why): status "rules", "none" or "unreachable"; why = HTTP code or error name."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:  # follows redirects
            return "rules", r.read(MAX_BYTES).decode("utf-8", "replace"), str(r.status)
    except urllib.error.HTTPError as e:
        if e.code == 429 or e.code >= 500:
            return "unreachable", "", str(e.code)
        return "none", "", str(e.code)  # 4xx incl. 401/403: no rules (RFC 9309 2.3.1.3)
    except Exception as e:
        return "unreachable", "", type(e).__name__


class Robots:
    def __init__(self, fetch=None, timeout=10, unreachable_ok=False):
        """unreachable_ok: RFC 9309 says an unreachable robots.txt means "fetch nothing"; T32 decides whether production
        follows that (the dry run counts these sites separately)."""
        self._fetch = fetch or (lambda u: _fetch(u, timeout))
        self._cache, self._lock = {}, threading.Lock()
        self.unreachable_ok = unreachable_ok

    def _site(self, url):
        s = urllib.parse.urlsplit(url)
        key = f"{s.scheme}://{s.netloc}".lower()
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        st, text, why = (tuple(self._fetch(key + "/robots.txt")) + ("",))[:3]
        res = (st, parse(text) if st == "rules" else {}, why)
        with self._lock:
            self._cache[key] = res
        return res

    @staticmethod
    def _path(url):
        s = urllib.parse.urlsplit(url)
        return (s.path or "/") + ("?" + s.query if s.query else "")

    def status(self, url):
        return self._site(url)[0]

    def why(self, url):
        return self._site(url)[2]

    def fetch_ok(self, url):
        st, g, _ = self._site(url)
        if st == "unreachable":
            return self.unreachable_ok
        return allowed(g, [], self._path(url))

    def ai_ok(self, url):
        if not self.fetch_ok(url):
            return False
        g = self._site(url)[1]
        path = self._path(url)
        return all(allowed(g, [a], path) for a in AI_AGENTS) and self.ai_signal_ok(url)

    def ai_signal_ok(self, url):
        """False when the site's Content-Signal says ai-input=no for us ("*") or for an Anthropic agent."""
        g = self._site(url)[1]
        sig = getattr(g, "signals", None) or {}
        return all(sig.get(a, {}).get("ai-input") != "no" for a in ("*",) + AI_AGENTS if a in sig)
