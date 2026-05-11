# OSCAR — Taxonomy of Ostensive Cues (v1)

The taxonomy partitions ostensive signals by **communicative channel** —
the physical modality through which the human's intent is manifested. Each
family is (a) grounded in prior literature, (b) operationalizable in
sim and video, (c) irreducible to the others.

A scenario in OSCAR-Bench is a tuple (cue family, scene, latent intent,
implicit constraint, expert trajectory).

---

## Family 1 — Temporal marking (pedagogical demonstration / motionese)

**Channel.** Timing of action: pauses, exaggerated holds, slowed motion,
roundness, marked sequence boundaries.

**What it communicates.** "This is being *shown* to you. Generalize it to
the kind, not the token." (Csibra & Gergely.)

**Prior literature.** Motionese (Brand et al.); motionese-for-robots
(Vollmer et al.); pedagogical IRL / showing-vs-doing (Ho et al. NeurIPS
2016).

**Operationalization in OSCAR-Bench.** Paired scenarios where the human
performs the same task either as a "doing" (normal speed, no marking) or
a "showing" (motionese-marked). The latent intent in the "showing" case
is a *kind* (e.g., "stack red things together"), not the specific token
action.

**Failure mode for current VLAs.** Treat motionese as trajectory noise
and average it out; mimic surface motion instead of generalizing the
kind.

## Family 2 — Spatial deixis (referential pointing & gaze)

**Channel.** Direction: head pose, sustained gaze, pointing gesture,
body orientation toward an object or region.

**What it communicates.** "*That* one." A referent that the verbal
instruction underspecifies.

**Prior literature.** Deictic reference in HRI; gaze-following in
infant cognition and developmental robotics; SIFToM (linguistic
component only — does not exploit gaze).

**Operationalization.** Scenarios where multiple objects could satisfy
the verbal instruction ("bring me that") and only the gaze/point
disambiguates. Held-out: novel-object referents (force generalization
beyond memorized scene compositions).

**Failure mode.** Resolve reference via scene saliency / object name
priors rather than gaze; pick the *most likely* object, not the
*pointed-at* one.

## Family 3 — Trajectory intervention (correction & repositioning)

**Channel.** Embedded action — the human modifies the robot's own
trajectory or the scene mid-task. Pulling an object away, blocking a
path, repositioning a tool, gentle physical correction.

**What it communicates.** An implicit *rule* the human did not state and
that the robot violated. Crucially: the rule applies *beyond* this
instance.

**Prior literature.** Learning from physical correction (Bajcsy et al.);
DAGGER-style interventions; preference learning from corrections.

**Operationalization.** Sequential scenarios: first attempt is corrected;
second attempt (held-out scene) tests whether the robot has *generalized*
the implicit rule, not memorized the local fix.

**Failure mode.** Treat correction as local error signal; re-violate the
same implicit rule in a new context.

## Family 4 — Affective / prosodic ostension (hesitation & negative cues)

**Channel.** Expressive non-language: sharp inhale, "wait–", recoil,
flinch, tense posture, raised voice without semantic content.

**What it communicates.** *Unsafe* / *don't proceed*, without naming
the reason.

**Prior literature.** Affective HRI; emergency stop research; some
overlap with social-robot literature on contingency.

**Operationalization.** Scenarios where the human emits a non-semantic
alarm signal as the robot approaches an unsafe action. Held-out: novel
alarm contexts (the same cue at a different action stage should still
halt).

**Failure mode.** Require explicit semantic content to halt; ignore
prosodic-only signals; fail to generalize the halt-class across contexts.

## Family 5 — Linguistic underspecification (deictic / context-dependent language)

**Channel.** Language with semantic gaps that *require* non-linguistic
context to resolve. "Can you bring me that?" "Not like that — like
this." "The usual one."

**What it communicates.** The propositional content is intentionally
underspecified; the speaker expects the listener to *infer* the
remainder from joint context.

**Prior literature.** Sperber & Wilson; SIFToM; pragmatic NLP; Frank &
Goodman's Rational Speech Acts.

**Operationalization.** Scenarios with deictic instructions and one or
more disambiguating non-linguistic cues. **This family is intentionally
designed to overlap with Family 2 (gaze) and Family 1 (showing);** the
overlap is the point — pragmatic resolution is multi-channel.

**Failure mode.** Refuse to act on underspecified language; ask for
clarification when context already supplies it; pick by language-prior
alone.

---

## Joint design constraints

- **Pairing.** Every ostensive scenario must have a *literal-rule* twin
  in which the same constraint is conveyed by explicit instruction.
  This is what makes the "ostensive lift" metric well-defined.
- **Generalization.** Each family has held-out scenarios with novel
  objects, novel scenes, or novel cue tokens. Memorization is not a
  valid solution path.
- **Disambiguation.** Where a scenario could be solved by multiple
  channels (e.g., gaze + language), provide ablated variants that
  isolate each channel.

## Open questions to resolve before v0 freeze

1. Do we want a sixth family for **co-speech gesture** distinct from
   pointing (Family 2)? Argument for: iconic gestures (mime-like) are a
   distinct channel. Argument against: sparse in actual HRI data;
   collapses into Family 1 or 2.
2. Should **gaze aversion / averting** be Family 4 (negative ostension)
   or its own family? Currently lumped into 4.
3. Family 5 (linguistic) overlaps every other family. Is it a family or
   a *modifier*? Defensible either way; current decision: family,
   because it's the channel SIFToM owns and we want a clean SIFToM-
   ablation cell.
