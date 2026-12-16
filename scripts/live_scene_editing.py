#!/usr/bin/env python3
"""
Humanoid viewer with live, language-driven scene editing.

Opens the humanoid controller on the rearrangement scene at 1024x1024. While
it runs, typed requests ("put the humanoid in front of the fridge", "open the
fridge halfway", "place three cans on the counter") are turned into scene
specifications by the LLM and applied in place; with an API key, the result is
checked against the request from the rendered frame. Without
``ANTHROPIC_API_KEY`` it runs with predefined scenes.

Usage:
    export ANTHROPIC_API_KEY=...
    python scripts/live_scene_editing.py

Run from a directory that holds the Habitat ``data/`` folder (scenes,
humanoid assets), such as the partnr-planner checkout from docs/07_setup.md.
"""

import os
import sys
import cv2
import numpy as np
import magnum as mn
import habitat
import habitat_sim
from habitat.core.logging import logger

from oscar.scene_builder import HabitatSceneBuilder
from oscar.scene_generator import SceneGenerator
from oscar.humanoid_control import (
    configure_humanoid,
    CameraManager,
    JointController,
    MOTION_DATA_PATH,
    LINEAR_SPEED,
    ANGULAR_SPEED,
    CTRL_FREQ
)
from habitat.tasks.rearrange.utils import euler_to_quat


# ============================================================================
# IMPROVED FREE CAMERA (camera-relative movement)
# ============================================================================

class ImprovedFreeCamHelper:
    """Free camera with proper camera-relative movement."""

    def __init__(self):
        self._is_free_cam_mode = False
        self._free_rpy = np.zeros(3)  # Roll, Pitch, Yaw
        self._free_xyz = np.zeros(3)  # Position

    @property
    def is_free_cam_mode(self):
        return self._is_free_cam_mode

    def toggle_mode(self):
        """Toggle free camera mode."""
        self._is_free_cam_mode = not self._is_free_cam_mode
        if self._is_free_cam_mode:
            print("FREE CAMERA MODE - Fly anywhere!")
            print("   W/S: Forward/Back | A/D: Left/Right | Q/E: Up/Down")
            print("   I/K: Look up/down | J/L: Turn left/right | U/O: Roll")
            print("   B: Reset camera | Z: Exit free cam")
        else:
            print("FOLLOW CAMERA MODE - Following humanoid")
            # Reset camera when exiting
            self._free_rpy = np.zeros(3)
            self._free_xyz = np.zeros(3)

    def update_camera(self, key: str, sim):
        """Update camera with camera-relative movement."""
        if not self._is_free_cam_mode:
            return None

        # Rotation controls (in place rotation)
        offset_rpy = np.zeros(3)
        if key == "i":  # Pitch down (look down)
            offset_rpy[2] += 1
        elif key == "k":  # Pitch up (look up)
            offset_rpy[2] -= 1
        elif key == "j":  # Yaw left (turn left)
            offset_rpy[0] += 1
        elif key == "l":  # Yaw right (turn right)
            offset_rpy[0] -= 1
        elif key == "u":  # Roll left
            offset_rpy[1] += 1
        elif key == "o":  # Roll right
            offset_rpy[1] -= 1

        # Apply rotation offset
        offset_rpy *= 0.1
        if np.any(offset_rpy):
            self._free_rpy += offset_rpy

        # Translation controls (camera-relative movement)
        offset_xyz_local = np.zeros(3)
        if key == "q":  # Up (world up)
            offset_xyz_local[1] += 1
        elif key == "e":  # Down (world down)
            offset_xyz_local[1] -= 1
        elif key == "w":  # Forward (camera forward)
            offset_xyz_local[2] += 1
        elif key == "s":  # Backward (camera backward)
            offset_xyz_local[2] -= 1
        elif key == "a":  # Left (camera left)
            offset_xyz_local[0] += 1
        elif key == "d":  # Right (camera right)
            offset_xyz_local[0] -= 1
        elif key == "b":  # Reset camera
            self._free_rpy = np.zeros(3)
            self._free_xyz = np.zeros(3)
            print("Camera reset to origin")

        # Transform local movement to world space using current rotation
        offset_xyz_local *= 0.1
        if np.any(offset_xyz_local):
            # Create rotation quaternion from current RPY
            rot_y_rad = -self._free_rpy[0]  # Yaw
            rotation = mn.Quaternion.rotation(
                mn.Rad(rot_y_rad),
                mn.Vector3(0, 1, 0),
            )
            # Transform the offset by rotation (except Y which stays world-up)
            offset_world = rotation.transform_vector(mn.Vector3(*offset_xyz_local))
            self._free_xyz += np.array([offset_world.x, offset_xyz_local[1], offset_world.z])

        # Create quaternion from Euler angles for rendering
        quat = euler_to_quat(self._free_rpy)
        quat_list = list(quat.vector) + [quat.scalar]

        # Get observation from this camera position/rotation
        obs = sim.get_observations_at(
            position=mn.Vector3(*self._free_xyz),
            rotation=quat_list,
            keep_agent_at_new_pose=False
        )

        return obs


