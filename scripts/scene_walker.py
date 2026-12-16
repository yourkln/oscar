#!/usr/bin/env python3
"""
Build a scene from a prompt, then walk the humanoid through it.

Combines the scene builder with the full humanoid controller: gait-driven
walking, free and multi-camera views, joint-level gestures and object
interaction.

Usage:
    python scripts/scene_walker.py
    python scripts/scene_walker.py --scene-prompt "Put three cans on the table"

Run from a directory that holds the Habitat ``data/`` folder (scenes,
humanoid assets), such as the partnr-planner checkout from docs/07_setup.md.
"""

import argparse
import os
import sys
import time
import pickle as pkl
import json
from typing import Optional, Dict, Any, List

import cv2
import magnum as mn
import numpy as np
from omegaconf import DictConfig

import habitat
from habitat.articulated_agent_controllers import HumanoidRearrangeController
from habitat.config.default import get_agent_config
from habitat.config.default_structured_configs import ThirdRGBSensorConfig
from habitat.core.logging import logger
from habitat.tasks.rearrange.utils import euler_to_quat
from habitat.utils.visualizations.utils import observations_to_image, overlay_frame
import habitat.articulated_agents.humanoids.kinematic_humanoid as kinematic_humanoid
import habitat_sim

# Import scene builder classes
from oscar.scene_builder import HabitatSceneBuilder
try:
    from oscar.scene_generator import SceneGenerator
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False
    print("LLM client not available. Install: pip install anthropic")


# ============================================================================
# CONFIGURATION
# ============================================================================

DEFAULT_CFG = "benchmark/rearrange/play/play.yaml"
WINDOW_NAME = "Humanoid Scene Walker"

HUMANOID_NAME = "female_2"
HUMANOID_URDF = f"data/humanoids/humanoid_data/{HUMANOID_NAME}/{HUMANOID_NAME}.urdf"
MOTION_DATA_PATH = f"data/humanoids/humanoid_data/{HUMANOID_NAME}/{HUMANOID_NAME}_motion_data_smplx.pkl"

if not os.path.exists(HUMANOID_URDF):
    HUMANOID_NAME = "female_0"
    HUMANOID_URDF = f"data/hab3_bench_assets/humanoids/{HUMANOID_NAME}/{HUMANOID_NAME}.urdf"
    MOTION_DATA_PATH = f"data/hab3_bench_assets/humanoids/{HUMANOID_NAME}/{HUMANOID_NAME}_motion_data_smplx.pkl"

# Movement parameters for SMOOTH walking
LINEAR_SPEED = 1.2   # meters per second
ANGULAR_SPEED = 3.0  # radians per second
CTRL_FREQ = 60.0     # Physics step rate
PICK_RADIUS = 3.0
THROW_FORCE = 5.0


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def flat_to_matrix(flat: np.ndarray) -> mn.Matrix4:
    """Convert flat array to 4x4 matrix."""
    rows = [mn.Vector4(flat[i * 4 : (i + 1) * 4]) for i in range(4)]
    return mn.Matrix4(*rows)


def key_to_char(key_code: int) -> Optional[str]:
    """Convert OpenCV key code to character."""
    if key_code < 0:
        return None
    if key_code == 27:
        return "escape"
    if key_code == 32:
        return "space"
    key_code &= 0xFF
    if 32 <= key_code <= 126:
        return chr(key_code).lower()
    return None


# ============================================================================
# FREE CAMERA SYSTEM
# ============================================================================

