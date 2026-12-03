# Recover a transient post-generation metadata error

A Gemini Native run saved 135 answers before a post-generation model metadata GET returned HTTP 503. GrayBench correctly stopped with unresolved identity. The affected ledger and its comparison remain unscored.

Future protocol 3.3 plans can freeze one immediate recheck of a captured HTTP 502, 503, or 504 from the exact built-in read-only metadata endpoint. The original failure must be durably linked to the returned attempt before the recheck. The normal post-observation record binds the second response under the original live token and timing limit. A stable observed identity is still required for judging and scoring.

The existing policy treats every failed post-check as terminal. That remains a supported condition for existing experiments. Another approach is allowing an operator to repair a failed post-check later. That would lose the time bound and allow review after seeing results. A single live recheck covers the observed failure without reissuing any generation or accepting a missing, changed, or late identity.

The rule is symmetric across the OpenAI and Gemini metadata endpoints. It leaves prompt text, generation parameters, extraction, candidate judging, and uncertainty calculations unchanged. A crash or a second failed check leaves the delivery and receipts intact and the cohort unscored. Protected worker startup recovery is separate work with different evidence requirements.