# ============================================================================
# AUTO-FIX FUNCTIONS
# ============================================================================

def fix_object_handles(scene_spec, sim):
    """Auto-correct object handles by finding full template paths."""
    if "objects" not in scene_spec:
        return scene_spec

    template_mgr = sim.get_object_template_manager()

    for obj in scene_spec["objects"]:
        original_handle = obj["handle"]

        if "/" in original_handle or original_handle.endswith(".object_config.json"):
            if template_mgr.get_library_has_handle(original_handle):
                continue

        matches = template_mgr.get_template_handles(original_handle)

        if len(matches) >= 1:
            print(f"  [AUTO-FIX] '{original_handle}' -> '{matches[0]}'")
            obj["handle"] = matches[0]

    return scene_spec


def fix_articulated_object_names(scene_spec, sim):
    """Auto-correct articulated object names by adding :0000 suffix if needed."""
    if "articulated_objects" not in scene_spec:
        return scene_spec

    ao_mgr = sim.get_articulated_object_manager()
    available_aos = ao_mgr.get_object_handles()

    for ao in scene_spec["articulated_objects"]:
        original_name = ao["name"]

        if original_name in available_aos:
            continue

        if not original_name.endswith("_:0000"):
            fixed_name = original_name + "_:0000"
            if fixed_name in available_aos:
                print(f"  [AUTO-FIX] '{original_name}' -> '{fixed_name}'")
                ao["name"] = fixed_name
                continue

        for available in available_aos:
            if original_name.lower() in available.lower():
                print(f"  [AUTO-FIX] '{original_name}' -> '{available}'")
                ao["name"] = available
                break

    return scene_spec