class FreeCamHelper:
    """Free camera - fly through scene."""

    def __init__(self):
        self._is_free_cam_mode = False
        self._free_rpy = np.zeros(3)
        self._free_xyz = np.zeros(3)

    @property
    def is_free_cam_mode(self):
        return self._is_free_cam_mode

    def toggle_mode(self):
        self._is_free_cam_mode = not self._is_free_cam_mode
        if self._is_free_cam_mode:
            print("FREE CAMERA - W/S/A/D/Q/E to move, IJKL to rotate, Z to exit")
        else:
            print("FOLLOW HUMANOID MODE")
            self._free_rpy = np.zeros(3)
            self._free_xyz = np.zeros(3)

    def update_camera(self, key: Optional[str], sim):
        if not self._is_free_cam_mode:
            return None

        offset_rpy = np.zeros(3)
        if key == "i": offset_rpy[2] += 1
        elif key == "k": offset_rpy[2] -= 1
        elif key == "j": offset_rpy[0] += 1
        elif key == "l": offset_rpy[0] -= 1

        offset_xyz = np.zeros(3)
        if key == "q": offset_xyz[1] += 1
        elif key == "e": offset_xyz[1] -= 1
        elif key == "w": offset_xyz[2] += 1
        elif key == "s": offset_xyz[2] -= 1
        elif key == "a": offset_xyz[0] += 1
        elif key == "d": offset_xyz[0] -= 1
        elif key == "b":
            self._free_rpy = np.zeros(3)
            self._free_xyz = np.zeros(3)
            print("Camera reset")

        offset_rpy *= 0.1
        offset_xyz *= 0.1
        self._free_rpy += offset_rpy
        self._free_xyz += offset_xyz

        quat = euler_to_quat(self._free_rpy)
        quat_list = list(quat.vector) + [quat.scalar]

        obs = sim.get_observations_at(
            position=mn.Vector3(*self._free_xyz),
            rotation=quat_list,
            keep_agent_at_new_pose=False
        )
        return obs


# ============================================================================
# CAMERA MANAGER
# ============================================================================

class CameraManager:
    """Manages multiple camera viewpoints."""

    def __init__(self, sim):
        self.sim = sim
        self.camera_configs = []
        self.current_camera_idx = 0
        self.camera_names = []

    def add_camera(self, name: str, position: mn.Vector3, look_at: mn.Vector3):
        self.camera_names.append(name)
        self.camera_configs.append({
            'name': name,
            'position': position,
            'look_at': look_at
        })

    def setup_corner_cameras(self, scene_bounds: tuple = None):
        if scene_bounds is None:
            bounds_min = mn.Vector3(-10, 0, -10)
            bounds_max = mn.Vector3(10, 5, 10)
        else:
            bounds_min, bounds_max = scene_bounds

        center = (bounds_min + bounds_max) * 0.5
        height = center.y + 3.0

        # Overhead camera
        overhead_pos = mn.Vector3(center.x, height + 5.0, center.z)
        self.add_camera("Overhead", overhead_pos, center)

        # Corner cameras
        corners = [
            (mn.Vector3(bounds_min.x, height, bounds_min.z), "Corner SW"),
            (mn.Vector3(bounds_max.x, height, bounds_min.z), "Corner SE"),
            (mn.Vector3(bounds_max.x, height, bounds_max.z), "Corner NE"),
            (mn.Vector3(bounds_min.x, height, bounds_max.z), "Corner NW"),
        ]
        for pos, name in corners:
            self.add_camera(name, pos, center)

        print(f"Setup {len(self.camera_configs)} cameras")

    def cycle_camera(self):
        self.current_camera_idx = (self.current_camera_idx + 1) % max(1, len(self.camera_configs))
        if self.camera_configs:
            print(f"Camera: {self.camera_configs[self.current_camera_idx]['name']}")

    def get_current_camera_name(self) -> str:
        if self.current_camera_idx == 0 or not self.camera_configs:
            return "Follow Cam"
        return self.camera_configs[self.current_camera_idx]['name']

    def get_camera_observation(self, camera_idx: int, humanoid_pos: mn.Vector3):
        if camera_idx == 0 or camera_idx >= len(self.camera_configs):
            return None

        cam = self.camera_configs[camera_idx]
        look_at_matrix = mn.Matrix4.look_at(
            cam['position'],
            cam['look_at'],
            mn.Vector3(0, 1, 0)
        )
        rotation_quat = mn.Quaternion.from_matrix(look_at_matrix.rotation())
        rotation_list = list(rotation_quat.vector) + [rotation_quat.scalar]

        obs = self.sim.get_observations_at(
            position=cam['position'],
            rotation=rotation_list,
            keep_agent_at_new_pose=False
        )
        return obs


