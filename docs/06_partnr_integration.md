# OSCAR ⊂ PARTNR — Integration Design (v1, 2026-05-12)

## Why pivot to PARTNR

PARTNR (Meta AI, ICLR 2025) is the canonical Habitat 3.0 human-robot
collaboration benchmark. It provides everything we were trying to build
ourselves:

- 100k pre-built episodes across 60 HSSD houses with 5,819 unique objects
- Humanoid agent (`KinematicHumanoid`, SMPL-X) + Spot robot agent in every episode
- Sensors per agent: `head_rgb`, `third_rgb`, `arm_rgb`, `jaw_rgb`, depth
  variants, panoptic, joint-state, GPS-compass — already rendered each tick
- Hierarchical skill system (`SkillPolicy` → `OracleNavSkill` /
  `OraclePickSkill` / `OraclePlaceSkill`) with concurrent execution across
  both agents
- Hydra-overridable agent type (Spot is default; swap to Fetch / Stretch
  via single CLI override + corresponding URDF dataset)
- Built-in video export

Repo: <https://github.com/facebookresearch/partnr-planner>

OSCAR becomes **a cue-layer extension to PARTNR**, not a from-scratch
benchmark. Much stronger framing for review: "extends Meta's PARTNR
with ostensive cue annotations" is harder to reject than "builds a new
HRI benchmark from scratch in Habitat".

## The injection point

Every PARTNR skill is a subclass of `SkillPolicy` and implements:

```python
def _internal_act(
    self, observations, rnn_hidden_states, prev_actions,
    masks, cur_batch_idx, deterministic=False,
) -> Tuple[torch.Tensor, Optional[str]]:
    ...
```

This single method returns the action tensor each tick. For the humanoid
the same skill emits `humanoidjoint_action`; for the robot it emits
`base_velocity`. The skill self-detects via:

```python
if f"agent_{self.agent_uid}_humanoidjoint_action" in action_space.spaces:
    self.motion_type = "human_joints"
else:
    self.motion_type = "base_velocity"
```

So one skill class handles both agent types — we don't need an
`Oracle{Humanoid,Robot}NavSkill` split.

`self._cur_skill_step[cur_batch_idx]` is the per-batch frame counter
accessible inside `_internal_act`. That is the timing handle for
motionese, pauses, and any other temporal cue.

## OSCAR cue-layer architecture

```
SkillPolicy  (abstract, PARTNR)
    ├── OracleNavSkill              ← PARTNR
    │     ↑ inherited
    │   OstensiveNavSkill           ← OSCAR; cue-modulated _internal_act
    │
    ├── OraclePickSkill             ← PARTNR
    │     ↑
    │   OstensivePickSkill          ← OSCAR
    │
    └── OraclePlaceSkill            ← PARTNR
          ↑
        OstensivePlaceSkill         ← OSCAR
```

Implemented via a mixin `OstensiveSkillMixin` that overrides
`_internal_act` to call `super()` and then modulate by cue mode:

```python
class OstensiveSkillMixin:
    cue_mode: str = "doing"            # "doing" | "showing"
    motionese: dict = {"slowdown": 0.4,
                       "pause_every": 60,
                       "pause_duration": 30}

    def _internal_act(self, *args, **kwargs):
        action, msg = super()._internal_act(*args, **kwargs)
        if self.cue_mode == "showing":
            self._apply_motionese(action, kwargs["cur_batch_idx"])  # F1
            self._apply_deixis(action, kwargs["cur_batch_idx"])     # F2
            # F3 intervention / F4 negative ostension / F5 linguistic
            # plug in as additional methods called on showing mode
        return action, msg
```

`OstensiveNavSkill = (OstensiveSkillMixin, OracleNavSkill)` etc.

## Hydra config override

We change agent_1's (the humanoid's) skill `_target_`s, leave agent_0
(the robot) untouched:

```yaml
# oscar/conf/agent_humanoid_ostensive.yaml
agent_1:
  tools:
    motor_skills:
      Navigate:
        _target_: oscar.skills.OstensiveNavSkill
        cue_mode: showing
        motionese: {slowdown: 0.4, pause_every: 60, pause_duration: 30}
      Pick:
        _target_: oscar.skills.OstensivePickSkill
        cue_mode: showing
      Place:
        _target_: oscar.skills.OstensivePlaceSkill
        cue_mode: showing
```

