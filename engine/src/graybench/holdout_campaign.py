"""Bind a prospective campaign to the private admission evidence before dispatch."""

from dataclasses import dataclass
from typing import Literal

from pydantic import Field, model_validator

from graybench.campaign_setup import freeze_campaign_protocol
from graybench.capability_probe import CapabilityProbe, verify_probe_bundle
from graybench.contracts import (
    PRIVATE_HOLDOUT_TRACK,
    Contract,
    HoldoutAdmissionBinding,
    Protocol,
    reject_model_credential,
)
from graybench.evaluation_campaign import validate_cohort
from graybench.holdout_admission import (
    load_holdout_admission_target,
    verify_holdout_admission,
)
from graybench.holdout_preflight import PreparedHoldoutPreflight, replay_holdout_preflight
from graybench.holdout_review import load_holdout_review_target
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.native_cohort import task_key
from graybench.providers import adapter


@dataclass(frozen=True)
class VerifiedHoldout:
    binding: HoldoutAdmissionBinding
    preflight: PreparedHoldoutPreflight

    @property
    def tasks(self):
        return tuple(
            sorted(
                (task for family in self.preflight.split.families for task in family.tasks),
                key=task_key,
            )
        )


def replay_campaign_admission(
    split,
    cache,
    report,
    target,
    controls,
    plan,
    evidence,
    admission,
    policy,
    reviews,
    *,
    development=(),
):
    screen = load_holdout_review_target(target)
    admitted = load_holdout_admission_target(admission)
    prepared = replay_holdout_preflight(
        screen, split, cache, report, controls, plan, development=development
    )
    proof = verify_holdout_admission(admitted, screen, prepared, evidence, policy, reviews)
    if proof["status"] != "admitted":
        raise ValueError("Holdout campaign needs two approved independent reviews and no rejection")
    binding = HoldoutAdmissionBinding(
        target_digest=admitted.digest,
        preflight_plan_digest=admitted.preflight_plan_digest,
        qualification_evidence_sha256=admitted.qualification_evidence_sha256,
        allowed_signers_sha256=proof["allowed_signers_sha256"],
        signed_reviews_digest=identity(proof["reviews"]),
    )
    return VerifiedHoldout(binding, prepared)


class HoldoutCampaignSetup(Contract):
    protocol: Protocol
    holdout_admission: HoldoutAdmissionBinding
    image: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    capability_probes: tuple[CapabilityProbe, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    evaluation_recipe: Literal["private-holdout-protected-graph-v1"] = (
        "private-holdout-protected-graph-v1"
    )
    http_timeout: float = Field(default=600.0, gt=0, le=3600, allow_inf_nan=False)
    response_limit: int = Field(default=16777216, ge=1024, le=67108864)

    @model_validator(mode="after")
    def bind_admission(self):
        if (
            self.protocol.track != PRIVATE_HOLDOUT_TRACK
            or self.protocol.holdout_admission_digest != self.holdout_admission.digest
            or self.protocol.runtime_digest != self.image.removeprefix("sha256:")
        ):
            raise ValueError("Holdout setup differs from its frozen admission, track, or runtime")
        return self

    def validate_for_run(self, verified: VerifiedHoldout):
        if (
            verified.binding != self.holdout_admission
            or verified.preflight.plan.image != self.image
        ):
            raise ValueError("Holdout admission differs from the frozen campaign")
        verify_probe_bundle(
            self.protocol.model,
            self.capability_probes,
            adapter(self.protocol.model.adapter),
        )
        validate_cohort(self.protocol, verified.tasks, verified.preflight.judge)


def build_holdout_setup(name, model, verified: VerifiedHoldout, *, repeats=1, capability_probes=()):
    protocol = freeze_campaign_protocol(
        name,
        model,
        verified.tasks,
        verified.preflight.judge,
        repeats=repeats,
        system_prompt=None,
        extraction=verified.preflight.plan.extraction,
        protocol_version="3.3",
        capability_probes=capability_probes,
        holdout_admission_digest=verified.binding.digest,
    )
    setup = HoldoutCampaignSetup(
        protocol=protocol,
        holdout_admission=verified.binding,
        image=verified.preflight.plan.image,
        capability_probes=capability_probes,
    )
    reject_model_credential(model, setup.model_dump(mode="json"), "holdout campaign setup")
    setup.validate_for_run(verified)
    return setup


def replay_holdout_setup(ledger, run, verified: VerifiedHoldout):
    setup = HoldoutCampaignSetup.model_validate_json(canonical(ledger.context(run)["setup"]))
    if setup.protocol != ledger.protocol(run):
        raise StateError("Stored holdout setup differs from the ledger protocol")
    setup.validate_for_run(verified)
    return setup
