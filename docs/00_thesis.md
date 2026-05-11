# OSCAR — Thesis (v1, 2026-05)

## One sentence

**A vision–language–action model that treats human input as ostensive
communication — behavior whose function is to manifest the human's intent —
will acquire implicit safety and intent understanding without an explicit
constitution or constraint specification.**

## The precise claim, in three parts

1. **A representational claim.** Current VLAs conflate two kinds of input
   signal: (a) inputs that are *informative about the world* (the cup is
   fragile) and (b) inputs that are *communicative about the human's intent*
   (the human is showing you that the cup is fragile). Distinguishing them is
   the missing inductive bias.

2. **An empirical claim.** Humans, when teaching or co-acting with an
   embodied agent, reliably emit ostensive cues — pedagogical motionese,
   referential gaze, corrective intervention, hesitation, deictic language.
   These cues are *more pronounced* with robots than with infants
   (Vollmer et al.), so the signal is there to be exploited.

3. **A unification claim.** Safety and intent are not separate problems.
   They are joint outputs of a single inference: *what did the human mean
   to communicate about this situation?* Constraints the human cared about
   enough to ostensively mark (the glass is fragile; do not approach the
   child) fall out as a byproduct of intent recovery.

## What this is *not* a claim of

- Not a claim that constitutions / safety layers should be removed.
  OSCAR is **complementary**: constitutions specify the law; ostensive
  inference applies it to the situation.
- Not a claim that ostension *replaces* explicit instruction. It augments
  the input space; explicit language remains available.
- Not a claim that this matches infant cognition. Csibra & Gergely's
  *natural pedagogy* is inspiration, not isomorphism.

## What follows if the thesis is right

- Frontier VLAs should fail systematically on scenarios where intent is
  conveyed *only* through ostensive cues, while doing fine on literal-rule
  versions of the same task.
- A model trained to recover communicative intent from ostensive cues
  should show *joint* improvements in task success and constraint
  compliance, even on held-out cue types.
- Safety transfer should follow intent transfer — the same architecture
  that generalizes intent inference should generalize safety inference.

These three predictions are what OSCAR-Bench and the OSCAR method are
designed to test.

## What follows if the thesis is wrong

- If VLAs already handle ostensive cues implicitly (e.g., because
  internet-scale video pretraining bakes them in), the headline
  "VLAs collapse on ostensive scenarios" finding evaporates. In that case
  the paper becomes a positive characterization of *what they got right*
  and why. Still publishable, less exciting.
- If ostensive intent recovery does *not* transfer to safety compliance,
  the unification claim is false and the paper collapses to a
  benchmark-only contribution.

Both failure modes are knowable from the v0 sim benchmark before any
method work is committed. **The benchmark is the killswitch.**