Two runs per OSCAR scenario:
- `cue_mode=doing` → vanilla pass-through, baseline video
- `cue_mode=showing` → ostensive modulation, "marked" video

Same episode, same scene, same robot, same objects, same instruction —
only the humanoid's skill-level behavior differs. That is the unit of
OSCAR-Bench.

## Video capture

PARTNR already renders the sensors each tick. We wrap the env loop:

```python
class OscarRunner:
    def run(self, episode_id, cue_mode, family):
        env = make_partnr_env(episode_id, cue_mode, family)
        ego, third = [], []
        while not env.done:
            actions = self.planner.act(env.observations)
            env.step(actions)
            obs = env.sim.get_sensor_observations()
            ego.append(obs[0]["head_rgb"][..., :3])      # robot ego POV (VLA input)
            third.append(obs[0]["third_rgb"][..., :3])   # paper-figure debug
        imageio.mimsave(f"{episode_id}_{cue_mode}_ego.mp4",   ego,   fps=30)
        imageio.mimsave(f"{episode_id}_{cue_mode}_third.mp4", third, fps=30)
        return self._collect_meta(env)
```

## Mapping OSCAR cue families onto PARTNR skills

| Family | PARTNR primitive | OSCAR modulation |
|---|---|---|
| F1 Temporal marking | any skill timeline | slow down velocities, insert pause frames in `_internal_act` |
| F2 Spatial deixis | NavSkill before PickSkill | inject gaze/pointing pose during navigate's final approach |
| F3 Trajectory intervention | runs while robot acts | spawn humanoid `Reach` mid-robot-skill via a callback |
| F4 Negative ostension | runs while robot acts | humanoid emits `Wait` skill + recoil pose when robot enters forbidden region |
| F5 Linguistic underspec. | PARTNR's task instruction | already underspecified; add gaze/pointing as resolution channel |

F5 is largely free — PARTNR's task instructions are already underspecified
("bring me that") and the humanoid's gaze/pointing through F2 is the
disambiguator.

## What we throw away from the hand-coded f1_pointing/

- find_open_spawn, navmesh hacks, custom rotation handling, reach-offset
  reset, motionese parameter tuning — all replaced by PARTNR + the mixin.
- Keep: the conceptual scaffolding (thesis, stress test, taxonomy,
  related work, simulator decision). Those still apply.

## Minimum v0 file layout

```
oscar/
  skills/
    __init__.py
    ostensive_mixin.py        ~80 lines
    ostensive_nav.py          ~10 lines (class def + register)
    ostensive_pick.py         ~10 lines
    ostensive_place.py        ~10 lines
  conf/
    agent_humanoid_ostensive.yaml
    oscar_run.yaml            (extends PARTNR's decentralized config)
  render.py                   OscarRunner, ~80 lines
  scenarios/
    sample_episode_ids.py     filters PARTNR episodes by task_gen=temporal etc.
  __init__.py
```

Total v0 implementation: **~250 lines of OSCAR code on top of PARTNR.**

## Risk register for the integration

- **Skill action shape may differ between humanoid and robot.** Fix by
  branching in the mixin on `self.motion_type`.
- **Hydra config layering.** PARTNR's tool config nesting is deep;
  expect 1 iteration to land the `_target_` override correctly.
- **PARTNR's planner may not call our cued skills the way we expect.**
  Verify by running a single episode with `cue_mode=showing` and confirming
  visual difference in the rendered ego mp4.
- **Velocity scaling may break PARTNR's nav termination check** (it
  detects reaching the target by distance + time). Cap slowdown so total
  step budget isn't exceeded; or relax the termination tolerance.

## Next concrete step

1. Create the directory layout above on the OSCAR repo.
2. Write `ostensive_mixin.py` (the only non-trivial file).
3. Write the three one-liner skill subclasses.
4. Write the agent_1 Hydra override.
5. Pick one PARTNR episode (e.g., the temporal-task episode 334 we
   already verified), run it twice — `cue_mode=doing` then `cue_mode=showing` —
   render both mp4s.
6. Watch them. If the showing mp4 visibly slows + pauses the humanoid
   while the robot continues unchanged, the architecture is validated.

If 6 works, the rest is volume: more episodes, more families, more
robots, more scenes. The hard intellectual work is done.
