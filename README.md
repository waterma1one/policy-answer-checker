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
| `supported` | After delivery, you can return items within thirty days. | 1.000 | supported |
| `unsupported` | Return pickup is free. | 0.333 | unsupported |
| `unsupported` | We offer a loyalty discount. | 0.000 | unsupported |

Only the astronomy case is off topic. The test suite checks that every fixture score is more than 0.05 from each threshold.

## Where it gets it wrong

- Word overlap misses phrases such as “money back” for “refund.” [Expected-failure test](test_checker.py#L102)
- One evidence sentence can miss a compound claim that the policy supports across two sentences. [Expected-failure test](test_checker.py#L107)
- Word overlap ignores word order, and the negation check tracks presence across the whole sentence. Both can miss differences in who does something or which clause a restriction applies to.

I’d add a small, reviewed list of support phrases and normalize “money back” to “refund” first. I’d use the existing expected-failure test to verify that change.

## How I used Codex

- I pushed back on exact matching and binary verdicts. I asked for token overlap, stemming, separate number and negation checks, four verdicts, and scored evidence with reasons. I also asked for a realistic policy, more fixtures, and tests that demonstrate two known misses.
- I then distinguished policy silence from contradiction and made off-topic detection depend on overlap. I expanded the stopwords, specified how to stem doubled consonants, and required fixture scores to stay clear of thresholds so the tests could catch brittle examples.