def get_demo_scene(user_input):
    """Generate demo scenes when API key is not available."""
    user_lower = user_input.lower()

    # Humanoid positioning commands with smart relation detection
    if "humanoid" in user_lower:
        # Detect target object
        target = None
        if "sink" in user_lower:
            target = "sink"
        elif "fridge" in user_lower or "refrigerator" in user_lower:
            target = "fridge"
        elif "table" in user_lower:
            target = "table"
        elif "counter" in user_lower:
            target = "counter"
        elif "cabinet" in user_lower:
            target = "cabinet"

        # Detect spatial relation
        relation = "in_front_of"  # default
        if "in front" in user_lower or "front of" in user_lower:
            relation = "in_front_of"
        elif "next to" in user_lower or "beside" in user_lower or "near" in user_lower:
            relation = "next_to"
        elif "behind" in user_lower:
            relation = "behind"
        elif "left" in user_lower and "of" in user_lower:
            relation = "left_of"
        elif "right" in user_lower and "of" in user_lower:
            relation = "right_of"

        if target:
            return {
                "objects": [],
                "articulated_objects": [],
                "humanoid": {
                    "action": "move_to",
                    "target": target,
                    "relation": relation
                }
            }
        elif "teleport" in user_lower:
            return {
                "objects": [],
                "articulated_objects": [],
                "humanoid": {
                    "action": "teleport",
                    "position": [2.0, 0.0, 3.0],
                    "rotation_y": 0.0
                }
            }

    # Scene queries
    elif "where" in user_lower and "humanoid" in user_lower:
        return {
            "query": {
                "type": "position",
                "target": "humanoid"
            }
        }
    elif "nearby" in user_lower or "what" in user_lower:
        return {
            "query": {
                "type": "nearby_objects"
            }
        }
    elif "receptacle" in user_lower:
        return {
            "query": {
                "type": "receptacles"
            }
        }

    # Object spawning - phone (use can as placeholder)
    elif "phone" in user_lower:
        return {
            "objects": [
                {
                    "handle": "002_master_chef_can",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": [],
            "note": "Using can as phone placeholder - actual phone model may vary by scene"
        }

    # Articulated objects
    elif "fridge" in user_lower and "open" in user_lower:
        return {
            "objects": [],
            "articulated_objects": [
                {"name": "fridge_:0000", "link_states": {0: 1.2}}
            ]
        }
    elif "cabinet" in user_lower:
        return {
            "objects": [],
            "articulated_objects": [
                {"name": "cabinet_:0000", "link_states": {0: 0.9}}
            ]
        }

    # Regular object spawning
    elif "banana" in user_lower:
        return {
            "objects": [
                {
                    "handle": "011_banana",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }
    elif "can" in user_lower:
        return {
            "objects": [
                {
                    "handle": "002_master_chef_can",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }

    # Default fallback
    else:
        return {
            "objects": [
                {
                    "handle": "002_master_chef_can",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }


# ============================================================================
# LLM SCENE SETUP PHASE
# ============================================================================

def llm_setup_phase(env, sim):
    """LLM scene modification phase - console input before visualization."""

    # Check API key
    use_llm = os.environ.get("ANTHROPIC_API_KEY") is not None

    if use_llm:
        print("\n  [LLM] API key found")
        generator = SceneGenerator()
    else:
        print("\n  [LLM] Demo mode (no API key)")
        generator = None

    # Initialize scene builder (humanoid will be set later)
    scene_builder = HabitatSceneBuilder(sim)

    print("\n" + "="*80)
    print("LLM SCENE SETUP - SOPHISTICATED CONTROL")
    print("="*80)
    print("\nAvailable Commands:")
    print("\n  === OBJECT MANIPULATION ===")
    print("  'spawn a phone on the table'")
    print("  'place banana on counter'")
    print("  'open the fridge'")
    print("  'close all drawers'")
    print("\n  === HUMANOID CONTROL (after visualization starts) ===")
    print("  'put humanoid next to the sink'")
    print("  'move humanoid to position x=2, z=3'")
    print("  'rotate humanoid to face the fridge'")
    print("\n  === SCENE QUERIES ===")
    print("  'where is the humanoid'")
    print("  'what objects are nearby'")
    print("  'list all receptacles'")
    print("\n  === UTILITY ===")
    print("  'info'  - Show available objects")
    print("  'done'  - Finish setup and start visualization")
    print("  'skip'  - Skip LLM setup")
    print("="*80 + "\n")

    while True:
        try:
            user_input = input("Setup command (or 'done'/'skip'): ").strip()

            if not user_input:
                continue

            if user_input.lower() in ['done', 'skip', 'd', 's']:
                print("\n[READY] Starting humanoid visualization...")
                break

            # Info command
            if user_input.lower() == 'info':
                print("\n[INFO] Available objects in scene:")

                # Show articulated objects (fridge, cabinets, etc.)
                ao_mgr = sim.get_articulated_object_manager()
                articulated_objs = ao_mgr.get_object_handles()
                print(f"\n  Articulated Objects ({len(articulated_objs)}):")
                for i, obj_name in enumerate(articulated_objs[:10], 1):
                    obj = ao_mgr.get_object_by_handle(obj_name)
                    num_links = len(obj.joint_positions)
                    print(f"    {i}. {obj_name} ({num_links} joints)")
                if len(articulated_objs) > 10:
                    print(f"    ... and {len(articulated_objs) - 10} more")

                # Show object templates
                template_mgr = sim.get_object_template_manager()
                templates = template_mgr.get_template_handles("")
                print(f"\n  Object Templates ({len(templates)}):")
                for i, template in enumerate(templates[:10], 1):
                    short = template.split("/")[-1].replace(".object_config.json", "")
                    print(f"    {i}. {short}")
                if len(templates) > 10:
                    print(f"    ... and {len(templates) - 10} more")
                print()
                continue

            # Generate scene
            print(f"\n[PROCESSING] '{user_input}'")

            if use_llm:
                print("  [LLM] Generating scene...")
                scene_spec = generator.generate_scene(user_input)
            else:
                print("  [Demo] Using predefined scene...")
                scene_spec = get_demo_scene(user_input)

            if scene_spec:
                # Auto-fix
                scene_spec = fix_object_handles(scene_spec, sim)
                scene_spec = fix_articulated_object_names(scene_spec, sim)

                # Build scene
                print("  [Building] Applying changes...")
                scene_builder.build_from_spec(scene_spec)

                # Step physics to settle (more steps for articulated objects)
                print("  [Settling] Physics simulation...")
                for _ in range(120):
                    sim.step_physics(1.0 / 60.0)

                # Verify articulated object states
                if "articulated_objects" in scene_spec:
                    ao_mgr = sim.get_articulated_object_manager()
                    for ao_spec in scene_spec["articulated_objects"]:
                        obj = ao_mgr.get_object_by_handle(ao_spec["name"])
                        print(f"  [Verify] {ao_spec['name']} joint positions: {obj.joint_positions}")

                print("  [SUCCESS] Scene updated!\n")
            else:
                print("  [ERROR] Failed to generate scene\n")

        except KeyboardInterrupt:
            print("\n[SKIP] Starting visualization...")
            break
        except Exception as e:
            print(f"  [ERROR] {e}\n")


# ============================================================================
# HUMANOID VISUALIZATION PHASE
# ============================================================================

def humanoid_visualization_phase(env, sim, scene_builder, generator, use_llm):
    """Humanoid visualization phase with live LLM scene modification."""

    # Initialize humanoid
    kin_humanoid, humanoid_controller = configure_humanoid(sim, MOTION_DATA_PATH)
    logger.info("Humanoid initialized")

    # Set humanoid in scene builder for positioning commands
    scene_builder.set_humanoid(kin_humanoid)
    logger.info("Scene builder connected to humanoid")

    # Initialize joint controller
    joint_ctrl = JointController(humanoid_controller)

    # Initialize camera system
    camera_mgr = CameraManager(sim)

    if sim.pathfinder.is_loaded:
        bounds = sim.pathfinder.get_bounds()
        camera_mgr.setup_corner_cameras(bounds)
        logger.info("NavMesh loaded")

    # Free camera with improved camera-relative movement
    free_cam = ImprovedFreeCamHelper()

    # Initialize free camera at humanoid position
    humanoid_pos = kin_humanoid.base_pos
    free_cam._free_xyz = np.array([humanoid_pos.x, humanoid_pos.y + 1.6, humanoid_pos.z])
    print(f"[FreeCam] Initial position set to humanoid: {free_cam._free_xyz}")

    # Create window
    window_name = "Humanoid + LLM Scene"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 1280, 720)

    # State variables
    forward_speed = 0.0
    rot_speed = 0.0

    print("\n" + "="*80)
    print("HUMANOID CONTROL + FREE CAMERA + LIVE LLM (SOPHISTICATED)")
    print("="*80)
    print(f"\n  Motion Speed: {LINEAR_SPEED} m/s linear, {ANGULAR_SPEED} rad/s angular")
    print(f"  Physics Rate: {CTRL_FREQ} Hz")
    print("\n  === LLM SCENE MODIFICATION (PRESS X) ===")
    print("  X     : Enter LLM mode (sophisticated real-time control!)")
    print("\n  Object Spawning:")
    print("    'spawn a phone on the table'")
    print("    'place 3 bananas in a row on counter'")
    print("    'put a can next to the sink'")
    print("\n  Humanoid Positioning:")
    print("    'put humanoid next to the sink'")
    print("    'move humanoid to x=2, z=3'")
    print("    'teleport humanoid to fridge'")
    print("\n  Articulated Objects:")
    print("    'open the fridge door'")
    print("    'close all cabinet doors'")
    print("    'open drawer 1 halfway'")
    print("\n  Scene Queries:")
    print("    'where is the humanoid'")
    print("    'what's nearby'")
    print("    'list receptacles'")
    print("\n  === HUMANOID CONTROL ===")
    print("  I/K   : Walk forward/backward")
    print("  J/L   : Strafe left/right")
    print("  U/O   : Rotate left/right")
    print("\n  === CAMERA SYSTEM ===")
    print("  C     : Switch camera view (overhead, corners)")
    print("  Z     : Toggle FREE CAMERA (fly anywhere!)")
    print("    W/S : Forward/Backward (in free cam)")
    print("    A/D : Left/Right (in free cam)")
    print("    Q/E : Up/Down (in free cam)")
    print("    I/K/J/L/U/O : Rotate camera (in free cam)")
    print("    B   : Reset camera position")
    print("\n  === CAMERA ADJUSTMENT ===")
    print("  +/-   : Adjust camera offset (distance from center)")
    print("  [ ]   : Adjust camera height")
    print("  V     : Save camera config to file")
    print("\n  === JOINT CONTROL (GESTURES) ===")
    print("  1     : Raise left arm")
    print("  2     : Raise right arm")
    print("  3     : Raise both arms")
    print("  4     : Wave hand")
    print("  5     : Arms forward")
    print("  6     : Bend left elbow")
    print("  7     : Bend right elbow")
    print("  0     : Reset arms")
    print("\n  N : NavMesh | P : Position | M : Reset | ESC : Quit")
    print("="*80 + "\n")

    logger.info("Starting visualization loop...")

    try:
        # Don't reset - preserve LLM scene modifications!
        # Just step to get initial observation
        obs = env.step({"action": "empty", "action_args": {}})

        while True:
            key = cv2.waitKey(10) & 0xFF

            if key == 27:  # ESC
                break

            # Convert key code to string for controls
            key_str = chr(key).lower() if 32 <= key <= 126 else None

            # Camera controls
            if key == ord('c') or key == ord('C'):
                camera_mgr.cycle_camera()
            elif key == ord('z') or key == ord('Z'):
                free_cam.toggle_mode()
            elif key == ord('+') or key == ord('='):
                camera_mgr.adjust_offset(0.05)
            elif key == ord('-') or key == ord('_'):
                camera_mgr.adjust_offset(-0.05)
            elif key == ord('['):
                camera_mgr.adjust_height(-0.5)
            elif key == ord(']'):
                camera_mgr.adjust_height(0.5)
            elif key == ord('v') or key == ord('V'):
                camera_mgr.save_config()

            # Joint controls
            if key == ord('1'):
                joint_ctrl.raise_left_arm(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('2'):
                joint_ctrl.raise_right_arm(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('3'):
                joint_ctrl.raise_both_arms(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('4'):
                joint_ctrl.wave_hand()
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('5'):
                joint_ctrl.arms_forward(45)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('6'):
                joint_ctrl.bend_left_elbow(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('7'):
                joint_ctrl.bend_right_elbow(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
            elif key == ord('0'):
                joint_ctrl.reset_arms()
                joint_ctrl.apply_to_humanoid(kin_humanoid)

            # LLM mode toggle
            if key == ord('x') or key == ord('X'):
                print("\n" + "="*70)
                print("[LLM MODE] SOPHISTICATED SCENE CONTROL + VISION VERIFY")
                print("="*70)
                print("Examples:")
                print("  • 'spawn a phone on the table'")
                print("  • 'put humanoid next to the sink'")
                print("  • 'open the fridge door'")
                print("  • 'where is the humanoid'")
                print("  • 'info' - show available objects")
                print("  • 'verify' - check last command with AI vision")
                print("="*70)
                user_input = input("Command (or 'cancel'): ").strip()

                if user_input and user_input.lower() not in ['cancel', 'c']:
                    if user_input.lower() == 'info':
                        # Show info
                        print("\n[INFO] Available objects in scene:")
                        ao_mgr = sim.get_articulated_object_manager()
                        articulated_objs = ao_mgr.get_object_handles()
                        print(f"\n  Articulated Objects ({len(articulated_objs)}):")
                        for i, obj_name in enumerate(articulated_objs[:10], 1):
                            obj = ao_mgr.get_object_by_handle(obj_name)
                            num_links = len(obj.joint_positions)
                            print(f"    {i}. {obj_name} ({num_links} joints)")
                        if len(articulated_objs) > 10:
                            print(f"    ... and {len(articulated_objs) - 10} more")

                        template_mgr = sim.get_object_template_manager()
                        templates = template_mgr.get_template_handles("")
                        print(f"\n  Object Templates ({len(templates)}):")
                        for i, template in enumerate(templates[:10], 1):
                            short = template.split("/")[-1].replace(".object_config.json", "")
                            print(f"    {i}. {short}")
                        if len(templates) > 10:
                            print(f"    ... and {len(templates) - 10} more")

                        # Show humanoid position
                        humanoid_pos = scene_builder.get_humanoid_position()
                        if humanoid_pos is not None:
                            print(f"\n  Humanoid Position: [{humanoid_pos[0]:.2f}, {humanoid_pos[1]:.2f}, {humanoid_pos[2]:.2f}]")
                        print()
                    else:
                        # Generate and apply scene
                        print(f"\n[PROCESSING] '{user_input}'")

                        if use_llm:
                            print("  [LLM] Generating scene...")
                            scene_spec = generator.generate_scene(user_input)
                        else:
                            print("  [Demo] Using predefined scene...")
                            scene_spec = get_demo_scene(user_input)

                        if scene_spec:
                            scene_spec = fix_object_handles(scene_spec, sim)
                            scene_spec = fix_articulated_object_names(scene_spec, sim)

                            print("  [Building] Applying changes...")
                            result = scene_builder.build_from_spec(scene_spec)

                            # If it's a query, show results
                            if result is not None:
                                print(f"  [RESULT] {result}")
                            else:
                                # Physics settling for scene modifications
                                print("  [Settling] Physics simulation...")
                                for _ in range(120):
                                    sim.step_physics(1.0 / 60.0)

                                print("  [SUCCESS] Scene updated!")

                                # VISUAL VERIFICATION (if an LLM is available)
                                if use_llm:
                                    verify = input("  Verify with AI vision? (y/n): ").strip().lower()
                                    if verify == 'y':
                                        print("  [VISION] Capturing screenshot...")

                                        # Get current view
                                        if "head_rgb" in obs:
                                            screenshot = obs["head_rgb"]
                                        elif "rgb" in obs:
                                            screenshot = obs["rgb"]
                                        else:
                                            # Find any RGB sensor
                                            screenshot = None
                                            for k in obs.keys():
                                                if "rgb" in k.lower():
                                                    screenshot = obs[k]
                                                    break

                                        if screenshot is not None:
                                            verification = generator.verify_with_vision(
                                                screenshot,
                                                user_input,
                                                scene_spec
                                            )

                                            if verification.get("success"):
                                                print("  [VISION] Scene looks correct!")
                                            elif verification.get("correction"):
                                                print("  [VISION] Issues detected")
                                                fix = input("  Apply suggested fix? (y/n): ").strip().lower()
                                                if fix == 'y':
                                                    print("  [FIXING] Applying correction...")
                                                    correction = verification["correction"]
                                                    correction = fix_object_handles(correction, sim)
                                                    correction = fix_articulated_object_names(correction, sim)
                                                    scene_builder.build_from_spec(correction)

                                                    for _ in range(120):
                                                        sim.step_physics(1.0 / 60.0)
                                                    print("  [FIXED] Correction applied!\n")
                                            else:
                                                print("  [VISION] Could not determine correction\n")
                                        else:
                                            print("  [ERROR] No RGB observation available\n")

                                print()  # Blank line
                        else:
                            print("  [ERROR] Failed to generate scene\n")
                else:
                    print("[CANCELLED]\n")

            # Other controls
            if key == ord('n') or key == ord('N'):
                sim.navmesh_visualization = not sim.navmesh_visualization
            elif key == ord('p') or key == ord('P'):
                pos = kin_humanoid.base_pos
                cam_pos = free_cam._free_xyz
                print(f"[INFO] Humanoid: [{pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f}]")
                print(f"[INFO] Camera: [{cam_pos[0]:.2f}, {cam_pos[1]:.2f}, {cam_pos[2]:.2f}]")
            elif key == ord('m') or key == ord('M'):
                obs = env.reset()

            # ================================================================
            # CHECK IF IN FREE CAMERA MODE (EXACT STRUCTURE FROM ORIGINAL)
            # ================================================================
            if free_cam.is_free_cam_mode:
                # FREE CAMERA MODE - use get_observations_at() API
                # In free camera mode: W/A/S/D/Q/E for movement, I/K/J/L/U/O for rotation
                free_cam_obs = free_cam.update_camera(key_str, sim)
                if free_cam_obs is not None:
                    obs = free_cam_obs
                # Skip humanoid control and physics in free camera mode

            else:
                # NORMAL MODE - control humanoid
                # Movement controls - use multiple 'if' not 'elif' so rotation works independently
                forward_speed = 0.0
                rot_speed = 0.0

                # Forward/backward
                if key == ord('i') or key == ord('I'):
                    forward_speed = LINEAR_SPEED
                if key == ord('k') or key == ord('K'):
                    forward_speed = -LINEAR_SPEED

                # Strafe (combines forward + rotation)
                if key == ord('j') or key == ord('J'):
                    forward_speed = LINEAR_SPEED * 0.5
                    rot_speed = ANGULAR_SPEED * 0.5
                if key == ord('l') or key == ord('L'):
                    forward_speed = LINEAR_SPEED * 0.5
                    rot_speed = -ANGULAR_SPEED * 0.5

                # Pure rotation (no forward movement)
                if key == ord('u') or key == ord('U'):
                    rot_speed = ANGULAR_SPEED
                if key == ord('o') or key == ord('O'):
                    rot_speed = -ANGULAR_SPEED

                # Apply movement
                humanoid_controller.apply_movement(forward_speed, rot_speed, kin_humanoid)

                # Step physics
                sim.step_physics(1.0 / 60.0)

                # Get camera observation if needed
                if camera_mgr.current_camera_idx != 0:
                    camera_obs = camera_mgr.get_camera_observation(
                        camera_mgr.current_camera_idx,
                        kin_humanoid.base_pos
                    )
                    if camera_obs is not None:
                        obs = camera_obs

            # Extract RGB frame
            if "head_rgb" in obs:
                rgb = obs["head_rgb"]
            elif "rgb" in obs:
                rgb = obs["rgb"]
            else:
                # Find any RGB sensor
                rgb = None
                for k in obs.keys():
                    if "rgb" in k.lower() and isinstance(obs[k], np.ndarray):
                        rgb = obs[k]
                        break

            if rgb is not None:
                # Make sure it's contiguous for OpenCV
                rgb = np.ascontiguousarray(rgb)

                # Add status text
                status = f"Speed: {forward_speed:.1f} | Rot: {rot_speed:.1f}"
                cv2.putText(rgb, status, (10, 30),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

                # Display
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                cv2.imshow(window_name, bgr)

    except Exception as e:
        logger.error(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cv2.destroyAllWindows()


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("\n" + "="*80)
    print("HUMANOID + LIVE LLM SCENE MODIFICATION")
    print("="*80)

    # Check for an LLM API key
    use_llm = os.environ.get("ANTHROPIC_API_KEY") is not None
    if use_llm:
        print("\n  [LLM] API key found")
        generator = SceneGenerator()
    else:
        print("\n  [LLM] Demo mode (no API key)")
        generator = None

    # Load config
    config_path = "benchmark/rearrange/play/play.yaml"
    config = habitat.get_config(config_path)

    with habitat.config.read_write(config):
        config.habitat.environment.max_episode_steps = 0

        # Set sensor resolution to 1024x1024 for better quality
        for agent_config in config.habitat.simulator.agents.values():
            for sensor_name, sensor_config in agent_config.sim_sensors.items():
                if "rgb" in sensor_name.lower():
                    sensor_config.height = 1024
                    sensor_config.width = 1024

    # Create environment
    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        # Initialize scene builder
        scene_builder = HabitatSceneBuilder(sim)

        # Start visualization with live LLM modification
        humanoid_visualization_phase(env, sim, scene_builder, generator, use_llm)

    print("\n[EXIT] Done!")


if __name__ == "__main__":
    main()
