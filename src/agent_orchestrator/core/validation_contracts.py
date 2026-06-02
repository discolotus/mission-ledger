"""Validation contract extraction helpers."""

from __future__ import annotations

import re

from agent_orchestrator.core.models import ValidationAssertion, ValidationMethod

ValidationAssumption = tuple[str, ValidationMethod, tuple[str, ...], bool]

CONTRACT_HEADINGS = {
    "acceptance criteria",
    "definition of done",
    "requirements",
}

CHECKBOX_RE = re.compile(r"^\s*[-*]\s*\[[ xX]\]\s+(?P<text>.+?)\s*$")
BULLET_RE = re.compile(r"^\s*[-*]\s+(?P<text>.+?)\s*$")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(?P<title>.+?)\s*$")

_EXPLICIT_METHOD_RE = re.compile(r"^\[(?P<method>behavior|screenshot|static|test|automated_test|scrutiny|docs|documentation|human_review|manual)\]\s*", re.IGNORECASE)
_BEHAVIOR_PREFIX_RE = re.compile(r"^Behavior:\s*", re.IGNORECASE)
_STATIC_PREFIX_RE = re.compile(r"^(?:Test|Tests|Automated test|Automated tests):\s*", re.IGNORECASE)
_SCRUTINY_PREFIX_RE = re.compile(r"^(?:Docs|Documentation|Review):\s*", re.IGNORECASE)


def infer_validation_assumption(text: str) -> ValidationAssumption:
    """Infer how an assertion should be validated and what evidence to expect.

    The deterministic planner cannot know exact project commands yet, but it can
    avoid vague reviewer-centric contracts. The method is a routing hint for
    later validators, not a final verdict.
    """
    statement = text.strip()
    explicit = _EXPLICIT_METHOD_RE.match(statement)
    if explicit:
        raw_method = explicit.group("method").lower()
        statement = _EXPLICIT_METHOD_RE.sub("", statement).strip()
        method, human_review_required = _normalize_explicit_method(raw_method)
        return statement, method, _evidence_for(method, statement), human_review_required
    if _BEHAVIOR_PREFIX_RE.match(text):
        statement = _BEHAVIOR_PREFIX_RE.sub("", text).strip()
        return statement, "behavior", _evidence_for("behavior", statement), False
    if _STATIC_PREFIX_RE.match(text):
        statement = _STATIC_PREFIX_RE.sub("", text).strip()
        return statement, "static", _evidence_for("static", statement), False
    if _SCRUTINY_PREFIX_RE.match(text):
        statement = _SCRUTINY_PREFIX_RE.sub("", text).strip()
        return statement, "scrutiny", _evidence_for("scrutiny", statement), False

    method = _infer_method_from_statement(statement)
    return statement, method, _evidence_for(method, statement), False


def _extract_method_and_statement(text: str) -> ValidationAssumption:
    return infer_validation_assumption(text)


def _normalize_explicit_method(raw_method: str) -> tuple[ValidationMethod, bool]:
    if raw_method in {"behavior", "screenshot"}:
        return "behavior", False
    if raw_method in {"static", "test", "automated_test"}:
        return "static", False
    # Legacy/manual markers are accepted as input annotations only. Generated
    # contracts stay reviewer-agnostic and describe inspectable behavior.
    return "scrutiny", True


def _infer_method_from_statement(statement: str) -> ValidationMethod:
    text = statement.lower()
    if any(token in text for token in ("automated test", "tests cover", "pytest", "unit test", "integration test", "test mode")):
        return "static"
    if any(token in text for token in ("injectable clock", "tick callback", "without wall-clock", "does not sleep")):
        return "static"
    if any(token in text for token in ("screenshot", "screen", "button", "form", "page", "browser")):
        return "behavior"
    if any(token in text for token in ("cli exposes", "terminal output", "keyboard", "pause", "resume", "quit")):
        return "behavior"
    if any(token in text for token in ("readme", "document", "docs", "example session", "install/run/test")):
        return "scrutiny"
    return "scrutiny"


def _evidence_for(method: ValidationMethod, statement: str) -> tuple[str, ...]:
    text = statement.lower()
    if method == "behavior":
        if "cli" in text or "command" in text:
            return ("CLI smoke transcript or behavior-check log showing the command works.",)
        return ("Behavior QA artifact, screenshot, trace, or transcript showing the user-visible behavior.",)
    if method == "static":
        if "sleep" in text or "clock" in text or "tick" in text:
            return ("Automated test output proving the implementation works without wall-clock sleeps.",)
        return ("Automated test, lint, typecheck, or other host validation output.",)
    if method == "scrutiny":
        if "readme" in text or "install/run/test" in text:
            return ("Documentation diff plus rendered/readable install, run, and test instructions.",)
        return ("Code/documentation diff reviewed against the assertion.",)
    return ("Concrete artifact evidence showing the behavior satisfies the assertion.",)


def extract_validation_contract(
    body: str,
    *,
    source: str,
    title: str | None = None,
) -> tuple[ValidationAssertion, ...]:
    """Extract assertions from markdown acceptance criteria sections."""

    items: list[ValidationAssumption] = []
    in_contract_section = False

    for line in body.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            normalized = heading.group("title").strip().rstrip(":").lower()
            in_contract_section = normalized in CONTRACT_HEADINGS
            continue

        checkbox = CHECKBOX_RE.match(line)
        if checkbox:
            stmt, method, evidence, human_review_required = _extract_method_and_statement(checkbox.group("text"))
            items.append((_clean_statement(stmt), method, evidence, human_review_required))
            continue

        if in_contract_section:
            bullet = BULLET_RE.match(line)
            if bullet:
                stmt, method, evidence, human_review_required = _extract_method_and_statement(bullet.group("text"))
                items.append((_clean_statement(stmt), method, evidence, human_review_required))

    items = [(stmt, method, evidence, human_review_required) for stmt, method, evidence, human_review_required in items if stmt]
    if not items:
        fallback = title or _first_nonempty_line(body) or "unspecified task"
        items = [(f"Complete the requested work: {fallback}", "scrutiny", _evidence_for("scrutiny", fallback), False)]
        source = f"{source}:fallback"

    return tuple(
        ValidationAssertion(
            id=f"AC-{index:03d}",
            statement=stmt,
            source=source,
            required=True,
            method=method,
            evidence=evidence,
            human_review_required=human_review_required,
        )
        for index, (stmt, method, evidence, human_review_required) in enumerate(items, start=1)
    )


def _clean_statement(text: str) -> str:
    return text.strip().rstrip()


def _first_nonempty_line(body: str) -> str | None:
    for line in body.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped
    return None
