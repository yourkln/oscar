# OSCAR — Setup and environment guide

**Last updated:** 2026-05-13

Full installation sequence, the configuration that matters, and every known
issue, in the order you will hit them.

---

## 1. What OSCAR is

**OSCAR = Ostensive & Safe Control for Autonomous Robotics.** Research project
testing whether modern LLMs/VLAs can read **ostensive cues** from humans
(motionese, gaze, hesitation, intervention) — not just literal instructions.

The thesis, conceptual scaffolding, taxonomy of 5 cue families (F1-F5), and
research plan are in:

- `docs/00_thesis.md`
- `docs/01_stress_test.md`
- `docs/02_taxonomy.md`
- `docs/03_related_work.md`
- `docs/04_plan.md`
- `docs/05_simulator_decision.md`
- `docs/06_partnr_integration.md`

Read those for the *what*. This document is the *how*.

---

## 2. System setup

- **Compute:** RunPod pod with NVIDIA H200 (143GB VRAM), CUDA 12.4, driver 570+.
- **Persistent volume:** `/workspace` (NOT `/`, which is ephemeral overlay).
  All work lives under `/workspace/oscar/`.
- **Container env:** the standard PyTorch-base image from RunPod. Needs
  `NVIDIA_DRIVER_CAPABILITIES=compute,display,graphics,utility,video` (graphics
  cap is what exposes EGL — verify via `env | grep NVIDIA`).
- **Conda env:** `oscar` on Python 3.9 (not 3.10 — habitat-sim doesn't ship
  3.10 builds).

---

## 3. Install — exact sequence

### 3.1 System libraries (one-time, inside container)

```bash
apt-get update && apt-get install -y \
  libglvnd0 libgl1 libglx0 libegl1 libgles2 \
  libegl1-mesa-dev mesa-utils \
  pkg-config git wget ca-certificates build-essential git-lfs
git lfs install
```

### 3.2 NVIDIA EGL ICD config (if missing)

```bash
# Check if NVIDIA EGL is registered with libglvnd
ls /usr/share/glvnd/egl_vendor.d/
# Should show 10_nvidia.json. If missing:
cat > /usr/share/glvnd/egl_vendor.d/10_nvidia.json <<EOF
{"file_format_version": "1.0.0", "ICD": {"library_path": "libEGL_nvidia.so.0"}}
EOF
```

### 3.3 Verify EGL works (the `eglinfo` binary is broken on RunPod — bypass with a C test)

```bash
cat > /tmp/egl_test.c <<'EOF'
#include <EGL/egl.h>
#include <stdio.h>
int main(void) {
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLint maj=0, min=0;
    if (!eglInitialize(d, &maj, &min)) { return 1; }
    printf("EGL %d.%d  vendor: %s\n", maj, min, eglQueryString(d, EGL_VENDOR));
    return 0;
}
EOF
gcc /tmp/egl_test.c -lEGL -o /tmp/egl_test && /tmp/egl_test
# Should print: EGL 1.5  vendor: NVIDIA
```

### 3.4 Miniforge in the persistent volume

```bash
cd /workspace
wget https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash Miniforge3-Linux-x86_64.sh -b -p /workspace/miniforge

# Persist in shell
cat >> ~/.bashrc <<'EOF'
export MAMBA_ROOT_PREFIX=/workspace/miniforge
source /workspace/miniforge/etc/profile.d/conda.sh
source /workspace/miniforge/etc/profile.d/mamba.sh
EOF
source ~/.bashrc
```

### 3.5 Conda env + Habitat

```bash
mamba create -n oscar python=3.9 -y
mamba activate oscar
mamba install -c conda-forge -c aihabitat habitat-sim withbullet headless -y
```

### 3.6 PARTNR (which brings its own habitat-lab fork)

```bash
cd /workspace/oscar
git clone https://github.com/facebookresearch/partnr-planner.git
cd partnr-planner
git submodule sync
git submodule update --init --recursive

pip install -e third_party/habitat-lab/habitat-lab
pip install -e third_party/habitat-lab/habitat-baselines
pip install -e third_party/transformers-CFG
pip install -r requirements.txt
pip install pybullet==3.0.4
pip install -e .
```

