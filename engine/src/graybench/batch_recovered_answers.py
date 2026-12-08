"""Bind retained Gemini inline bodies to an accepted batch for diagnostic replay."""

from contextlib import closing
from hashlib import sha256

from graybench.batch_evidence import (
    gemini_counts_disagree,
    gemini_inline_rows,
    inspect_retained_gemini_document,
)
from graybench.batch_journal import BatchJournal
from graybench.batch_results import reconcile_batch_document
from graybench.bundle_signature import read_regular_file
from graybench.contracts import MAX_BATCH_RECEIPT_BYTES, reject_model_credential
from graybench.identity import canonical, identity
from graybench.ledger import Ledger, StateError
from graybench.provenance import source_manifest
from graybench.saved_answer_judging import (
    MAX_EXPORT_BYTES,
    ExternalAnswerExport,
    ExternalTaskAnswers,
)
from graybench.transport import parse_provider_json


def _recover_shard(journal, registration, shard, response_path):
    run_id, index = registration.roster.run_id, shard.index
    status = journal.status(run_id, index)
    if status["state"] != "accepted" or status.get("terminal_conflict"):
        raise StateError(
            f"Shard {index} requires an accepted job without conflicting terminal reads"
        )
    if status.get("terminal_receipt"):
        terminal, recorded = journal._terminal_context(run_id, index, registration)
    else:
        terminal = recorded = None
    if response_path is not None:
        body = read_regular_file(
            response_path, limit=MAX_BATCH_RECEIPT_BYTES, label=f"Retained Gemini shard {index}"
        )
        provenance = "operator_supplied_body"
    elif terminal is not None:
        body = terminal.evidence["response_body"].encode()
        provenance = "recorded_terminal_capture"
    else:
        raise StateError(f"Shard {index} requires a retained inline response body")

    model = registration.protocol.evaluation.model
    raw = body.decode()
    reject_model_credential(model, raw, "retained Gemini response")
    document = parse_provider_json(raw)
    reject_model_credential(model, document, "retained Gemini response")
    observation = inspect_retained_gemini_document(registration, index, status["job_id"], document)
    if observation.provider_state != "BATCH_STATE_SUCCEEDED":
        raise StateError(f"Shard {index} has no successful terminal inline result")
    if recorded is not None and observation != recorded:
        raise StateError(f"Shard {index} differs from the recorded terminal result")
    if gemini_counts_disagree(document, gemini_inline_rows(document), len(shard.items)):
        raise StateError(f"Shard {index} has contradictory Gemini batch counts")

    digest = sha256(body).hexdigest()
    results = reconcile_batch_document(registration, index, digest, document, observation, {}, ())
    if not results.complete:
        raise StateError(f"Shard {index} does not contain the complete frozen result roster")
    return results, {
        "shard": index,
        "accepted_job_id": status["job_id"],
        "provenance": provenance,
        "recorded_terminal_receipt": status.get("terminal_receipt"),
        "body_sha256": digest,
        "body_bytes": len(body),
        "reconciled_results_digest": results.digest,
        "answers": len(results.items),
    }


def _task_prompt(request):
    contents = request.body.get("contents")
    try:
        prompt = contents[0]["parts"][0]["text"]
    except (AttributeError, IndexError, KeyError, TypeError):
        raise StateError("Frozen Gemini request lacks a single public task prompt") from None
    if type(prompt) is not str or contents != [{"role": "user", "parts": [{"text": prompt}]}]:
        raise StateError("Frozen Gemini request lacks a single public task prompt")
    return prompt


def recovered_inline_export(ledger_path, run_id, response_paths):
    """Return export bytes and provenance under one read-only ledger snapshot."""
    with closing(Ledger(ledger_path, readonly=True)) as ledger:
        ledger.db.execute("BEGIN")
        try:
            chain = ledger.verify()["chain_head"]
            journal = BatchJournal(ledger)
            registration = journal._registration(run_id)
            return _build_export(journal, registration, chain, response_paths)
        finally:
            ledger.db.execute("ROLLBACK")


def _build_export(journal, registration, chain, response_paths):
    if registration.protocol.generation.route != "gemini-inline-v1":
        raise StateError("Recovering retained inline bodies requires a Gemini batch")
    shards = registration.roster.shards
    if not response_paths or not response_paths.keys() <= {shard.index for shard in shards}:
        raise StateError("Supply retained bodies for known Gemini shard indices")
    protocol = registration.protocol.evaluation
    completions = {key: [None] * protocol.repeats for key in protocol.task_keys}
    summary, retained_bytes = [], 0
    for shard in shards:
        results, proof = _recover_shard(
            journal, registration, shard, response_paths.get(shard.index)
        )
        summary.append(proof)
        for slot in results.items:
            text = slot.generation.text
            retained_bytes += len(text.encode())
            if retained_bytes > MAX_EXPORT_BYTES:
                raise StateError("Recovered answers exceed the external export size limit")
            completions[slot.item.task_key][slot.item.replicate] = text
    provenance = {
        "source_run_id": registration.roster.run_id,
        "source_chain_head": chain,
        "registration_digest": registration.digest,
        "roster_digest": registration.roster.digest,
        "shards": summary,
    }
    export = ExternalAnswerExport(
        format="graybench-external-answer-export-v1",
        source="Gemini inline result recovery for diagnostic replay, binding "
        + identity(provenance),
        model_label=protocol.model.model,
        tasks=tuple(
            ExternalTaskAnswers(
                task_key=key,
                task_prompt=_task_prompt(registration.requests[key]),
                completions=tuple(completions[key]),
            )
            for key in protocol.task_keys
        ),
    )
    reject_model_credential(
        protocol.model, export.model_dump(mode="json"), "recovered answer export"
    )
    encoded = canonical(export.model_dump(mode="json"))
    if len(encoded) > MAX_EXPORT_BYTES:
        raise StateError("Recovered answers exceed the external export size limit")
    return encoded, {
        **provenance,
        "schema": "graybench-retained-gemini-inline-result-v1",
        "engine_source_digest": source_manifest()["digest"],
        "export_sha256": sha256(encoded).hexdigest(),
        "task_count": len(protocol.task_keys),
        "answers": sum(row["answers"] for row in summary),
        "provider_requests": 0,
        "publication_eligible": False,
    }