# ============================================================================
# JOINT CONTROLLER FOR GESTURES
# ============================================================================

class JointController:
    """Control individual humanoid joints for gestures."""

    JOINT_NAMES = {
        "left_shoulder": 16, "right_shoulder": 17,
        "left_elbow": 18, "right_elbow": 19,
        "left_wrist": 20, "right_wrist": 21,
    }

    def __init__(self, humanoid_controller):
        self.controller = humanoid_controller
        self.modified_joints = None

    def get_current_joints(self):
        pose = self.controller.get_pose()
        return list(pose[:-32])

    def set_joint_rotation(self, joint_name: str, quaternion: tuple):
        if joint_name not in self.JOINT_NAMES:
            print(f"Unknown joint: {joint_name}")
            return False

        joint_idx = self.JOINT_NAMES[joint_name]
        joints = self.get_current_joints()
        start_idx = joint_idx * 4
        joints[start_idx:start_idx+4] = quaternion
        self.modified_joints = joints
        return True

    def raise_left_arm(self, angle_degrees: float = 90):
        angle_rad = np.radians(angle_degrees)
        quat = self._axis_angle_to_quat(mn.Vector3(0, 0, 1), angle_rad)
        self.set_joint_rotation("left_shoulder", quat)
        print(f"Raising left arm to {angle_degrees}°")

    def raise_right_arm(self, angle_degrees: float = 90):
        angle_rad = np.radians(angle_degrees)
        quat = self._axis_angle_to_quat(mn.Vector3(0, 0, 1), -angle_rad)
        self.set_joint_rotation("right_shoulder", quat)
        print(f"Raising right arm to {angle_degrees}°")

    def raise_both_arms(self, angle_degrees: float = 90):
        self.raise_left_arm(angle_degrees)
        self.raise_right_arm(angle_degrees)

    def wave_hand(self):
        self.raise_right_arm(120)
        print("Waving!")

    def reset_arms(self):
        identity = (0, 0, 0, 1)
        self.set_joint_rotation("left_shoulder", identity)
        self.set_joint_rotation("right_shoulder", identity)
        self.set_joint_rotation("left_elbow", identity)
        self.set_joint_rotation("right_elbow", identity)
        print("Arms reset")

    def apply_to_humanoid(self, humanoid):
        if self.modified_joints is None:
            return

        pose = self.controller.get_pose()
        humanoid.set_joint_transform(
            self.modified_joints,
            flat_to_matrix(pose[-32:-16]),
            flat_to_matrix(pose[-16:])
        )

    @staticmethod
    def _axis_angle_to_quat(axis: mn.Vector3, angle: float):
        quat = mn.Quaternion.rotation(mn.Rad(angle), axis.normalized())
        return (quat.vector.x, quat.vector.y, quat.vector.z, quat.scalar)


# ============================================================================
# SMOOTH HUMANOID CONTROLLER
# ============================================================================

