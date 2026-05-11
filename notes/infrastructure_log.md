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


