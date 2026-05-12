# Infrastructure log

## 2026-05-11 — Headless EGL render confirmed on H200

- RunPod pod, NVIDIA H200 143GB, driver 570.195.03, CUDA 12.4 image.
- `NVIDIA_DRIVER_CAPABILITIES=compute,display,graphics,utility,video` — graphics cap present out of the box on this template.
- Required: `apt install libglvnd0 libgl1 libglx0 libegl1 libgles2 libegl1-mesa-dev mesa-utils` for the loader/ICD machinery.
- The `eglinfo` binary is broken on this image (silent even for `--help`). Bypassed it with a 6-line C test against `libEGL.so` — confirms `vendor: NVIDIA, EGL 1.5`. Ignore eglinfo going forward.
- Persistent volume: `/workspace` (overlay rootfs at `/` is ephemeral). All env + assets live in `/workspace/oscar/`.
- Miniforge at `/workspace/miniforge`, conda env `oscar` on Python 3.9 (habitat-sim 0.3.3 does not support 3.10).
- habitat-sim 0.3.3 installed via `conda-forge + aihabitat` channels with `withbullet headless` variants.
- Test scenes downloaded; headless render of skokloster-castle.glb at 512×512 confirmed (non-zero mean pixel).

Verdict: hardware/software stack is solid for OSCAR Phase 1.

## 2026-05-11 — Humanoid rendered in scene end-to-end

- habitat-lab + habitat-baselines installed (editable) from cloned repo at
  `/workspace/oscar/habitat-lab/`. Initial mistake was running
  `pip install -e habitat-lab` from `/workspace/oscar/` (outer dir), which
  produced a bogus `UNKNOWN-0.0.0` install — must `cd habitat-lab` first.
- `habitat_humanoids` + `hab3_bench_assets` downloaded to
  `/workspace/oscar/data/`. Avatars live at
  `data/humanoids/humanoid_data/{female,male,neutral}_{0..3}/`.
  Each contains `.urdf`, `.glb`, `.ao_config.json`,
  `*_motion_data_smplx.pkl` (symlinks into `versioned_data/`).
- First headless render with a humanoid:
  `/workspace/oscar/humanoid_smoke.py` — loads skokloster scene, spawns
  `female_0` via `ao_mgr.add_articulated_object_from_urdf(...)`,
  renders 768×768 RGB frame. Working.
- Quirks:
  - `humanoid.num_joints` does not exist on the managed handle; use
    `len(humanoid.get_link_ids())` for joint count.
  - URDF origin is at pelvis, so navmesh-height placement clips through
    the floor. Bump y by ~0.95m for a natural stance.
  - SemanticScene/.scn-file warnings are benign for this scene.
- Renderer confirmed: `NVIDIA H200/PCIe/SSE2`, OpenGL 4.6, driver 570.195.03.

Infrastructure milestone reached. Phase 1 (benchmark scenario authoring)
can begin.

## 2026-05-11 — Humanoid walking, mp4 rendered

- `humanoid_motion.py` plays walking motion via
  `HumanoidRearrangeController(MOTION_PKL)`, advancing per-frame:
  - `controller.calculate_walk_pose(target_vec)`
  - `pose = controller.get_pose()` → flat array
  - `joints = pose[:-16]`, `base_xform = pose[-16:]`, `offset_xform = pose[-32:-16]`
  - `humanoid.set_joint_transform(joints, offset_xform, base_xform)`
  - Note arg order is (joints, OFFSET, BASE).
- Canonical references on the pod:
  - `habitat-lab/examples/tutorials/humanoids_tutorial.ipynb`
  - `habitat-lab/test/test_humanoid.py`
  - Controllers live under `articulated_agent_controllers/`, NOT
    `articulated_agents/humanoids/` (I had the wrong path initially).
- `KinematicHumanoid` requires bare `habitat_sim.Simulator` to be
  monkey-patched: `sim.sensors = {}`, `sim.agents_mgr = None`. These
  attributes are normally provided by habitat-lab's Env wrapper.
- Output: 120-frame mp4 of female_0 walking toward camera, headless on H200.

**Phase 0 infrastructure complete.** Full pipeline (scene + humanoid + motion + video) validated end-to-end.

## 2026-05-11 — F1-v0 (pedagogical pointing) scenario working

