# Chat extraction for normal-suite body completions

The pinned normal prompts end at the function docstring without a final line
break. If a chat response starts directly with an indented body, literal
concatenation places the first Python statement after the closing quotes on
the same line. The first-newline-removed canonical controls reproduced
compilation failure on 150 of 151 tasks.

`unique_entrypoint_fence_v4` uses the [v3 fence selection rules](extraction-protocol-v3-development.md).
It applies one additional rule to a normal-suite body completion that begins
with authored spaces or tabs and whose public prompt has no terminal newline.

1. If the prompt and extracted body compile together, keep that join.
2. If one LF at the boundary makes them compile, use that single separator and
   record `raw+prompt+newline` or `single_fence+prompt+newline`.
3. If the separated source also fails compilation, keep the existing
   extraction result.

The probes compile source without running code. They ignore `SyntaxWarning`
during the boundary decision, so an ambient warnings-as-errors setting cannot
change which join is selected. The public task bytes, attached imports,
response body indentation and original saved response retain their existing
formats. Hard-suite answers and full-function fence selection follow v3.
The exact prompt-suffix condition preserves literal concatenation for native
reproduction.

## Campaign selection

Pass `--extraction unique_entrypoint_fence_v4` to `native-plan` or
`campaign-plan` to freeze the condition. The policy enters the protocol and judge
identity before generation. The default and previously recorded policies
retain their existing behavior.

## Offline evidence

The pinned normal control set removed the first newline from each canonical
suffix. Both raw and single-fenced forms produced the same Python AST as the
original reference on all 151 tasks. The extractor inserted one boundary LF
for each of the 150 previously unparsable forms. The remaining case had a
valid literal join.

This evidence covers authored answer formatting on the pinned Python 3.12
runtime. It used zero model API requests.

Twenty correct normal and hard controls passed through separate local
production graph workers. A wrong normal answer compiled after boundary
insertion and still failed the pinned correctness check. These were host
worker checks. Container verification remains open.

The existing policies returned identical extracted code, prefix, method
and error across 6,040 replay cases against commit `04565e9`. An offline
CLI check created and verified a sealed v4 campaign. The v3 and v4 plans
used the same provider-request digests and different judge digests.

- Worker plan SHA-256 `e661aa7a447541b66f92ac69d6546bb815eeff2543df6fa683d3acf6316f945f`
- Worker report SHA-256 `967acb230d6ebf0cf5d801146bc93970706922e4f1235e67dedd0f1aaa0b7170`
- Engine source `fc6dbbfd20a3cd26eb58cdb19ac5f0115ff1ab8b0ffc471094a872bdc2b2719f`

## Hosted Hard pilot replay

GPT-4o mini and Gemini 3.8 Flash each returned one answer in the Native Hard
pilot. The single-fence policy recorded a candidate error for each response.
The v4 policy found one block defining the requested function in each saved
answer, and both passed the pinned tests in the same evaluator image. The
replay verifier accepted both verdict logs offline. These two answers
measure the extraction difference on one task.

| Replay | Verdict log SHA-256 |
| --- | --- |
| GPT-4o mini | `685d77b849e151f588677e7e28217d24f78155d1def492b27320d9213bbc4138` |
| Gemini 3.8 Flash | `cb50114683a2c91b88bf3eb83fe1f25d933aa8590e69ee8fb429daeab8cdf897` |

## Native Normal parser sensitivity

A development snapshot held the exact text of 26 OpenAI and 12 Gemini
Native Normal answers from the current paired plan. An offline replay kept
the received answers, task text, and pinned evaluator image fixed while
changing the extraction policy. The results describe that snapshot.

| Extraction policy | Extracted Python | Answers that passed the pinned tests |
| --- | ---: | ---: |
| Unique entry-point fence v4 | 37 | 17 |
| Raw or a single Python fence | 29 | 14 |
| Literal prompt suffix | 0 | 0 |

Windows reproduced every assembled source digest and verified the saved
verdict logs. The literal-suffix condition rejected all 38 responses during
assembly. Among the eight additional responses extracted by v4, three
passed the pinned tests. These observations show why an external score
comparison must account for the extraction policy used with chat responses.

Windows replay verification SHA-256 `c70dc4328a0b8acb0fefd31ebc49ef1bfa8e14c3882c6fe53ef67d65f8d66bbe`.

## Formatting effects in a larger Native checkpoint

An append-only checkpoint of the current Native runs held 459 returned
answers across both suites, with 458 saved judgments. The audit verified
the request binding and reproduced the recorded extraction for every saved
judgment. It applied the other extraction policies to the same answer text
and compiled the resulting source without executing it.

| Suite and model | Returned | Compiled with single fence | Compiled with v4 | Additional compilable answers on paired task-repeats |
| --- | ---: | ---: | ---: | ---: |
| Normal, GPT-4o mini | 164 | 140 | 163 | 19 of 107 |
| Normal, Gemini 3.8 Flash | 107 | 98 | 105 | 7 of 107 |
| Hard, GPT-4o mini | 127 | 91 | 125 | 15 of 61 |
| Hard, Gemini 3.8 Flash | 61 | 57 | 59 | 2 of 61 |

The paired column uses only task and repeat combinations with a response from
both models in the checkpoint. All 66 additional compilable answers across
the full checkpoint used the unique entry-point block selection. V3 and v4
selected identical code on all 459 responses. The literal prompt-suffix policy
produced zero compilable programs from the 271 Normal chat responses.

These counts describe answer formatting and compilation before the correctness
test. The audit executed zero candidate programs and made zero model requests.
Linux and Windows produced identical audit bytes with SHA-256
`27323d76fc9511456d607cdc7f0a873fdf69d616542c365bb2fff1088cbc0a74`.