class SmoothHumanoidController(HumanoidRearrangeController):
    """
    Humanoid controller with smooth walking motion.
    Uses translate_and_rotate_with_gait for natural movement.
    """

    def __init__(self, walk_pose_path: str):
        super().__init__(walk_pose_path)

        with open(walk_pose_path, "rb") as f:
            data = pkl.load(f)

        self.standing_pose = data.get("stop_pose", None)
        self.held_object_id = None
        self.held_object = None

    def apply_smooth_movement(self, forward_speed: float, rot_speed: float, humanoid):
        """
        Apply smooth walking motion.

        Args:
            forward_speed: Linear speed in m/s
            rot_speed: Angular speed in rad/s
            humanoid: The kinematic humanoid instance
        """
        if abs(forward_speed) < 0.001 and abs(rot_speed) < 0.001:
            # Standing still
            self.calculate_stop_pose()
        else:
            # Moving - convert speeds to per-step deltas
            meters_per_step = forward_speed / CTRL_FREQ
            radians_per_step = rot_speed / CTRL_FREQ
            self.translate_and_rotate_with_gait(meters_per_step, radians_per_step)

        # Get computed pose and apply to humanoid
        new_pose = self.get_pose()
        humanoid.set_joint_transform(
            new_pose[:-32],
            flat_to_matrix(new_pose[-32:-16]),
            flat_to_matrix(new_pose[-16:]),
        )

    def pick_object(self, sim, humanoid):
        """Pick nearest object within radius."""
        humanoid_pos = humanoid.base_pos
        rom = sim.get_rigid_object_manager()

        nearest_obj = None
        nearest_dist = PICK_RADIUS

        for obj_id in sim.scene_obj_ids:
            obj = rom.get_object_by_id(obj_id)
            obj_pos = obj.translation
            dist = (mn.Vector3(obj_pos[0], humanoid_pos[1], obj_pos[2]) - humanoid_pos).length()

            if dist < nearest_dist:
                nearest_dist = dist
                nearest_obj = (obj_id, obj_pos, obj)

        if nearest_obj is None:
            print(f"No objects within {PICK_RADIUS}m")
            return False

        obj_id, obj_pos, obj = nearest_obj
        print(f"Picking object at {nearest_dist:.2f}m")

        # Reach toward object
        reach_target = obj_pos + mn.Vector3(0, 0.1, 0)
        self.calculate_reach_pose(reach_target, index_hand=1)
        new_pose = self.get_pose()

        humanoid.set_joint_transform(
            new_pose[:-32],
            flat_to_matrix(new_pose[-32:-16]),
            flat_to_matrix(new_pose[-16:]),
        )

        # Grasp object
        grasp_mgr = sim.agents_mgr[0].grasp_mgrs[0]
        grasp_mgr.snap_to_obj(obj_id)

        self.held_object_id = obj_id
        self.held_object = obj
        print("Picked")
        return True

    def throw_object(self, sim, humanoid):
        """Throw held object forward."""
        if self.held_object_id is None:
            print("Nothing to throw")
            return

        # Get forward direction
        forward_vec = self.obj_transform_base.transform_vector(mn.Vector3(1, 0, 0))
        throw_vel = forward_vec.normalized() * THROW_FORCE + mn.Vector3(0, 2, 0)

        # Release object
        grasp_mgr = sim.agents_mgr[0].grasp_mgrs[0]
        grasp_mgr.desnap()

        if self.held_object is not None:
            self.held_object.linear_velocity = throw_vel
            self.held_object.angular_velocity = mn.Vector3(np.random.randn(3) * 2)

        print(f"Threw at {throw_vel.length():.1f} m/s")
        self.held_object_id = None
        self.held_object = None


# ============================================================================
# SCENE BUILDER WITH LLM
# ============================================================================

def build_example_scene(sim):
    """Build an example scene with objects."""
    builder = HabitatSceneBuilder(sim)

    print("\n" + "="*80)
    print("Building example scene...")
    print("="*80)

    # Create a simple scene with objects
    scene_spec = {
        "objects": [
            {
                "handle": "002_master_chef_can",
                "position": [1.0, 1.0, 2.0],
                "rotation": [0, 0, 0, 1],
            },
            {
                "handle": "003_cracker_box",
                "position": [1.5, 1.0, 2.0],
                "rotation": [0, 0, 0, 1],
            },
            {
                "handle": "004_sugar_box",
                "position": [2.0, 1.0, 2.0],
                "rotation": [0, 0, 0, 1],
            },
        ],
        "articulated_objects": []
    }

    builder.build_from_spec(scene_spec)
    print("Scene built successfully!\n")
    return builder