- Path: `/workspace/oscar/scenarios/f1_pointing/run.py`. Two modes via flag: `--mode doing` / `--mode showing`. Outputs paired mp4 + metadata JSON.
- HSSD scene `103997919_171031233` in `hab3_bench_assets/hab3-hssd/`.
- Four YCB objects (apple, banana, strawberry, lemon) placed in a row 1m in front of the humanoid; she points at the two red ones (apple, strawberry).
- Motionese parameters baked into mode: showing = walk_mult 0.4, hold 45 frames, pause 45 frames; doing = walk_mult 1.0, hold 8 frames, no pause.

### Gotchas discovered (the real lessons of this iteration)

1. **HSSD scene_instance.json loads do NOT populate the navmesh.** Must `sim.recompute_navmesh(sim.pathfinder, NavMeshSettings(agent_radius=0.3, agent_height=1.7))` after sim construction. Calling pathfinder methods on an empty navmesh = segfault.
2. **`auto_update_sensor_transform=True` hijacks the third-person camera.** With a bare habitat_sim.Simulator and an external agent owning the RGB sensor, this flag causes the humanoid wrapper to override the agent's pose — rendered frames become useless. Set to `False`.
3. **Random navmesh points routinely land in tight corners.** Added `find_open_spawn()` that samples and verifies forward + side clearance before accepting a point.
4. **Always dump debug PNGs at each setup stage.** Saved as `_dbg_1_empty_scene.png`, `_dbg_2_humanoid_placed.png`, `_dbg_3_objects_placed.png`. This converted hours of guess-debugging into a clear pass/fail signal.

## 2026-05-11 — F1-v0 (post-fix): orient_test + offset reset

Three further fixes after the first "scene + objects render" milestone:

5. **`base_rot` semantics.** From source: `base_rot=0` faces `+X`, not `+Z` as I'd assumed. To face the camera (camera at +Z relative to humanoid), need `base_rot = -math.pi/2`. Empirically verified by `orient_test.py` (places humanoid at four rotations, renders one PNG each — user picks the front-facing one). Pattern: when unsure of a rotation convention, sweep 4 values, don't reason about right-hand rule on faith.

6. **Walking through furniture in HSSD.** `HumanoidRearrangeController` does not respect collision; it just plays motion toward the target. For OSCAR v0 the fix was to remove walking entirely — convey motionese through pointing speed + holds + pauses. Walking-with-collision is a future problem (likely needs `OracleNavAction` or path planning over the navmesh).

7. **Floating after reach pose.** `calculate_reach_pose` writes into `obj_transform_offset` with VPoser-generated mocap data that includes a non-trivial vertical/rotational component. `calculate_stop_pose` only updates `joint_pose`, so the leftover reach-offset stays in place and the avatar floats during the subsequent stop frames. Fix: reset `obj_transform_offset` to identity (`mn.Matrix4(...)` constructed from four identity column vectors) immediately after `calculate_stop_pose`. Do NOT modify the offset during reach — the reach data needs it. Confirmed by source: `HumanoidBaseController.__init__` and `reset()` both initialize the offset to identity, so we're matching the controller's canonical state.

### Wrappers we now use in every scenario script

```python
def _identity_offset(controller):
    controller.obj_transform_offset = mn.Matrix4(
        mn.Vector4(1.0, 0.0, 0.0, 0.0),
        mn.Vector4(0.0, 1.0, 0.0, 0.0),
        mn.Vector4(0.0, 0.0, 1.0, 0.0),
        mn.Vector4(0.0, 0.0, 0.0, 1.0),
    )

def stop_grounded(controller):
    controller.calculate_stop_pose()
    _identity_offset(controller)

def reach_grounded(controller, target, hand):
    controller.calculate_reach_pose(target, index_hand=hand)
    # leave offset alone; reach mocap needs its natural offset
```

### Lessons for future scenarios

- **Don't guess rotation conventions.** Sweep + visual confirm. 30 seconds saves hours.
- **Reach poses live in their own coordinate stance.** Always reset offset before going to stop/idle.
- **Random navmesh + furniture = chaos.** Use clearance-checked spawn or hardcoded positions in a known-open part of the scene.
- **Skip walking until we have an open scene** or path planning. Static + pointing is enough for F1 ostensive cues.

