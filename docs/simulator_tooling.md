# Simulator tooling

Reference for the `oscar` package and the scripts built on it. This tooling
was the first prototyping layer on Habitat 3.0: it builds and edits scenes from
natural language and drives the humanoid by hand, so that cue scenarios can be
staged and inspected before they are rendered at scale.

## Components

| Module | Role |
|---|---|
| `oscar.scene_generator.SceneGenerator` | Turns a request into a JSON scene specification; optionally checks a rendered frame against the request |
| `oscar.scene_builder.HabitatSceneBuilder` | Executes a specification against a running simulator |
| `oscar.humanoid_control` | Humanoid locomotion, gestures, object interaction and the camera system |

The flow for one request:

```
"put the humanoid in front of the fridge"
        |
        v
SceneGenerator.generate_scene()        LLM returns a JSON specification
        |
        v
HabitatSceneBuilder.build_from_spec()  objects, articulated states, humanoid pose
        |
        v
render frame
        |
        v
SceneGenerator.verify_with_vision()    {"success", "analysis", "issues", "correction"}
```

## Scene specification

Every field is optional. A specification can be written by hand and passed
straight to `build_from_spec`.

```json
{
  "objects": [
    {
      "handle": "005_tomato_soup_can",
      "position": [1.0, 0.9, -2.0],
      "rotation": [0.0, 0.0, 0.0, 1.0],
      "state": {"is_clean": true, "is_powered_on": false},
      "on_receptacle": "table_top"
    }
  ],
  "articulated_objects": [
    {"name": "fridge", "link_states": {"0": 1.5, "1": 0.8}}
  ],
  "humanoid": {
    "action": "move_to",
    "target": "sink",
    "relation": "in_front_of"
  },
  "query": {"type": "nearby_objects", "target": "humanoid"}
}
```

| Field | Meaning |
|---|---|
| `objects[].handle` | Object template; partial names are matched against the scene's template library |
| `objects[].on_receptacle` | Place on a named receptacle instead of at `position` |
| `articulated_objects[].link_states` | Joint position per link index (doors, drawers, cabinets) |
| `humanoid.action` | `teleport`, `move_to` or `rotate` |
| `humanoid.relation` | `in_front_of`, `next_to`, `behind`, `left_of`, `right_of` |
| `query.type` | `position`, `nearby_objects` or `receptacles` |

LLM output is repaired before use: markdown fences are stripped, unquoted and
numeric JSON keys are fixed, and object names that do not exist in the scene
are mapped to the closest available handle.

## Placing the humanoid

The navmesh only describes the floor, so a navigable point can still sit
inside a counter. `move_humanoid_near_object` therefore:

1. Samples candidate positions around the target at several distances
   (0.8 to 2.0 m) and angle offsets that depend on the relation
   (`next_to` searches the full circle in 30 degree steps).
2. Keeps candidates that are navigable and snaps them to the navmesh.
3. Rejects candidates where the humanoid volume, a 0.3 m radius cylinder from
   0 to 1.8 m, overlaps the bounding box of any articulated object.
4. Picks the candidate with the lowest cost (distance, plus a small penalty
   for angle offset) and turns the humanoid to face the target.

## Humanoid controls

Full set in `python -m oscar.humanoid_control`. `scripts/scene_walker.py` and
`scripts/live_scene_editing.py` use a subset of the same bindings.

| Key | Action |
|---|---|
| `I` / `K` | Walk forward / backward |
| `J` / `L` | Strafe left / right |
| `U` / `O` | Turn left / right |
| `Space` | Pick the nearest object |
| `T` | Throw the held object |
| `G` | Release the held object |
| `1` / `2` / `3` | Raise left / right / both arms |
| `4` | Wave (right hand) |
| `5` | Arms forward |
| `6` / `7` | Bend left / right elbow |
| `0` | Reset arms |
| `C` | Cycle fixed cameras |
| `Z` | Toggle free camera (`W A S D` move, `Q` / `E` up and down, `I J K L U O` rotate, `B` reset) |
| `+` / `-` | Move fixed cameras away from / toward the scene centre |
| `[` / `]` | Lower / raise fixed cameras |
| `V` | Save the camera layout to `camera_config.json` |
| `N` | Toggle navmesh visualisation |
| `P` | Print humanoid and camera positions |
| `M` | Reset the episode |
| `Esc` | Quit |

In `scripts/live_scene_editing.py`, `X` opens a prompt for a typed request,
which is applied to the running scene.

Walking uses the humanoid gait controller
(`translate_and_rotate_with_gait`). Playback of the walk cycle is calibrated
to the commanded linear and angular speed and the control frequency
(`set_framerate_for_linspeed`), which keeps the gait in step with physics.

## Joint map

Gestures are set per joint as quaternions `(x, y, z, w)` on the SMPL-X
skeleton. The joints used by the gesture presets:

| Index | Joint |
|---|---|
| 12 | neck |
| 13, 14 | left, right collar |
| 15 | head |
| 16, 17 | left, right shoulder |
| 18, 19 | left, right elbow |
| 20, 21 | left, right wrist |

```python
from oscar.humanoid_control import JointController

joints = JointController(humanoid_controller)
joints.raise_right_arm(90)
joints.apply_to_humanoid(kin_humanoid)
```
