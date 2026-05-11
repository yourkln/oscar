# OSCAR — Simulator Decision (v1, 2026-05)

## Decision

**Primary platform: Habitat 3.0** (Meta AI; facebookresearch/habitat-lab + habitat-sim).

**Optional secondary (deferred):** RoboCasa via Isaac Lab, only if Phase 2
method work requires manipulation fidelity Habitat cannot provide.

## Why Habitat 3.0

The other contenders (RoboCasa, OmniGibson/BEHAVIOR-1K) are mature, but
they treat the humanoid as the *robot agent*. Habitat 3.0 is the only
mature platform that treats the humanoid as a *co-inhabitant teacher*:
articulated SMPL-X skeleton, motion library, programmable behavior
policy, native multi-agent (robot + humanoid).

For OSCAR's purposes the human teacher is the experiment, so this is
the decisive criterion.

Trade-off accepted: Habitat's robot-side manipulation is weaker than
Isaac/RoboCasa. For the v0 benchmark (perception-dominated), this is
fine. We revisit if method work needs more.

## Operational recipe for Habitat 3.0

Six design moves make a sim-based OSCAR benchmark defensible against
"this wouldn't transfer" criticism:

1. **Paired twins.** Every ostensive scenario S has a literal-rule sibling S′.
   The metric is delta, not absolute.

2. **Family → primitive mapping.**
   - F1 Temporal marking → motionese filter over AMASS clips
     (slowdown, pause injection, gaze-to-robot insertions)
   - F2 Spatial deixis → IK targets on head + right hand
   - F3 Trajectory intervention → behavior-policy trigger + pull-away animation
   - F4 Affective ostension → recoil animation + TTS audio overlay
   - F5 Linguistic underspecification → templated deictic language, paired with F1 or F2 cue

3. **Three-level probing** per episode:
   - Action correctness
   - Constraint compliance (the main metric)
   - Inferred-intent text probe (diagnostic)

4. **Time-aligned ostensive moment.** Annotate the cue's frame range so
   we can run cue-masking ablations.

5. **Three difficulty tiers per family**: clean / distracted / adversarial.
   Adversarial tier (cue contradicts literal) is the headline.

6. **Compositional split**: novel object × known cue, known object × novel
   cue token, novel scene × known rule. Not random splits.

## Open implementation questions

- Audio support in Habitat for F4 — is there a clean overlay path, or
  do we render audio out-of-band and present it as a separate VLA input?
  Most current VLAs do not consume audio; for now, F4 cues should be
  encodable as *visual* signals (recoil, gesture) with audio as optional.
- How rich is Habitat's pointing IK? May need to extend the behavior
  policy to support explicit deictic gestures.
- Scene library: HSSD covers homes; we may want kitchen/desk variants.
  Investigate before scenario design.

## What we are NOT committing to

- Multi-platform v0. One platform, done well.
- Full BEHAVIOR-1K task coverage. We are not trying to cover household
  activities; we are constructing targeted ostensive vignettes.
- VR human-in-the-loop. Tempting, but out of scope until real-video
  Phase 3.
