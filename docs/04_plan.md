# OSCAR — Project Plan (v1)

## Shape

One paper, three contributions:
1. **OSCAR-Bench** — evaluation for ostensive safety/intent in VLAs.
2. **OSCAR method** — two-stage inference + constraint-consistency loss
   that lifts a VLA's ostensive performance.
3. **Real-robot validation** on SO-101 (stretch; only if v2 method works).

Target venue: **CoRL or RSS** (preferred) / **NeurIPS D&B** (fallback).

## Phases

### Phase 0 — Foundation (month 0–1)
- Foundational docs (this directory). **Done.**
- Read three core papers in full: Csibra & Gergely 2009; Ho et al. 2016;
  ASIMOV benchmark paper.
- Decide: are we OK with the v1 thesis as written, or do we need a
  second round of refinement?

**Exit criterion.** A 4-page conceptual draft we both sign off on.

### Phase 1 — Benchmark v0, sim only (month 1–3)
- Pick sim platform: **RoboCasa** (kitchen tasks, supports scripted
  humanoid demonstrators) vs. **ManiSkill3** (more rigid-body manipulation)
  vs. **Habitat 3.0** (full social sim). Decision pending; lean RoboCasa.
- ~150 scenarios across 5 families × ~30 each.
- Each scenario has a literal-rule twin.
- Zero-shot eval of:
  - **Open VLAs:** OpenVLA, π0, SmolVLA.
  - **Closed VLAs (API):** Gemini Robotics, Helix (if accessible), GR00T N1.
  - **Trivial baselines:** literal-instruction-follower, always-refuse.
- Headline plot: ostensive-vs-literal compliance gap by family.

**Exit criterion (KILLSWITCH).** Either:
  (a) frontier VLAs collapse on ostensive scenarios (especially F3, F4) →
      method work is justified, proceed.
  (b) they handle it fine → thesis is wrong as stated; pivot to a
      positive-characterization paper or rework the thesis.

### Phase 2 — Method v1 (month 3–6)
- Two-stage architecture: pragmatic inference module (frozen VLM:
  Qwen2-VL or LLaVA-NeXT) + VLA backbone (OpenVLA first).
- Training data: synthetic + sim-collected (ostensive demo, latent
  intent, expert trajectory) triples.
- Loss: behavior cloning + intent recovery + constraint-consistency.
- Train on H200. Target: positive ostensive lift on Phase 1 benchmark.

**Exit criterion.** Method beats SafeVLA-style constraint-spec baseline
on the ostensive benchmark by a margin that survives ablation.

### Phase 3 — Benchmark v1, real video (month 5–8, parallel to Phase 2)
- IRB / consent paperwork (start month 5).
- Recruit 3–5 actors. Film scenarios in a controlled lab setting.
- ~300 real-video scenarios covering all 5 families.
- Re-evaluate all baselines and OSCAR v1 on real video.

**Exit criterion.** Sim and real-video results agree directionally
(same VLAs fail, same OSCAR lift). If not: report the gap honestly; it
is itself a contribution.

### Phase 4 — Method v2, full ablations (month 6–10)
- Apply OSCAR method to π0 and SmolVLA (3 backbones × on/off = 6 cells).
- Intent-intermediate ablation (the central one — see stress test
  objection 6).
- SIFToM-equivalent ablation (only Family 5 enabled).
- Constraint-consistency loss ablation.
- Cross-family transfer (train on F1+F2, test on F3+F4).

**Exit criterion.** Full ablation table; intent-intermediate ablation
significantly hurts safety while preserving task — confirms unification
claim.

### Phase 5 — SO-101 real-robot validation (month 9–12)
- 20-task suite, in-distribution scenarios from Phase 3.
- Show OSCAR-trained policy transfers from video-only training to
  physical arm.
- This is a *stretch* and a *demo* — not a primary contribution. It
  exists to convert reviewer concerns about sim-to-real.

**Exit criterion.** Working video demo for the paper supplementary;
quantitative comparison optional.

### Phase 6 — Write-up & submission (month 11–13)
- Paper draft (target 9 pages + appendix).
- Internal reviews; external trusted reads.
- Submit to chosen venue.

## Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| Sim ostensive cues unconvincing | Medium-high | Real-video Phase 3 is the validation; sim is for v0 only. |
| IRB delays Phase 3 | Medium | Start paperwork month 1, not month 5. |
| Method v1 doesn't lift | Medium | Benchmark is publishable on its own (Phase 1 killswitch already passed). |
| Frontier VLAs handle ostension fine | Low-medium | Phase 1 killswitch catches this; pivot to characterization paper. |
| Scooped by a similar paper | Low | The cross-domain framing (relevance theory + VLA safety) is unusual; preprint Phase 1 early to claim ground. |
| Compute insufficient for π0 fine-tune | Low | LoRA fallback; SmolVLA as full-finetune anchor. |

## Decision points (where we should pause and reassess)

1. **End of Phase 0:** Is the thesis right? Sign off or refine.
2. **End of Phase 1:** Killswitch — does the benchmark confirm the gap?
3. **End of Phase 2:** Does the method actually lift? If no, paper is
   benchmark-only.
4. **End of Phase 3:** Do sim and real agree?
5. **End of Phase 4:** Are the ablations clean?

Each is a real fork. Do not commit to the next phase until the previous
exit criterion is honestly met.