def build_scene_from_prompt(sim, prompt: str):
    """Build scene from natural language using the LLM."""
    if not LLM_AVAILABLE:
        print("LLM client not available. Using example scene instead.")
        return build_example_scene(sim)

    try:
        generator = SceneGenerator()
        print(f"\nQuerying LLM: '{prompt}'")
        scene_spec = generator.generate_scene(prompt)

        if scene_spec:
            builder = HabitatSceneBuilder(sim)
            builder.build_from_spec(scene_spec)
            print("Scene built from LLM!\n")
            return builder
        else:
            print("LLM failed. Using example scene instead.")
            return build_example_scene(sim)
    except Exception as e:
        print(f"LLM error: {e}. Using example scene instead.")
        return build_example_scene(sim)


# ============================================================================
# RENDERING
# ============================================================================

class Renderer:
    """Simple OpenCV renderer."""

    def __init__(self, window_name: str, width: int, height: int, enabled: bool):
        self.enabled = enabled
        self.window_name = window_name
        if enabled:
            cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(self.window_name, width, height)

    def show(self, rgb_frame: np.ndarray):
        if not self.enabled:
            return
        bgr = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2BGR)
        cv2.imshow(self.window_name, bgr)

    def read_key(self) -> Optional[str]:
        if not self.enabled:
            return None
        key = cv2.waitKeyEx(1)
        return key_to_char(key)

    def close(self):
        if self.enabled:
            cv2.destroyWindow(self.window_name)


# ============================================================================
# CONFIG
# ============================================================================

def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-render", action="store_true", default=False,
                        help="Run without visualization")
    parser.add_argument("--cfg", type=str, default=DEFAULT_CFG,
                        help="Path to config file")
    parser.add_argument("--scene-prompt", type=str, default=None,
                        help="Natural language prompt to build scene (requires ANTHROPIC_API_KEY)")
    parser.add_argument("--play-cam-res", type=int, default=512,
                        help="Camera resolution")
    return parser.parse_args()


def prepare_config(args):
    """Prepare Habitat configuration."""
    config = habitat.get_config(args.cfg)

    with habitat.config.read_write(config):
        env_config = config.habitat.environment
        sim_config = config.habitat.simulator
        task_config = config.habitat.task

        env_config.max_episode_steps = 0
        sim_config.debug_render = True

        agent_config = get_agent_config(sim_config=sim_config)
        agent_config.sim_sensors.update({
            "third_rgb_sensor": ThirdRGBSensorConfig(
                height=args.play_cam_res,
                width=args.play_cam_res
            )
        })

        if "pddl_success" in task_config.measurements:
            task_config.measurements.pddl_success.must_call_stop = False
        if "force_terminate" in task_config.measurements:
            task_config.measurements.force_terminate.max_accum_force = -1.0
            task_config.measurements.force_terminate.max_instant_force = -1.0

    return config


def configure_humanoid(sim, walk_pose_path: str):
    """
    Configure humanoid with smooth motion calibration.
    This is the KEY to smooth walking!
    """
    humanoid_cfg = DictConfig({
        "articulated_agent_urdf": HUMANOID_URDF,
        "motion_data_path": walk_pose_path,
        "auto_update_sensor_transform": True,
    })

    kin_humanoid = kinematic_humanoid.KinematicHumanoid(humanoid_cfg, sim)
    kin_humanoid.reconfigure()
    kin_humanoid.update()

    # Position humanoid on navmesh
    if sim.pathfinder.is_loaded:
        base_pos = sim.pathfinder.get_random_navigable_point()
    else:
        base_pos = mn.Vector3(0.0, 0.0, 0.0)

    kin_humanoid.base_pos = base_pos

    # Create controller
    controller = SmoothHumanoidController(walk_pose_path)

    # ===== CRITICAL FOR SMOOTH MOTION =====
    # Calibrate motion speed to physics rate
    controller.set_framerate_for_linspeed(
        lin_speed=LINEAR_SPEED,
        ang_speed=ANGULAR_SPEED,
        ctrl_freq=CTRL_FREQ
    )
    print(f"Smooth motion calibrated: {LINEAR_SPEED}m/s @ {CTRL_FREQ}Hz")
    # ======================================

    controller.reset(kin_humanoid.base_transformation)

    return kin_humanoid, controller


