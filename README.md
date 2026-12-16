# OSCAR

**Ostensive and Safe Control for Autonomous Robotics**

OSCAR asks whether robot foundation models can read *ostensive cues*: the
signals people produce when they are showing a robot something rather than
simply doing it. Slowed, marked movement. Pointing and body orientation. A
mid-reach correction. Visible distress. Underspecified language such as
"bring me that".

The working thesis is that a vision-language-action model which treats human
behaviour as communication about intent, and not only as information about the
world, gains intent understanding and safe behaviour together, without a
separate constraint specification. The full claim, what would falsify it, and
the answers to the strongest objections are in [`docs/`](docs).

## Status

Ongoing independent research.

| Component | State | Location |
|---|---|---|
| Thesis, objections, cue taxonomy, related work, research plan | Written | [`docs/00`](docs/00_thesis.md) to [`docs/04`](docs/04_plan.md) |
| Simulator choice and PARTNR integration design | Written | [`docs/05`](docs/05_simulator_decision.md), [`docs/06`](docs/06_partnr_integration.md) |
| Habitat 3.0 and PARTNR on a headless H200 | Working, documented | [`docs/07_setup.md`](docs/07_setup.md), [`notes/infrastructure_log.md`](notes/infrastructure_log.md) |
| Language-driven scene builder and humanoid controller | Working prototype | [`oscar/`](oscar), [`scripts/`](scripts) |
| Forecasting safety violations from VLA policy features | Experiments run | [`experiments/safevla_probing/`](experiments/safevla_probing) |
| Cue renderer, cue clip set, VLM evaluation harness | Not yet in this repository | |

## Cue families

| Family | Channel | Example |
|---|---|---|
| F1. Temporal marking | Timing | Slowed motion, marked pauses |
| F2. Spatial deixis | Direction | Pointing, body orientation toward a referent |
| F3. Trajectory intervention | Embedded action | Mid-reach pull-away, repositioning correction |
| F4. Affective and prosodic ostension | Non-verbal expression | Hesitation, recoil, distress |
| F5. Linguistic underspecification | Language with gaps | "Bring me that" with no verbal referent |

Definitions, observable signatures and design constraints for each family are
in [`docs/02_taxonomy.md`](docs/02_taxonomy.md).

## Repository layout

```
docs/                        research design and engineering documentation
notes/                       infrastructure log and open questions
oscar/                       Python package
  scene_builder.py             executes JSON scene specifications in Habitat
  scene_generator.py           natural language to scene specification (LLM)
  humanoid_control.py          humanoid walking, gestures, object interaction, cameras
scripts/                     runnable entry points built on the package
tests/                       offline tests (no simulator, no API key)
experiments/safevla_probing/ notebooks: probing SafeVLA policy features
```

## Setup

Linux with an NVIDIA GPU is required. Rendering is headless through EGL. The
complete, tested installation sequence, including PARTNR, dataset downloads and
every known issue, is in [`docs/07_setup.md`](docs/07_setup.md). In short:

```bash
mamba create -n oscar python=3.9 -y
mamba activate oscar
mamba install -c conda-forge -c aihabitat habitat-sim withbullet headless -y

git clone https://github.com/facebookresearch/partnr-planner.git
cd partnr-planner
git submodule update --init --recursive
pip install -e third_party/habitat-lab/habitat-lab
pip install -e third_party/habitat-lab/habitat-baselines
pip install -r requirements.txt
pip install -e .
# then download the datasets listed in docs/07_setup.md, section 3.9

git clone https://github.com/yourkln/oscar.git ../oscar
pip install -e ../oscar
```

## Usage

The scripts load scenes and humanoid assets through relative `data/` paths, so
run them from the directory that holds the Habitat `data/` folder (the
`partnr-planner` checkout above).

```bash
# Build scenes from hand-written specifications (no LLM needed)
python ../oscar/scripts/build_scene_offline.py

# Language-driven scene construction
export ANTHROPIC_API_KEY=...
python ../oscar/scripts/build_scene.py

# Humanoid viewer with live scene editing from typed requests
python ../oscar/scripts/live_scene_editing.py

# Build a scene from a prompt, then walk the humanoid through it
python ../oscar/scripts/scene_walker.py --scene-prompt "Put three cans on the kitchen counter"

# Humanoid controller on its own
python -m oscar.humanoid_control
```

Without an API key the language-driven scripts fall back to predefined scenes.
Controls, the scene specification format and the placement algorithm are
described in [`docs/simulator_tooling.md`](docs/simulator_tooling.md).

Offline tests:

```bash
python tests/test_scene_generator.py
```

## Documentation

| Document | Contents |
|---|---|
| [`00_thesis.md`](docs/00_thesis.md) | The claim in three parts, and what follows if it is right or wrong |
| [`01_stress_test.md`](docs/01_stress_test.md) | Seven reviewer objections, answered, with design consequences |
| [`02_taxonomy.md`](docs/02_taxonomy.md) | Five families of ostensive cues |
| [`03_related_work.md`](docs/03_related_work.md) | Natural pedagogy, pragmatic IRL, VLA safety, legibility |
| [`04_plan.md`](docs/04_plan.md) | Phases, decision points, risk register |
| [`05_simulator_decision.md`](docs/05_simulator_decision.md) | Why Habitat 3.0 |
| [`06_partnr_integration.md`](docs/06_partnr_integration.md) | Cue layer on top of PARTNR skills |
| [`07_setup.md`](docs/07_setup.md) | Installation, configuration, known issues |
| [`simulator_tooling.md`](docs/simulator_tooling.md) | Scene builder and humanoid controller reference |
| [`references.bib`](docs/references.bib) | Bibliography |

## Built on

- [Habitat 3.0](https://github.com/facebookresearch/habitat-lab) and
  [habitat-sim](https://github.com/facebookresearch/habitat-sim)
- [PARTNR](https://github.com/facebookresearch/partnr-planner) for the
  multi-agent planner and skills
- [HSSD](https://huggingface.co/datasets/hssd/hssd-hab) scenes, SMPL-X
  humanoids animated with AMASS motion capture
- [SafeVLA](https://github.com/PKU-Alignment/SafeVLA) policy rollouts for the
  probing experiments

These are dependencies and are not vendored here. The free-camera helper in
`oscar/humanoid_control.py` follows habitat-lab's `examples/interactive_play.py`
(MIT License).
