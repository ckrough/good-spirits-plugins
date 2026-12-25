"""Grade one draft with the external profile grader's public functions.

Run in the grader's environment: `uv run --frozen --env-file KEYS --project GRADER python grade_draft.py`.
Reads {"draft", "name", "shelter", "attributes", "judge_model", "runs", "rules_only",
"allow_missing_sections", "grader"} as JSON on stdin and prints one JSON object on stdout. `shelter` is the
record's; `grader` holds the shelter name and wording the grader expects instead. No grader code is copied
here, and the judge never reads or writes a cache. The text helpers import nothing from the grader, so
the tests run without it.
"""

from __future__ import annotations

import html
import json
import re
import sys
from typing import Any

SECTIONS = 4
JUDGE_RUNS = 3


def draft_html(draft: str) -> str:
    """The draft as the HTML a profile page carries: a bold heading, then one paragraph per block."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", draft.strip()) if b.strip()]
    out = []
    for block in blocks:
        first, _, rest = block.partition("\n")
        if re.fullmatch(r"[A-Z][A-Z ]+", first.strip()) and rest.strip() == "":
            out.append(f"<p><strong>{html.escape(first.strip())}</strong></p>")
        elif re.fullmatch(r"[A-Z][A-Z ]+", first.strip()):
            out.append(f"<p><strong>{html.escape(first.strip())}</strong><br />\n{html.escape(rest.strip())}</p>")
        else:
            out.append(f"<p>{html.escape(block)}</p>")
    return "\n".join(out)


def attribute_labels(attributes: dict[str, str]) -> list[str]:
    """Listing attributes as the labels the grader's parser reads: `Dogs - Good with Dogs`."""
    return [f"{key} - {value}" for key, value in attributes.items() if key in ("Kids", "Dogs", "Cats")]


def swap(text: str, old: str, new: str) -> str:
    """Replace every `old` with `new`, in any case and across line breaks."""
    pattern = r"\s+".join(re.escape(word) for word in re.split(r"\s+", old))
    return re.sub(pattern, lambda _: new, text, flags=re.IGNORECASE)


def grader_text(draft: str, shelter: str, grader: dict[str, Any]) -> str:
    """The draft as the grader expects it: its name for the shelter in place of the record's, then its wording."""
    if shelter and grader.get("shelter"):
        draft = swap(draft, shelter, grader["shelter"])
    for old, new in grader.get("wording", {}).items():
        draft = swap(draft, old, new)
    return draft


def record_for(request: dict[str, Any]) -> dict[str, Any]:
    """The normalized WordPress record `parse_wordpress` takes."""
    draft = grader_text(request["draft"], request.get("shelter", ""), request.get("grader", {}))
    return {
        "slug": "draft",
        "link": "https://example.invalid/draft",
        "name": request["name"],
        "html": draft_html(draft),
        "behavior": attribute_labels(request.get("attributes", {})),
        "featured": None,
    }


class _Recorder:
    """Wraps the Anthropic client so usage and the served model are kept; the grader discards both."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self.usage: dict[str, int] = {}
        self.models: set[str] = set()
        self.messages = self

    def create(self, **kwargs: Any) -> Any:
        """Forward one request and record what came back."""
        response = self._client.messages.create(**kwargs)
        self.models.add(str(response.model))
        for key in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            self.usage[key] = self.usage.get(key, 0) + int(getattr(response.usage, key, 0) or 0)
        return response


def grade(request: dict[str, Any]) -> dict[str, Any]:
    """Score one draft. Returns {"ok": False, "error_class", "detail"} when it cannot be graded."""
    from profile_grader import judge, score
    from profile_grader.metrics import compute
    from profile_grader.parse import parse_wordpress

    try:
        profile = parse_wordpress(record_for(request), "dog")
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "error_class": "parse_failure", "detail": repr(error)}
    present = sum(1 for k in ("about", "others", "training", "struggles") if profile.sections.get(k))
    if present < SECTIONS and not request.get("allow_missing_sections"):
        return {"ok": False, "error_class": "parse_failure", "detail": f"{present} of {SECTIONS} sections parsed"}
    metrics = compute(profile)
    out: dict[str, Any] = {"ok": True, "words": metrics.body_words, "grader_flags": list(metrics.flags)}
    weights = {d: spec.weight for d, spec in score.DIMENSIONS.items()}
    if request.get("rules_only"):
        out.update(scores={d: float(v) for d, v in metrics.scores.items()}, weights=weights, judged=[], usage={}, model=None)
        return out
    import anthropic

    recorder = _Recorder(anthropic.Anthropic())
    settings = judge.JudgeSettings(model=request.get("judge_model") or judge.DEFAULT_MODEL, client=recorder)  # ty: ignore[invalid-argument-type]
    try:
        result = judge.judge_profile(profile, metrics, runs=int(request.get("runs", JUDGE_RUNS)), settings=settings)
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "error_class": "grader_failure", "detail": repr(error)}
    combined = score.combine(profile, metrics, result)
    out.update(
        scores=combined.dim_scores,
        weights=weights,
        judged=[d for d in weights if d not in metrics.scores],
        rationales=result.rationales,
        quotes=result.quotes,
        shortfalls=result.shortfalls,
        grader_flags=combined.flags,
        usage=recorder.usage,
        model=min(recorder.models) if recorder.models else None,
    )
    return out


def ready() -> dict[str, Any]:
    """Whether a draft could be graded now: the grader loads and the judge has a key. Calls no model."""
    try:
        import anthropic
        from profile_grader import judge, score  # noqa: F401
        from profile_grader.metrics import compute  # noqa: F401
        from profile_grader.parse import parse_wordpress  # noqa: F401

        client = anthropic.Anthropic()
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "detail": repr(error)}
    if not (client.api_key or client.auth_token):
        return {"ok": False, "detail": "no API key is set"}
    return {"ok": True}


def main() -> int:
    """Read the request from stdin, grade it, print the answer. {"ready": true} asks only whether it could."""
    request = json.loads(sys.stdin.read())
    print(json.dumps(ready() if request.get("ready") else grade(request)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