# ============================================================================
# MAIN
# ============================================================================

def main():
    if not os.path.exists(HUMANOID_URDF):
        print(f"Humanoid not found: {HUMANOID_URDF}")
        sys.exit(1)

    args = parse_args()
    config = prepare_config(args)

    renderer = Renderer(
        WINDOW_NAME,
        width=1280,
        height=720,
        enabled=not args.no_render,
    )

    print("\n" + "="*80)
    print("HUMANOID SCENE WALKER - Full Featured + LLM")
    print("="*80)
    print(f"\n  Speed: {LINEAR_SPEED} m/s | Physics: {CTRL_FREQ} Hz")
    print("\n  === HUMANOID MOVEMENT ===")
    print("  I/K     : Walk forward/backward")
    print("  J/L     : Strafe left/right")
    print("  U/O     : Rotate left/right")
    print("\n  === OBJECT INTERACTION ===")
    print("  SPACE   : Pick nearest object")
    print("  T       : Throw object")
    print("\n  === CAMERA CONTROLS ===")
    print("  Z       : Toggle FREE CAMERA (fly anywhere)")
    print("  C       : Cycle camera views")
    print("  B       : Reset camera (in free cam)")
    print("\n  === GESTURES (Number Keys) ===")
    print("  1       : Raise left arm")
    print("  2       : Raise right arm")
    print("  3       : Raise both arms")
    print("  4       : Wave hand")
    print("  0       : Reset arms")
    print("\n  M : Reset | P : Position | ESC : Quit")
    print("\n" + "="*80 + "\n")

    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        # Build scene (from LLM or example)
        if args.scene_prompt:
            scene_builder = build_scene_from_prompt(sim, args.scene_prompt)
        else:
            scene_builder = build_example_scene(sim)

        # Initialize humanoid with smooth motion
        try:
            kin_humanoid, humanoid_controller = configure_humanoid(sim, MOTION_DATA_PATH)
            logger.info("Humanoid initialized with smooth motion")

            # Initialize joint controller for gestures
            joint_ctrl = JointController(humanoid_controller)
            logger.info("Joint controller initialized")
        except Exception as e:
            logger.error(f"Failed to initialize humanoid: {e}")
            import traceback
            traceback.print_exc()
            return

        if sim.pathfinder.is_loaded:
            logger.info("NavMesh loaded")

        # Setup camera systems
        camera_mgr = CameraManager(sim)
        if sim.pathfinder.is_loaded:
            bounds = sim.pathfinder.get_bounds()
        else:
            bounds = None
        camera_mgr.setup_corner_cameras(bounds)

        free_cam = FreeCamHelper()
        logger.info("Camera systems initialized")

        # Main loop
        frame_idx = 0
        target_fps = 60.0
        prev_time = time.time()

        while True:
            key = renderer.read_key()

            if key == "escape":
                logger.info("Exiting")
                break

            if key == "m":
                obs = env.reset()
                continue

            if key == "p":
                pos = kin_humanoid.base_pos
                cam_pos = free_cam._free_xyz
                print(f"Humanoid: [{pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f}]")
                print(f"Camera: [{cam_pos[0]:.2f}, {cam_pos[1]:.2f}, {cam_pos[2]:.2f}]")

            # Camera controls
            if key == "z":
                free_cam.toggle_mode()
            if key == "c" and not free_cam.is_free_cam_mode:
                camera_mgr.cycle_camera()

            # Gesture controls
            if key == "1":
                joint_ctrl.raise_left_arm(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
                sim.step_physics(1.0 / 60.0)
            elif key == "2":
                joint_ctrl.raise_right_arm(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
                sim.step_physics(1.0 / 60.0)
            elif key == "3":
                joint_ctrl.raise_both_arms(90)
                joint_ctrl.apply_to_humanoid(kin_humanoid)
                sim.step_physics(1.0 / 60.0)
            elif key == "4":
                joint_ctrl.wave_hand()
                joint_ctrl.apply_to_humanoid(kin_humanoid)
                sim.step_physics(1.0 / 60.0)
            elif key == "0":
                joint_ctrl.reset_arms()
                joint_ctrl.apply_to_humanoid(kin_humanoid)
                sim.step_physics(1.0 / 60.0)

            # Check if in free camera mode
            if free_cam.is_free_cam_mode:
                # Free camera mode - update camera, skip humanoid control
                free_cam_obs = free_cam.update_camera(key, sim)
                if free_cam_obs is not None:
                    obs_dict = free_cam_obs
                else:
                    obs_dict = env._sim.get_sensor_observations()
            else:
                # Normal mode - control humanoid
                # Object interaction
                if key == "space":
                    humanoid_controller.pick_object(sim, kin_humanoid)
                if key == "t":
                    humanoid_controller.throw_object(sim, kin_humanoid)

                # Movement speeds
                forward_speed = 0.0  # m/s
                rot_speed = 0.0      # rad/s

                # Read keyboard input
                if key == "i":
                    forward_speed = LINEAR_SPEED
                if key == "k":
                    forward_speed = -LINEAR_SPEED
                if key == "j":
                    forward_speed = LINEAR_SPEED * 0.5
                    rot_speed = ANGULAR_SPEED * 0.5
                if key == "l":
                    forward_speed = LINEAR_SPEED * 0.5
                    rot_speed = -ANGULAR_SPEED * 0.5
                if key == "u":
                    rot_speed = ANGULAR_SPEED
                if key == "o":
                    rot_speed = -ANGULAR_SPEED

                # Apply smooth movement
                humanoid_controller.apply_smooth_movement(forward_speed, rot_speed, kin_humanoid)

                # Step physics
                sim.step_physics(1.0 / 60.0)

                # Get observation from camera system
                if camera_mgr.current_camera_idx != 0:
                    camera_obs = camera_mgr.get_camera_observation(
                        camera_mgr.current_camera_idx,
                        kin_humanoid.base_pos
                    )
                    if camera_obs is not None:
                        obs_dict = camera_obs
                    else:
                        obs_dict = env._sim.get_sensor_observations()
                else:
                    obs_dict = env._sim.get_sensor_observations()

            # Filter to only visual sensors for rendering
            visual_obs = {}
            if "third_rgb" in obs_dict:
                visual_obs["third_rgb"] = obs_dict["third_rgb"]
            elif "rgb" in obs_dict:
                visual_obs["rgb"] = obs_dict["rgb"]

            # Display info
            info = {}
            hp = kin_humanoid.base_pos
            info["Position"] = f"[{hp[0]:.2f}, {hp[1]:.2f}, {hp[2]:.2f}]"
            info["Holding"] = "Yes" if humanoid_controller.held_object_id else "No"
            info["Speed"] = f"{LINEAR_SPEED}m/s"
            info["Frame"] = frame_idx

            # Camera mode info
            if free_cam.is_free_cam_mode:
                cam_pos = free_cam._free_xyz
                info["Mode"] = "FREE CAMERA"
                info["Cam Pos"] = f"[{cam_pos[0]:.2f}, {cam_pos[1]:.2f}, {cam_pos[2]:.2f}]"
            else:
                info["Mode"] = "Follow Humanoid"
                info["Camera"] = camera_mgr.get_current_camera_name()

            # Render
            if visual_obs:
                draw = observations_to_image(visual_obs, info)
                draw = overlay_frame(draw, info)
                renderer.show(draw)
            else:
                # Fallback - just show RGB if available
                if "third_rgb" in obs_dict:
                    renderer.show(obs_dict["third_rgb"])

            frame_idx += 1

            # Frame timing
            curr_time = time.time()
            dt = curr_time - prev_time
            delay = max(1.0 / target_fps - dt, 0.0)
            time.sleep(delay)
            prev_time = curr_time

    renderer.close()
    logger.info("Done")


if __name__ == "__main__":
    main()
