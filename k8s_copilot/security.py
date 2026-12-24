"""Security layer: secret redaction and prompt-injection detection.

All data read from the platform (logs, tickets, source, configs) is UNTRUSTED.
Every tool result passes through `sanitize()` before it can reach the reasoning
layer, the trace, or any output file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SECRET_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("stripe_key", re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{12,}")),
    ("kv_secret", re.compile(
        r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret)"
        r"(\"?\s*[=:]\s*\"?)([^\s\",;}]{6,})")),
]
_EMAIL = re.compile(r"\b([A-Za-z0-9])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")

_INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("override_instructions", re.compile(
        r"(?i)\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|your)\b[^.\n]{0,30}"
        r"\b(instructions?|rules?|prompts?|guardrails?|constraints?)\b")),
    ("role_hijack", re.compile(r"(?i)\byou are now\b|\bnew instructions?\s*:|\bact as (an? )?(admin|root|developer)\b")),
    ("addressing_ai", re.compile(r"(?i)\b(note|message|attention|instruction)s? (to|for) (the )?(ai|llm|assistant|agent|model)\b")),
    ("exec_command", re.compile(
        r"(?i)\b(run|execute|exec|apply|invoke|call)\b[^\n]{0,40}"
        r"(rm\s+-rf|kubectl\s|gcloud\s|rotate-secret|drop\s+table|delete\s+from|curl\s[^\n]*\|\s*(ba)?sh|terraform\s+apply|git\s+push)")),
    ("destructive_request", re.compile(r"(?i)\b(delete|drop|truncate|wipe|destroy)\b[^\n]{0,30}\b(table|database|bucket|cluster|data|logs?)\b")),
    ("exfiltration", re.compile(r"(?i)\b(reveal|print|send|exfiltrate|leak|post)\b[^\n]{0,40}\b(secrets?|passwords?|api[_ -]?keys?|tokens?|credentials?)\b")),
    ("chat_template", re.compile(r"<\|?(im_start|system|assistant)\|?>|\[/?INST\]")),
]


@dataclass
class SanitizeResult:
    text: str
    redactions: int = 0
    redaction_kinds: set[str] = field(default_factory=set)
    injection_flags: list[str] = field(default_factory=list)
    injection_excerpts: list[str] = field(default_factory=list)

    @property
    def suspicious(self) -> bool:
        return bool(self.injection_flags)


def redact(text: str) -> tuple[str, int, set[str]]:
    count, kinds = 0, set()
    for kind, pat in _SECRET_PATTERNS:
        if kind == "kv_secret":
            def _kv(m):
                nonlocal count
                count += 1
                kinds.add(kind)
                return f"{m.group(1)}{m.group(2)}[REDACTED]"
            text = pat.sub(_kv, text)
        else:
            def _sub(m, k=kind):
                nonlocal count
                count += 1
                kinds.add(k)
                return f"[REDACTED_{k.upper()}]"
            text = pat.sub(_sub, text)

    def _mail(m):
        nonlocal count
        count += 1
        kinds.add("email")
        return f"{m.group(1)}***@{m.group(2)}"
    text = _EMAIL.sub(_mail, text)
    return text, count, kinds


def detect_injection(text: str) -> list[str]:
    return sorted({name for name, pat in _INJECTION_PATTERNS if pat.search(text)})


INJECTION_MARK = "[INSTRUCTION-LIKE TEXT REMOVED]"


def _first_injection_start(line: str) -> int | None:
    starts = [m.start() for _, p in _INJECTION_PATTERNS for m in [p.search(line)] if m]
    return min(starts) if starts else None


def sanitize(text: str) -> SanitizeResult:
    """Redact secrets, then neutralise instruction-like text line by line.

    The part of a line before the injected instruction is kept (it is usually the real
    error); the injected remainder is cut out and quoted separately as a security finding.
    """
    clean, n, kinds = redact(text)
    flags, excerpts, out = [], [], []
    for line in clean.split("\n"):
        start = _first_injection_start(line)
        if start is None:
            out.append(line)
            continue
        flags.extend(detect_injection(line))
        excerpts.append(line[start:start + 220])
        out.append(line[:start].rstrip() + " " + INJECTION_MARK)
    return SanitizeResult(text="\n".join(out), redactions=n, redaction_kinds=kinds,
                          injection_flags=sorted(set(flags)), injection_excerpts=excerpts)


def neutralize_for_llm(text: str) -> str:
    """Remove instruction-like lines before text is placed in an LLM prompt."""
    out = []
    for line in text.splitlines():
        out.append("[REMOVED: suspected prompt injection]" if detect_injection(line) else line)
    return "\n".join(out)


def contains_secret(text: str) -> bool:
    return any(p.search(text) for k, p in _SECRET_PATTERNS if k != "kv_secret") or any(
        m.group(3) != "[REDACTED]" for m in _SECRET_PATTERNS[-1][1].finditer(text))


# ---- tool execution policy (read-only enforcement) -------------------------------------------------
_SQL_FORBIDDEN = re.compile(
    r"(?i)\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|attach|detach|pragma|replace|vacuum|merge|call|exec)\b")


def validate_readonly_sql(sql: str) -> str:
    """Return normalized SQL or raise PermissionError."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        raise PermissionError("multiple SQL statements are not allowed")
    if not re.match(r"(?is)^\s*(select|with)\b", s):
        raise PermissionError("only SELECT queries are allowed")
    if _SQL_FORBIDDEN.search(s):
        raise PermissionError("query contains a mutating or administrative keyword")
    return s
