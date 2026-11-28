"""Drive the frozen campaign's existing single-step engine from its ledger."""

import json
import os
import subprocess
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from graybench.campaign_setup import CampaignSetup, validate_host
from graybench.evaluation_campaign import UpstreamCampaign
from graybench.identity import canonical
from graybench.ledger import Ledger, StateError
from graybench.native_campaign import NativeCampaign, NativeCampaignSetup
from graybench.protected_campaign import ProtectedCampaign, ProtectedCampaignSetup
from graybench.protected_value_runner import ValueRunner
from graybench.transport import Transport


def local_docker_context(docker: str) -> bool:
    command = [docker, "context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"]
    if context := os.environ.get("DOCKER_CONTEXT"):
        command.extend(("--", context))
    try:
        lookup = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True
        )
        endpoint = json.loads(lookup.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False

    # Existing candidate control honors DOCKER_HOST directly. Both clients need the same daemon.
    host = os.environ.get("DOCKER_HOST")
    return (
        isinstance(endpoint, str)
        and endpoint.startswith(("unix:///", "npipe:////./pipe/"))
        and (not host or host == endpoint)
    )


def local_image_ready(docker: str, image: str) -> bool:
    # Reuse the exact-ID check without changing files bound into the judge identities.
    return ValueRunner(docker=docker, image=image).local_image_ready()


def unavailable_runtime(setup, docker):
    if not local_docker_context(docker):
        return {"state": "stopped", "reason": "local_docker_context_required"}
    if isinstance(setup, CampaignSetup):
        images = [setup.image]
        if setup.parser_image is not None and setup.parser_image != setup.image:
            images.append(setup.parser_image)
    else:
        images = [setup.cohort.image]
    missing = [image for image in images if not local_image_ready(docker, image)]
    if missing:
        return {
            "state": "stopped",
            "reason": "frozen_judge_image_unavailable",
            "missing_images": missing,
        }
    return None


def drive_steps(
    step: Callable[[], dict],
    max_steps: int,
    *,
    before_next: Callable[[], dict | None] | None = None,
) -> dict:
    result = {"steps_called": 0}
    for number in range(1, max_steps + 1):
        if number > 1 and before_next is not None:
            stop = before_next()
            if stop is not None:
                return {**result, **stop}
        last = step()
        state = last["state"]
        result = {"steps_called": number, "last_step": last}
        if state == "dispatched":
            if last["delivery"] == "returned":
                continue
            return {**result, "state": "stopped", "reason": last["delivery"]}
        if state == "judged":
            if last["outcome"] in {"pass", "fail", "candidate_error", "timeout"}:
                continue
            return {**result, "state": "stopped", "reason": last["outcome"]}
        if state == "stopped":
            return {**result, "state": "stopped", "reason": last["reason"]}
        if state == "deferred":
            return {**result, **last}
        if state == "judgments_complete":
            return {**result, "state": "finished"}
        return {**result, "state": "stopped", "reason": "unexpected_step_state"}
    return {**result, "state": "stopped", "reason": "step_limit"}


def run_campaign(
    ledger: Ledger,
    run_id: str,
    cache: Path,
    *,
    docker: str = "docker",
    max_steps: int | None = None,
) -> dict:
    if max_steps is not None and max_steps < 1:
        raise ValueError("--max-steps must be positive")
    summary = ledger.summary(run_id)
    protocol = ledger.protocol(run_id)
    context = ledger.context(run_id)
    setup_type = {
        "qhe-pinned-native-v1": NativeCampaignSetup,
        "graybench-protected-semantic-v1": ProtectedCampaignSetup,
    }.get(protocol.track, CampaignSetup)
    setup = setup_type.model_validate_json(canonical(context["setup"]))
    if setup.protocol != protocol:
        raise StateError("Stored setup does not match the run protocol")

    initial = {
        "run_id": run_id,
        "track": protocol.track,
        "steps_called": 0,
        "summary": summary,
    }
    if summary["complete"]:
        return {**initial, "state": "complete"}
    for reason in (
        "run_abandoned",
        "frozen_cohort_mismatch",
        "protocol_serialization_drift",
        "infrastructure_error",
        "unsupported",
    ):
        if reason in summary["score_blockers"]:
            return {**initial, "state": "stopped", "reason": reason}
    if (blocker := ledger.sentinel_work_blocker(run_id)) is not None:
        return {**initial, "state": "stopped", "reason": blocker}
    if _needs_final_sentinel(summary):
        return {**initial, "state": "stopped", "reason": "sentinel_after_pending"}
    validate_host(context)
    dispatch = [ledger.dispatch_state(sample["id"]) for sample in ledger.samples(run_id)]
    states = {state["state"] for state in dispatch}
    if "unresolved_delivery" in states:
        return {**initial, "state": "stopped", "reason": "unresolved_delivery"}
    if "exhausted" in states:
        return {**initial, "state": "stopped", "reason": "retry_exhausted"}
    if "deferred" in states:
        not_before = max(state["not_before"] for state in dispatch if state["state"] == "deferred")
        return {**initial, "state": "deferred", "not_before": not_before}

    def check_images():
        return unavailable_runtime(setup, docker)

    if (stop := check_images()) is not None:
        return {**initial, **stop}

    if max_steps is None:
        max_steps = summary["planned_samples"] * (protocol.retry.max_attempts + 1) + 1
    with closing(
        Transport(
            protocol.model,
            timeout_seconds=setup.http_timeout,
            max_response_bytes=setup.response_limit,
        )
    ) as transport:
        if isinstance(setup, NativeCampaignSetup):
            campaign = NativeCampaign(ledger, run_id, setup, cache, transport, docker=docker)
        elif isinstance(setup, ProtectedCampaignSetup):
            campaign = ProtectedCampaign(ledger, run_id, setup, cache, transport, docker=docker)
        else:
            campaign = UpstreamCampaign(
                ledger, run_id, setup.tasks(cache), setup.judge(docker), transport
            )
        result = drive_steps(campaign.step, max_steps, before_next=check_images)

    summary = ledger.summary(run_id)
    if summary["complete"]:
        result["state"] = "complete"
        result.pop("reason", None)
        result.pop("missing_images", None)
        result.pop("not_before", None)
    elif _needs_final_sentinel(summary) and (
        result["state"] == "finished" or result.get("reason") == "step_limit"
    ):
        result.update(state="stopped", reason="sentinel_after_pending")
    elif result["state"] == "finished":
        result.update(state="stopped", reason="summary_incomplete")
    return {**initial, **result, "summary": summary}


def _needs_final_sentinel(summary):
    return (
        "sentinel_after_pending" in summary["score_blockers"]
        and summary["judged_samples"] == summary["planned_samples"]
    )
