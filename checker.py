"""Check an answer against the sentences in a support policy."""

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

LOW = 0.40
HIGH = 0.75
OFF_TOPIC = 0.20

STOPWORDS = frozenset("""
    a an the is are be was were to of for within on and we you
    will our your us it in with by or if at from can may this that
    all any after before has have they their as
""".split())

NUMBER_WORDS = {
    word: value
    for value, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        start=1,
    )
}
NUMBER_WORDS.update({
    f"twenty {word}": 20 + value
    for word, value in NUMBER_WORDS.items()
    if value < 10
})
NUMBER_WORDS["thirty"] = 30

NUMBER_WORD_PATTERN = "|".join(
    word.replace(" ", r"[\s-]+")
    for word in sorted(NUMBER_WORDS, key=len, reverse=True)
)
UNIT_PATTERN = (
    r"(?:(?:business|calendar)[\s-]+)?days?|weeks?|months?|years?|"
    r"hours?|minutes?|seconds?|dollars?|percent"
)
QUANTITY_PATTERN = re.compile(
    rf"(?<!\w)(?:(?P<time>\d{{1,2}}:[0-5]\d)(?!\w)|"
    rf"(?P<currency>\$\s*)?(?P<number>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?"
    rf"|\d+(?:\.\d+)?|\.\d+|{NUMBER_WORD_PATTERN})(?!\w)"
    rf"(?:[\s-]*(?P<unit>{UNIT_PATTERN})\b|\s*(?P<percent>%))?)"
)
NEGATION_PATTERN = re.compile(r"\b(?:not|no|never|cannot|won['’]t)\b|\bnon[-‑]")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|[\r\n]+")
BULLET_MARKER = re.compile(r"^\s*[-*•]\s+")
WORD_PATTERN = re.compile(r"[^\W\d_]+")
CONSONANTS = frozenset("bcdfghjklmnpqrstvwxyz")

Quantity = tuple[str, str]


class ClaimResult(TypedDict):
    claim: str
    verdict: str
    evidence: str | None
    score: float
    reason: str


class CheckResult(TypedDict):
    claims: list[ClaimResult]
    off_topic: bool


def _sentences(text: str) -> list[str]:
    sentences = []
    for segment in SENTENCE_BREAK.split(text):
        sentence = BULLET_MARKER.sub("", segment).strip()
        if sentence:
            sentences.append(sentence)
    return sentences


def _stem(word: str) -> str:
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) >= len(suffix) + 3:
            root = word[:-len(suffix)]
            if len(root) > 3 and root[-1] == root[-2] and root[-1] in CONSONANTS:
                return root[:-1]
            return root
    if len(word) >= 5 and word.endswith(("sses", "xes", "zes", "ches", "shes")):
        return word[:-2]
    if len(word) >= 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _analyze(sentence: str) -> tuple[set[str], set[Quantity], bool]:
    sentence = sentence.lower()
    negated = NEGATION_PATTERN.search(sentence) is not None
    sentence = NEGATION_PATTERN.sub(
        lambda match: "" if match.group().startswith("non") else " ", sentence
    )
    quantities: set[Quantity] = set()

    def take_quantity(match: re.Match[str]) -> str:
        if match["time"]:
            hour, minute = match["time"].split(":")
            quantities.add(("time", f"{int(hour):02d}:{minute}"))
            return " "

        unit = match["unit"] or ""
        if match["currency"]:
            unit = "dollar"
        elif match["percent"]:
            unit = "percent"
        unit = " ".join(unit.replace("-", " ").split()).removesuffix("s")

        number = " ".join(match["number"].replace("-", " ").split())
        if number in NUMBER_WORDS:
            value = str(NUMBER_WORDS[number])
        else:
            value = format(Decimal(number.replace(",", "")), "f")
            if "." in value:
                value = value.rstrip("0").rstrip(".")

        quantities.add((unit, value))
        return f" {unit} "

    words = WORD_PATTERN.findall(QUANTITY_PATTERN.sub(take_quantity, sentence))
    tokens = {_stem(word) for word in words if word not in STOPWORDS}
    return tokens, quantities, negated


def _show_quantity(unit: str, value: str) -> str:
    if unit == "dollar":
        return f"${value}"
    if unit == "percent":
        return f"{value}%"
    if unit in ("", "time"):
        return value
    return f"{value} {unit}" if value == "1" else f"{value} {unit}s"


def _verdict(
    score: float,
    missing_words: set[str],
    claim_quantities: set[Quantity],
    evidence_quantities: set[Quantity],
    claim_negated: bool,
    evidence_negated: bool,
) -> tuple[str, str]:
    missing_text = "missing from reference: " + ", ".join(sorted(missing_words))
    if score < LOW:
        return "unsupported", missing_text if missing_words else "no content words to compare"
    if claim_negated != evidence_negated:
        side = "answer" if claim_negated else "reference"
        return "contradicted", f"negation appears only in the {side}"

    unmentioned = []
    for unit, value in sorted(claim_quantities - evidence_quantities):
        quantity = _show_quantity(unit, value)
        alternatives = sorted(
            _show_quantity(other_unit, other_value)
            for other_unit, other_value in evidence_quantities
            if other_unit == unit
        )
        if alternatives:
            return "contradicted", f"answer says {quantity}, reference says {' or '.join(alternatives)}"
        unmentioned.append(quantity)
    if unmentioned:
        return "partial", f"reference doesn't mention {', '.join(unmentioned)}"
    if score < HIGH:
        return "partial", missing_text
    return "supported", "strong word overlap and compatible numbers and negation"


def check_answer(reference: str, answer: str) -> CheckResult:
    """Return ordered claim verdicts and an overall off-topic flag."""
    reference_sentences = [(sentence, *_analyze(sentence)) for sentence in _sentences(reference)]
    claims: list[ClaimResult] = []
    for claim in _sentences(answer):
        tokens, quantities, negated = _analyze(claim)
        evidence = None
        evidence_quantities: set[Quantity] = set()
        evidence_negated = False
        matched_count = 0
        missing_words = tokens

        for sentence, sentence_tokens, sentence_quantities, sentence_negated in reference_sentences:
            overlap_count = len(tokens & sentence_tokens)
            if overlap_count > matched_count:
                matched_count = overlap_count
                evidence = sentence
                evidence_quantities = sentence_quantities
                evidence_negated = sentence_negated
                missing_words = tokens - sentence_tokens

        score = matched_count / len(tokens) if tokens else 0.0
        verdict, reason = _verdict(
            score, missing_words, quantities, evidence_quantities, negated, evidence_negated
        )
        claims.append({
            "claim": claim,
            "verdict": verdict,
            "evidence": evidence,
            "score": score,
            "reason": reason,
        })

    return {
        "claims": claims,
        "off_topic": bool(claims) and all(claim["score"] < OFF_TOPIC for claim in claims),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="UTF-8 policy text file")
    parser.add_argument("answer", type=Path, help="UTF-8 answer text file")
    parser.add_argument("--json", action="store_true", help="emit the result as JSON")
    args = parser.parse_args()

    try:
        reference = args.reference.read_text(encoding="utf-8")
        answer = args.answer.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"checker: {error}", file=sys.stderr)
        return 1

    result = check_answer(reference, answer)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    for claim in result["claims"]:
        print(f"[{claim['verdict']} {claim['score']:.3f}] {claim['claim']} "
              f"({claim['reason']})", end="")
        if claim["evidence"] is not None:
            print(f" | Evidence: {claim['evidence']}", end="")
        print()
    if not result["claims"]:
        print("No claims.")
    print(f"Off topic: {'yes' if result['off_topic'] else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