### 3.7 Pin PyTorch to the CUDA build (PARTNR's install can leave CPU-only torch)

```bash
pip uninstall -y opencv-python-headless    # if present (numpy 2.x problem)
SITE=$(python -c "import sys, sysconfig; print(sysconfig.get_paths()['purelib'])")
rm -rf "$SITE"/torch "$SITE"/torch-* "$SITE"/torchvision "$SITE"/torchvision-* \
       "$SITE"/torchaudio "$SITE"/torchaudio-*

pip install --no-cache-dir \
  torch==2.4.1 torchvision==0.19.1 torchaudio==2.4.1 \
  --index-url https://download.pytorch.org/whl/cu124

# Verify
python -c "import torch; print('cuda?', torch.cuda.is_available())"
```

### 3.8 Pin numpy + opencv to compatible versions

```bash
pip install --no-cache-dir numpy==1.26.4 pillow==10.4.0 opencv-python==4.10.0.84
```

### 3.9 Datasets

```bash
cd /workspace/oscar/partnr-planner

python -m habitat_sim.utils.datasets_download \
  --uids rearrange_task_assets hab_spot_arm hab3-episodes habitat_humanoids \
         habitat_test_scenes hab3_bench_assets ycb \
  --data-path data/ --no-replace --no-prune

git clone https://huggingface.co/datasets/ai-habitat/OVMM_objects data/objects_ovmm --recursive
git clone -b partnr https://huggingface.co/datasets/hssd/hssd-hab data/versioned_data/hssd-hab
(cd data/versioned_data/hssd-hab && git lfs pull)
ln -s versioned_data/hssd-hab data/hssd-hab

git clone https://huggingface.co/datasets/ai-habitat/partnr_episodes data/versioned_data/partnr_episodes
(cd data/versioned_data/partnr_episodes && git lfs pull)
mkdir -p data/datasets
ln -s ../versioned_data/partnr_episodes data/datasets/partnr_episodes
ln -s versioned_data/partnr_episodes/checkpoints data/models
```

### 3.10 Patch the OpenAI wrapper (PARTNR's is Azure-only)

```bash
python3 - <<'PYEOF'
p = '/workspace/oscar/partnr-planner/habitat_llm/llm/openai_chat.py'
src = open(p).read()
if 'from openai import OpenAI, AzureOpenAI' not in src:
    src = src.replace(
        "from openai import AzureOpenAI",
        "from openai import OpenAI, AzureOpenAI",
    )
old = '''        try:
            api_key = os.getenv("OPENAI_API_KEY")
            assert len(api_key) > 0, ValueError("No OPENAI_API_KEY keys provided")
        except Exception:
            raise ValueError("No OPENAI API keys provided")
        try:
            endpoint = os.getenv("OPENAI_ENDPOINT")
            assert len(endpoint) > 0, ValueError("No OPENAI_ENDPOINT keys provided")
        except Exception:
            raise ValueError("No OPENAI endpoint keys provided")
        self.client = AzureOpenAI(
            api_version="2024-06-01",
            api_key=api_key,
            azure_endpoint=f"https://{endpoint}",
        )'''
new = '''        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("No OPENAI_API_KEY provided")
        endpoint = os.getenv("OPENAI_ENDPOINT")  # optional; if set, use Azure
        if endpoint:
            self.client = AzureOpenAI(
                api_version="2024-06-01",
                api_key=api_key,
                azure_endpoint=f"https://{endpoint}",
            )
        else:
            self.client = OpenAI(api_key=api_key)'''
if old in src:
    src = src.replace(old, new)
    open(p, 'w').write(src)
    print("patched")
else:
    print("already patched (or file diverged)")
PYEOF
```

### 3.11 Bump openai/httpx for compatibility

```bash
pip install --upgrade --no-cache-dir 'openai>=1.40' 'httpx>=0.27,<0.28'
```

### 3.12 Export your OpenAI key

```bash
echo 'export OPENAI_API_KEY="sk-..."' >> /workspace/.bashrc
source /workspace/.bashrc
```

---

## 4. Critical gotchas — what NOT to do

### 4.1 Lighting