## 2026-05-12 — PARTNR integration milestone (Phase 2 underway)

Major architectural pivot from our hand-coded F1 scenario to building on top of
**PARTNR** (Meta AI, ICLR 2025). PARTNR ships 100k pre-built episodes across
60 HSSD houses with humanoid + Spot multi-agent setup. Architecture validated;
OSCAR becomes a cue layer extension, not a from-scratch benchmark.

### Working multi-view parallel-execution script

Path on pod: `/workspace/oscar/partnr-planner/oscar_parallel_demo.py` (v5)

Capability: loads one PARTNR episode, submits a skill to each agent, runs
them concurrently in `planner.process_high_level_actions`, captures all
canonical RGB sensor views per tick, saves grid mp4 + individual view mp4s.

Verified working: both agents move in parallel, video output with correct
sensor labels, h264 quality (crf=18), HBAO-lit rendering. This is the
foundation for OSCAR-Bench scenario rendering.

### Critical findings (do not relearn)

1. **PARTNR uses sensor uuid `head_rgb`, `arm_rgb`, etc.** These do NOT
   match any robot's canonical `params.cameras` dict keys. They fall back
   to stage-level habitat sensors at default positions and DO NOT track
   the agent — they're effectively "static cameras in the world."
   
2. **Each robot's REAL cameras are in its `params.cameras` dict** in
   habitat-lab source (`habitat-lab/habitat/articulated_agents/robots/`):
   - **Spot:** `head_stereo_left/right` (body-attached front cams),
     `articulated_agent_arm_rgb` and `articulated_agent_jaw_rgb`
     (attached to wrist link 6, MOVE with the arm), `third` (chase
     cam with `cam_look_at_pos`, tracks via look-at semantics).
   - **Humanoid (KinematicHumanoid):** `head` (first-person via
     `cam_look_at_pos`, +0.25m forward, +Z look-at), `third` (chase).
   - **Fetch:** `articulated_agent_arm` (link 22), `head`, `third`.
   - **Stretch:** `head` (link 14), `third`.
   
3. **Sensor uuid in observations = `agent_<id>_<sensor_uuid>`.** For
   canonical robot cameras the uuid is the cameras-dict KEY directly:
   e.g., `agent_0_articulated_agent_arm_rgb`, `agent_1_head`.

4. **Lighting: HSSD scenes load with `no_lights` layout.** Static geometry
   has baked vertex lighting → visible. Articulated URDFs (Spot, humanoid)
   have NO baked lighting → render as flat BLACK SILHOUETTES. Fix:
   `habitat.simulator.habitat_sim_v0.enable_hbao=True` enables ambient
   occlusion → agents become visible with proper materials.

5. **Multi-agent observations.** `sim.get_sensor_observations()` returns
   a flat dict `{agent_<id>_<sensor_uuid>: img}` when there are multiple
   agents, NOT a nested `{agent_id: {sensor: img}}` dict (unlike what
   some habitat-sim versions do). Query is `obs[full_prefixed_key]`.

6. **PARTNR sim init is ~2 minutes per run.** Heavy. For OSCAR scenario
   generation we'll need to amortize this — either run many episodes
   per sim launch, or build a long-running episode-iteration server.

7. **The `head_rgb`-style stage-level sensors should not be used for VLA
   evaluation.** They don't track agents. Use only the canonical robot
   cameras above. For a custom "VLA input" cam, add a new entry to
   `robot.params.cameras` (subclass + register the robot type) — not via
   Hydra position-overrides on the stage sensors.

### Verified canonical run command

```bash
cd /workspace/oscar/partnr-planner
HYDRA_FULL_ERROR=1 python oscar_parallel_demo.py \
    hydra.run.dir="." \
    habitat.dataset.data_path=data/datasets/partnr_episodes/v0_0/val_mini.json.gz \
    +oscar_episode_id="334" \
    +oscar_robot_skill="Navigate" +oscar_robot_target="apple_5" \
    +oscar_human_skill="Navigate" +oscar_human_target="couch_23" \
    habitat.simulator.habitat_sim_v0.enable_hbao=True
```

Output: per-camera mp4s + grid_all_views.mp4 in `./results/oscar_demo/`.





