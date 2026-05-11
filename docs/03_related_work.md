# OSCAR — Related Work Map (v1)

Four neighboring literatures. For each: what they get right, what they
leave on the table, and OSCAR's precise differentiation.

---

## A. Ostensive communication & natural pedagogy

**Foundational.**
- Sperber & Wilson, *Relevance: Communication and Cognition* (1986). The
  inferential model of communication. Distinguishes ostensive-inferential
  from coded communication.
- Csibra & Gergely, *Natural pedagogy* (Trends Cog Sci 2009). Infants
  detect ostensive cues, expect referential content, generalize to kind.

**Robotics applications (pre-VLA).**
- Vollmer et al., *People Modify Their Tutoring Behavior in Robot-Directed
  Interaction for Action Learning*. Empirical baseline: adults motionese
  with robots.
- Various contingency-detection HRI papers (2010s).

**What they get right.** The cognitive scaffolding — ostension as a
distinct communicative mode; the natural-pedagogy three-step
(eye contact → referential expectation → kind-generalization).

**What they leave on the table.** No connection to foundation models, no
VLA-scale architecture, no safety connection.

**OSCAR's move.** Take the cognitive frame and operationalize it for
modern VLAs. We are downstream of this literature, not in competition.

## B. Pragmatic / pedagogical IRL & ToM in embodied agents

**Closest direct competitors.**
- Ho et al., *Showing versus Doing: Teaching by Demonstration* (NeurIPS
  2016). Pedagogical IRL — demonstrations as communicative acts.
- Sigaud et al., *Pedagogical Demonstrations and Pragmatic Learning in
  Artificial Tutor-Learner Interactions* (2022).
- Hadfield-Menell et al., *Cooperative IRL* / off-switch game.
- Wang et al., *SIFToM* (2024). Spoken instruction with ToM.
- *FAMER* (2025). Desire-based mental reasoning for vague goals.
- *MindForge* (2024). Embodied agents with ToM.

**What they get right.** Treating human input as evidence about
*intent*, not just optimal behavior. The math of communicative
demonstrations. Inference-time ToM for embodied agents.

**What they leave on the table.**
- Multi-channel ostension. All operate on a single channel (demos for
  pedagogical IRL; speech for SIFToM; reward signals for cooperative IRL).
- Safety as a joint output. Their target is sample-efficient learning or
  goal recovery, not safety.
- Scale. Pedagogical IRL works on small, often tabular problems.
- Negative ostension. None of them handle the case where the human's
  cue is "don't do this" expressed non-linguistically.

**OSCAR's move.** Multi-channel ostension, foundation-model scale,
safety as joint output. Position pedagogical IRL as a single-channel
ancestor.

## C. Safety in VLAs / foundation-model robotics

**Active and growing.**
- *ASIMOV Benchmark* (DeepMind). Robot constitutions from human
  consensus + injury reports. Explicit, inspectable rules.
- *SafeVLA* (constrained MDP + SafeRL). Explicit constraint specs.
- *VLA-Risk* (scenario benchmark for physical robustness).
- *VLSA / AEGIS* (plug-and-play safety constraint layer).
- *Safe Learning for Contact-Rich Robot Tasks* (survey, 2025).

**What they get right.** Inspectable, modifiable rules; formal
guarantees where possible; the case for transparency in safety-critical
robotics.

**What they leave on the table.** The bridge between a rule and a
*situation*. A constitution that says "don't endanger fragile objects"
cannot, by itself, recognize that *this* item is fragile *to this
person*. Recognition happens through perception of human communicative
behavior — which is exactly what's not modeled.

**OSCAR's move.** Position as *complementary*: ostensive inference is
the perceptual layer that grounds constitutional rules in situations.
Headline experiment is (constitution alone) vs. (constitution + OSCAR)
vs. (OSCAR alone). Never frame as replacement.

## D. Legibility & intent expression (robot → human)

**The mirror image.**
- Dragan et al. (legible motion, 2010s).
- *Legibility Modulator* (Oct 2025): diffusion-based controllable
  legibility.

**What they get right.** Motion as an ostensive channel; legibility as
a controllable property.

**What they leave on the table.** All unidirectional. Robot signals to
human; human signals to robot is not modeled.

**OSCAR's move.** The reverse direction — humans signal ostensively to
the robot. A natural follow-up paper is bidirectional ostension; for
now, the scope is human → robot only.

---

## Differentiation summary (one-liner each)

- **vs. Natural pedagogy (A):** we operationalize it for VLAs.
- **vs. Pedagogical IRL / SIFToM (B):** we go multi-channel and add safety
  as a joint output.
- **vs. Safe VLA work (C):** we are the perceptual bridge between rules
  and situations; complementary, not competing.
- **vs. Legible motion (D):** opposite direction of the same channel.

If any of these one-liners stops being defensible, the corresponding
section of the paper needs to be reframed.
