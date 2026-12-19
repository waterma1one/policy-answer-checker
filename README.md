# Policy answer checker

Check which claims in a support answer match a written policy. Requires Python 3.10+ and uses only the standard library.

## Run

```sh
python -m checker examples/policy.txt examples/quickstart.txt
```

```text
[supported 1.000] After delivery, you can return items within thirty days. (strong word overlap and compatible numbers and negation) | Evidence: We accept returns on items within 30 days of delivery.
[unsupported 0.333] Return pickup is free. (missing from reference: free, pickup) | Evidence: We accept returns on items within 30 days of delivery.
Off topic: no
```

Pass your own two UTF-8 text files in the same order. Add `--json` for machine-readable output. The library function `check_answer(reference, answer)` returns the same object, with `claims` and `off_topic`. Each claim has `claim`, `verdict`, `evidence`, `score`, and `reason`.

Run all tests with `python -m unittest`. Use `python3` on systems that expose Python 3 under that name.

## How it works

1. Split the policy and answer into sentences and bullet lines.
2. Extract numeric values with their units and detect negation before cleaning the words.
3. Lowercase, discard punctuation and common function words, and strip simple suffixes.
4. Score each policy sentence by the fraction of distinct claim words it covers. Keep the earliest sentence at the best score.
5. Apply the overlap thresholds and check whether numbers and negation agree with that sentence.
6. Return the scores, evidence, and reasons. Evidence is null at zero overlap.

| Verdict | Rule |
| --- | --- |
| `supported` | Score at least 0.75, all claim quantities present, and negation agrees. |
| `contradicted` | Score at least 0.40 and negation differs or the evidence gives a different value for the claimed unit. |
| `partial` | Score at least 0.40 with no contradiction, and either the score is below 0.75 or the evidence is silent on a claimed quantity. |
| `unsupported` | Score below 0.40. |

A nonempty answer is marked off topic when every claim scores below 0.20.

## Cases

| Case | Claim | Score | Verdict |
| --- | --- | ---: | --- |
| `contradicts` | We accept returns on items within 60 days of delivery. | 1.000 | contradicted |
| `contradicts` | Gift cards are refundable. | 1.000 | contradicted |
| `in_between` | After delivery, you can return items within thirty days. | 1.000 | supported |
| `in_between` | Refunds go to the original payment method and include an emailed receipt. | 0.625 | partial |
| `in_between` | Return pickup is free. | 0.333 | unsupported |
| `in_between` | Refunds go to the original payment method within 48 hours. | 0.833 | partial |
| `off_topic` | Saturn has icy rings. | 0.000 | unsupported |
| `supported` | You pay shipping on standard returns. | 1.000 | supported |
| `supported` | For damaged items, we cover shipping for returns. | 1.000 | supported |
| `supported` | We refund to your original payment method. | 1.000 | supported |
| `unsupported` | Return pickup is free. | 0.333 | unsupported |
| `unsupported` | We offer a loyalty discount. | 0.000 | unsupported |

Only the astronomy case is off topic. The test suite checks that every fixture score is more than 0.05 from each threshold.

## Where it gets it wrong

- Word overlap misses phrases such as “money back” for “refund.” [Expected-failure test](test_checker.py#L102)
- One evidence sentence can miss a compound claim that the policy supports across two sentences. [Expected-failure test](test_checker.py#L107)
- Word overlap ignores word order, and the negation check tracks presence across the whole sentence. Both can miss differences in who does something or which clause a restriction applies to.

I ran six new answers against the example policy during self-review. Only the two rows with test links below were added as expected failures.

| Probe | Score | Verdict | Review |
| --- | ---: | --- | --- |
| Returns are accepted after 30 days of delivery. | 1.000 | supported | Wrong. The policy says within 30 days, and the checker drops both direction words. [Expected-failure test](test_checker.py#L116) |
| We accept returns within 30 business days. | 0.750 | partial | Right. The policy says 30 days and leaves the business-day qualification unstated. |
| Gift cards are refundable unless used. | 0.600 | contradicted | Right. The policy rules out gift-card refunds. The checker spots negation in the policy through “non-refundable” and gives “unless” no special treatment. |
| Refunds usually go to the original payment method. | 0.833 | supported | Right as a weaker version of the policy. Any implied exceptions are unspecified. |
| Damaged items are not covered. | 1.000 | contradicted | Too broad. The evidence covers return shipping for damaged items. The claim could also be about warranty or replacement coverage. |
| Orders of $50 qualify for standard delivery with no packaging. | 0.833 | supported | Wrong. “No charge” is about delivery cost. The policy leaves the packaging claim unsupported, so the combined claim should be partial. [Expected-failure test](test_checker.py#L123) |

## One thing I'd change

I'd stop treating the claim as a bag of words. Right now "Returns are accepted after 30 days" scores 1.0 against "within 30 days", because direction words like "after" and "within" are dropped as stopwords. Negation has the same problem: it's checked across the whole sentence, so "no packaging" can match "no charge". Both are cases where the checker agrees with a confident wrong answer, which is the thing it exists to catch.

The fix I'd make first is splitting claims into clauses and keeping direction and scope words (within, after, before, unless, only) as tokens that must match, with negation checked against the words it actually modifies. I'd keep it deterministic so every verdict still comes with a reason. Synonyms like "money back" are the next gap, and I'd handle those with a small reviewed phrase list rather than embeddings.

## Scope and time

About 30 minutes in total. Most of it went into reviewing and pushing back on Codex's plans and probing the finished checker; the build itself took about 10 minutes of commits. I finished the core checker, CLI, examples, and tests, plus the contradiction and off-topic cases and a limitations note backed by expected-failure tests. I skipped the optional required-facts check.

## How I used Codex

- I pushed back on exact matching and binary verdicts. I asked for token overlap, stemming, separate number and negation checks, four verdicts, and scored evidence with reasons. I also asked for a realistic policy, more fixtures, and tests that demonstrate two known misses.
- I then distinguished policy silence from contradiction and made off-topic detection depend on overlap. I expanded the stopwords, specified how to stem doubled consonants, and required fixture scores to stay clear of thresholds so the tests could catch brittle examples.
- After the build, I had it probe the checker with six answers it hadn't seen. Two exposed real bugs: "after 30 days" passing as "within 30 days" because direction words are stopwords, and sentence-wide negation matching "no packaging" to "no charge". Both are now expected-failure tests, and they shaped what I'd change first.
