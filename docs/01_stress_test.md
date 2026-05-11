# OSCAR — Thesis Stress Test (v1)

Goal: steelman the seven objections most likely to come from a hostile but
fair reviewer. For each: state the objection at its strongest, give OSCAR's
answer, note the *design decision* the objection forces.

---

## 1. "This is just IRL with extra philosophy."

**Steelman.** Pedagogical IRL (Ho et al., *Showing versus Doing*, NeurIPS
2016; Sigaud et al., 2022) already treats demonstrations as communicative
acts. Cooperative IRL (Hadfield-Menell et al.) already handles human-robot
collaboration. There is no novel inferential problem here, only a rebrand.

**Answer.** Pedagogical IRL recovers a *reward function* from
demonstrations that are assumed to be (near-)optimal trajectories. OSCAR
infers *communicative intent* from cues whose primary content is not the
trajectory at all — gaze direction, marked timing, hesitation, mid-action
intervention, deictic language with gaps. Standard IRL has no
representational machinery for "the human paused for emphasis" or "the
human pulled the object away mid-reach"; these are not trajectory
deviations to be modeled but signals whose function is communicative.

**Design consequence.** Benchmark scenarios must include cases where IRL
would systematically *misfit* — e.g., a slow, exaggerated demo whose
trajectory content is identical to a "doing" demo but whose ostensive
marking implies a generalizable rule. The discriminating power of the
benchmark depends on this.

## 2. "Csibra/Gergely is about infants. Adults don't use natural pedagogy with robots."

**Steelman.** Natural pedagogy is a developmental theory. Transferring it
to adult-robot interaction is unmotivated; adults treat robots as tools,
not pupils.

**Answer.** Empirically false. Vollmer et al. (*People Modify Their
Tutoring Behavior in Robot-Directed Interaction for Action Learning*) and
the broader motionese-for-robots literature show adults *exaggerate*
ostensive cues with robots — sometimes more than with infants. Contingent
responsivity differs, but the production of ostensive signals is robust.

**Design consequence.** The paper must include an HRI-style citation
block establishing this empirical baseline. If a reviewer doesn't know
this literature, the citations do the work.

## 3. "Implicit safety is unauditable. ASIMOV's whole point is inspectable rules."

**Steelman.** Safety-critical robotics requires constitutions a human
can read, edit, and verify. An implicit, learned inference is by
definition not inspectable. OSCAR is *less safe*, not more.

**Answer.** OSCAR is positioned as *complementary* to constitutional
methods, not a replacement. A constitution specifies the law in the
abstract ("do not endanger fragile objects"); ostensive inference is what
recognizes that *this* object, in *this* context, with *this* human, is
the one the constitution refers to. The constitution is unenforceable
without the inference layer.

**Design consequence.** Position OSCAR explicitly as a perception/
inference module that sits between human input and a constitutional
safety layer. The headline experiment compares (constitution alone) vs.
(constitution + OSCAR) vs. (OSCAR alone), not (OSCAR replaces
constitution). This framing is non-negotiable for review.

## 4. "Five families is arbitrary."

**Steelman.** Why not three? Why not nine? The taxonomy is post-hoc.

**Answer.** The five families partition by *channel*, not by intuition:
temporal marking, spatial deixis, trajectory intervention, affective/
prosodic ostension, linguistic underspecification. These exhaust the
modalities through which humans manifest communicative intent without
naming the underlying intent itself. The taxonomy is empirically grounded
(each family appears in independent prior literatures) and explicitly
extensible.

**Design consequence.** The taxonomy document (02_taxonomy.md) must
justify each family by (a) its channel, (b) prior literature, (c) why
it cannot be reduced to another family. Reviewers will probe this.

## 5. "SIFToM already does pragmatic instruction following with ToM."

**Steelman.** Wang et al.'s SIFToM (2024) handles noisy spoken instruction
via theory-of-mind inference. The problem is solved.

**Answer.** SIFToM is a special case of OSCAR: spoken-language-only,
single-cue, no safety axis, no VLA backbone. OSCAR generalizes to
multi-channel ostensive cues, includes corrective and negative ostension
(which SIFToM does not address), connects to safety, and targets full
VLAs (not VLMs+plans). The right framing in related work is "SIFToM is
a special case along the linguistic-underspecification axis."

**Design consequence.** SIFToM must appear as a baseline (or a method
ablation: OSCAR with only family 5 enabled = SIFToM-equivalent). The
ablation tells the story that OSCAR is the multi-channel generalization.

## 6. "How is this not just multi-modal goal-conditioned policy?"

**Steelman.** Modern VLAs already take video + language. If you feed them
ostensive video, they will condition on it. There is no architectural
novelty.

**Answer.** Two distinguishing commitments:
(a) **Joint output.** OSCAR claims the *same* inference produces both
task intent and safety constraint. A goal-conditioned policy treats safety
as a separate module.
(b) **Inferred-intent intermediate.** OSCAR's two-stage architecture
forces an explicit intent representation between observation and action.
This is testable: ablating the intermediate should collapse safety
performance while preserving task performance. A plain goal-conditioned
policy has no such failure mode because there is no such intermediate.

**Design consequence.** The method paper's central ablation is the
intent-intermediate ablation. If removing it doesn't hurt safety, OSCAR
is wrong.

## 7. "Why VLAs specifically? Why not LLM agents or chatbots?"

**Steelman.** The ostensive frame is general. Why pick the most expensive
substrate?

**Answer.** Ostensive cues are dominantly *non-linguistic* (gaze,
motionese, intervention). A text-only LLM agent has no channel for the
majority of the taxonomy. VLAs are the minimal substrate that can perceive
the full range of ostensive cues and act on them in the same loop. The
embodied setting is also where safety stakes bite — the gap between
explicit rules and grounded situations is largest there.

**Design consequence.** Paper framing must lead with the embodied/
multimodal argument, not just "we wanted to study VLAs." The taxonomy
itself is the proof — four of five families are non-linguistic.

---

## Net assessment

The thesis survives all seven objections, but the survival is *conditional*
on six design decisions:

1. Benchmark scenarios must discriminate between trajectory-content and
   ostensive-marking signals (objection 1).
2. Paper must cite the motionese-for-robots literature (objection 2).
3. Framing must position OSCAR as complementary to, not replacing,
   constitutional methods (objection 3).
4. Taxonomy must be defended by channel, not intuition (objection 4).
5. SIFToM-equivalent must appear as a method ablation (objection 5).
6. Intent-intermediate must be the central method ablation (objection 6).

If any of these six decisions cannot be implemented, the corresponding
objection becomes a real hole. Track them.