HSSD scenes load with `no_lights` layout. Articulated agents (Spot, humanoid)
render as black silhouettes unless you enable HBAO.

**FIX:** add `habitat.simulator.habitat_sim_v0.enable_hbao=True` to any
rendering invocation.

### 4.2 Sensor naming — never trust the names

In each robot's `params.cameras` dict (habitat-lab source), these are the
ACTUAL camera names. Use these in `sim.get_sensor_observations()`:

- **Spot:** `head_stereo_left`, `head_stereo_right`, `articulated_agent_arm_rgb`
  (wrist link 6), `articulated_agent_jaw_rgb` (also link 6), `third`
- **Humanoid:** `head` (with `cam_look_at_pos`), `third`
- **Fetch:** `articulated_agent_arm`, `head`, `third`
- **Stretch:** `head` (link 14), `third`

The names PARTNR uses in its `sim_sensors` config (`head_rgb`, `arm_rgb`, etc.)
DO NOT match these — they create separate stage-level sensors that don't
properly track the agent. Always prefer canonical names above when capturing
observations.

### 4.3 Multi-agent observations are FLAT

`sim.get_sensor_observations()` returns `{agent_<id>_<sensor>: img}` —
NOT `{agent_id: {sensor: img}}`. Don't index by agent_id.

### 4.4 Episode filtering

`+habitat.dataset.episode_ids=['4']` **does not actually filter** the dataset
in PARTNR. To run a specific episode, build a single-episode dataset file:

```python
import json, gzip
src = "data/datasets/partnr_episodes/v0_0/val_mini.json.gz"
with gzip.open(src, "rt") as f: data = json.load(f)
filtered = dict(data)
filtered["episodes"] = [ep for ep in data["episodes"]
                        if str(ep.get("episode_id")) == "4"]
with gzip.open("/tmp/episode_4_only.json.gz", "wt") as f:
    json.dump(filtered, f)
```

Then use `habitat.dataset.data_path=/tmp/episode_4_only.json.gz`.

### 4.5 Full observability for the LLM planner

Setting `world_model.partial_obs=False` alone does NOT make the LLM see all
objects. You also need:

- `agent_asymmetry=False`
- Confirm the prompt template (`zero_shot_prompt.yaml`) has
  `{world_description}` placeholder (it does as of 2026-05).
- The prompt's static example *encourages* exploration — patch it if needed
  (see §6).

### 4.6 `prompt_w_updatedobjects_only`

This flag controls whether the prompt shows ALL objects or only recently
observed ones. It exists in the centralized planner config but not the
single-agent decentralized config — append it with `+`:

```
+evaluation.agents.agent_0.planner.plan_config.prompt_w_updatedobjects_only=False
```

### 4.7 OpenCV/Qt issues

`opencv-python-headless` pulls in numpy 2.0 and breaks every habitat package.
Use `opencv-python==4.10.0.84` (regular) + apply the `play=False` patch to
PARTNR's video utilities — see `humanoid_smoke.py` style for capturing
frames with `imageio` directly, sidestepping cv2 playback entirely.

### 4.8 Skip exploration

The LLM planner's default prompt has a baked-in few-shot example saying
"Since there are no objects found I should explore". Even with full obs and
populated world graph, this biases the LLM toward `Explore`. To skip
exploration cleanly, patch `zero_shot_prompt.yaml`:

```python
old = """Here is an example:
Thought: Since there are no objects found I should explore a room I have not explored yet
Explore[<room name>]
Assigned!"""
new = """You have FULL visibility of all objects above. Do NOT use Explore unless no relevant objects are listed. Navigate directly.

Here is an example:
Thought: From the World Description I see apple_2 on counter_34. Navigate there.
Navigate[apple_2]
Assigned!"""
```

### 4.9 Known crash: planner_demo + Navigate on certain scenes

`planner_demo` reliably **core-dumps in habitat-sim** during the first
`Navigate` skill execution on some scenes (we hit it on episodes 4 and 78).
The crash is downstream of the LLM (the planning succeeds) and is NOT fixed
by any of the Hydra overrides we tried.

Workaround: render OSCAR scenarios via `oscar_parallel_demo.py` (which uses
a different skill-execution path), not `planner_demo`.

---

## 5. What works — proven artifacts

### 5.1 `humanoid_smoke.py` / `humanoid_motion.py`

Bare habitat-sim scripts that render a humanoid in a scene. Pre-PARTNR.
Documented in `notes/infrastructure_log.md`. Useful for first-principles
debugging; not the OSCAR critical path anymore.

### 5.2 `oscar_parallel_demo.py` (`/workspace/oscar/partnr-planner/`)

The working multi-view scenario renderer:

- Loads one PARTNR episode (any episode id)
- Submits skills to BOTH agents via `planner.process_high_level_actions`
- Captures `agent_0_third_rgb`, `agent_1_third_rgb`, plus optionally
  `articulated_agent_arm_rgb`, `articulated_agent_jaw_rgb`
- Builds a labeled grid mp4 + per-view mp4s
- h264 crf=18, looks paper-quality with HBAO enabled

Run:

```bash
cd /workspace/oscar/partnr-planner
HYDRA_FULL_ERROR=1 python oscar_parallel_demo.py \
    hydra.run.dir="." \
    habitat.dataset.data_path=data/datasets/partnr_episodes/v0_0/val_mini.json.gz \
    +oscar_episode_id="334" \
    +oscar_robot_skill="Navigate" +oscar_robot_target="apple_5" \
    +oscar_human_skill="Wait" +oscar_human_target="" \
    habitat.simulator.habitat_sim_v0.enable_hbao=True
```

### 5.3 `run_apple_baseline.sh`

The working `planner_demo` invocation (note: still crashes during Navigate
execution; left for reference because PLANNING is correct):

```bash
cd /workspace/oscar/partnr-planner
HYDRA_FULL_ERROR=1 python -m habitat_llm.examples.planner_demo \
    --config-name baselines/single_agent_zero_shot_react_summary.yaml \
    habitat.dataset.data_path=/tmp/episode_4_only.json.gz \
    'llm@evaluation.agents.agent_0.planner.plan_config.llm=openai_chat' \
    +evaluation.test_episode_count=1 \
    "instruction='Bring me the apple'" \
    mode='cli' \
    world_model.partial_obs=False \
    agent_asymmetry=False \
    habitat.simulator.habitat_sim_v0.enable_hbao=True
```

### 5.4 Interactive `skill_runner`

Stable. Type skills at a prompt; runs them; renders mp4 via `make_video`.

```bash
HYDRA_FULL_ERROR=1 python -m habitat_llm.examples.skill_runner \
    hydra.run.dir="." \
    habitat.dataset.data_path=data/datasets/partnr_episodes/v0_0/val_mini.json.gz \
    +skill_runner_episode_id="4" \
    +skill_runner_show_topdown=False \
    +skill_runner_show_videos=False
```

Commands at the prompt: `entities`, `Navigate 0 <name>`, `Pick 0 <name>`,
`Place 0 <obj>,<rel>,<furn>,None,None`, `make_video`, `exit`.

---

## 6. OSCAR research state (as of 2026-05-13)

### What's done
- Phase 0: thesis, stress-test, taxonomy, related work, plan.
- Phase 1: Habitat 3.0 standalone scenarios (F1 pedagogical pointing prototype).
- Phase 2: PARTNR integration — multi-agent + multi-view rendering on the H200.

### What's pending
- **OstensiveSkillMixin** — the humanoid behavior modulator (see
  `docs/06_partnr_integration.md` for the design). Subclass each PARTNR
  oracle skill, override `_internal_act` to add motionese / pause / gesture
  modulation based on `cue_mode`. ~80 lines of code.
- **Scenario specs** — hand-authored JSON files (S1-S4 from the research plan).
  ~5 minutes per spec.
- **Scenario runner** — extends `oscar_parallel_demo.py` to consume a spec
  and render the showing+doing pair. ~200 lines.
- **Evaluation harness** — feed rendered videos to GPT-4o vision / a VLA;
  measure showing vs doing success rate.

### Open issues
- `planner_demo` core-dump on Navigate (§4.9). Not blocking OSCAR's research;
  may matter for text-only-LLM baseline evaluation.
- Multi-camera names: drop the stage-level `head_rgb`, use canonical robot
  cameras (§4.2).
