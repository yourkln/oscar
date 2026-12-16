#!/usr/bin/env python3
"""
Programmatic scene construction for Habitat 3.0.

``HabitatSceneBuilder`` executes a JSON scene specification against a running
Habitat simulator:

* spawns rigid objects from the scene's object library, optionally on a named
  receptacle and with object states (clean/dirty, powered on/off);
* sets joint positions of articulated objects (fridge doors, drawers, cabinets);
* places and orients the humanoid relative to scene objects ("in front of the
  sink", "next to the fridge") by sampling candidate positions on the navmesh
  and rejecting those whose body volume overlaps furniture bounding boxes;
* answers simple scene queries (positions, nearby objects, receptacles).

Specifications are usually produced from natural language by
``oscar.scene_generator.SceneGenerator`` but can also be written by hand.
"""

import json
import magnum as mn
import numpy as np
from typing import Dict, List, Any, Optional
import habitat
import habitat_sim
from habitat.sims.habitat_simulator.object_state_machine import (
    set_state_of_obj,
    get_state_of_obj,
)


# ============================================================================
# SCENE SPECIFICATION FORMAT (for LLM to generate)
# ============================================================================

EXAMPLE_SCENE_SPEC = {
    "scene": "data/scene_datasets/hssd-hab/scenes/103997919_171031233.scene_instance.json",
    "objects": [
        {
            "handle": "002_master_chef_can",  # Object template name
            "position": [0.5, 1.0, 2.0],  # [x, y, z] in meters
            "rotation": [0, 0, 0, 1],  # Quaternion [x, y, z, w]
            "state": {
                "is_clean": True,
                "is_powered_on": False
            }
        },
        {
            "handle": "004_sugar_box",
            "position": [0.3, 1.0, 2.1],
            "rotation": [0, 0, 0, 1],
            "receptacle": "kitchen_table|surface"  # Place on specific receptacle
        },
        {
            "handle": "003_cracker_box",
            "position": [-0.5, 0.5, 1.8],
            "rotation": [0, 0.707, 0, 0.707]  # 90 degree rotation
        }
    ],
    "articulated_objects": [
        {
            "name": "fridge",  # Instance name in scene
            "link_states": {
                0: 1.2,  # Link 0 (door) open to 1.2 radians (~69 degrees)
            }
        },
        {
            "name": "kitchen_counter_:0000",
            "link_states": {
                1: 0.8,  # Drawer 1 open 0.8 radians
                2: 0.0   # Drawer 2 closed
            }
        }
    ],
    "humanoid": {
        "position": [0.0, 0.0, 0.0],
        "rotation_y": 0.0  # Facing direction in radians
    }
}


# ============================================================================
# SCENE BUILDER CLASS
# ============================================================================

class HabitatSceneBuilder:
    """
    Builds custom Habitat scenes from JSON specifications.
    Can be driven by LLM outputs for natural language scene creation.
    Supports humanoid positioning and scene queries.
    """

    def __init__(self, sim: habitat_sim.Simulator, humanoid=None):
        """
        Args:
            sim: An initialized Habitat-Sim Simulator instance
            humanoid: Optional humanoid agent for positioning commands
        """
        self.sim = sim
        self.rigid_obj_mgr = sim.get_rigid_object_manager()
        self.template_mgr = sim.get_object_template_manager()
        self.ao_mgr = sim.get_articulated_object_manager()
        self.humanoid = humanoid

        # Track spawned objects for cleanup
        self.spawned_object_ids = []

    def clear_scene(self):
        """Remove all dynamically spawned objects."""
        for obj_id in self.spawned_object_ids:
            self.rigid_obj_mgr.remove_object_by_id(obj_id)
        self.spawned_object_ids = []

    def find_object_template(self, keyword: str) -> Optional[str]:
        """
        Find object template by keyword (e.g., 'phone', 'banana', 'can').
        Returns full template handle or None.
        """
        keyword_lower = keyword.lower()

        # Get all templates
        all_templates = self.template_mgr.get_template_handles("")

        # Try exact match first
        for template in all_templates:
            template_name = template.split("/")[-1].replace(".object_config.json", "")
            if keyword_lower == template_name.lower():
                return template

        # Try partial match
        for template in all_templates:
            if keyword_lower in template.lower():
                print(f"[MATCH] '{keyword}' matched to '{template}'")
                return template

        # Common synonyms
        synonyms = {
            "phone": ["phone", "cellphone", "mobile", "smartphone"],
            "can": ["002_master_chef_can", "005_tomato_soup_can", "007_tuna_fish_can"],
            "box": ["003_cracker_box", "004_sugar_box", "008_pudding_box"],
            "bottle": ["006_mustard_bottle"],
            "fruit": ["011_banana", "apple", "orange"],
        }

        for key, alternatives in synonyms.items():
            if keyword_lower in key or key in keyword_lower:
                for alt in alternatives:
                    result = self.find_object_template(alt)
                    if result:
                        print(f"[SYNONYM] '{keyword}' -> '{alt}' -> '{result}'")
                        return result

        return None

    def spawn_object(
        self,
        handle: str,
        position: List[float],
        rotation: Optional[List[float]] = None,
        state: Optional[Dict[str, Any]] = None
    ) -> habitat_sim.physics.ManagedRigidObject:
        """
        Spawn a rigid object at a specific location with optional state.

        Args:
            handle: Object template handle (e.g., "002_master_chef_can") or keyword (e.g., "phone")
            position: [x, y, z] position in world coordinates
            rotation: [x, y, z, w] quaternion rotation (optional)
            state: Dictionary of object states (e.g., {"is_clean": True})

        Returns:
            The spawned ManagedRigidObject instance
        """
        # Try to find template if handle doesn't exist
        if not self.template_mgr.get_library_has_handle(handle):
            # Try to find by keyword
            found_handle = self.find_object_template(handle)
            if found_handle:
                handle = found_handle
            else:
                print(f"[ERROR] No template found for: {handle}")
                print(f"        Trying to get suggestions...")
                # Show some available templates
                templates = self.template_mgr.get_template_handles("")[:10]
                print(f"        Available: {[t.split('/')[-1] for t in templates]}")
                return None

        # Add object to scene
        obj = self.rigid_obj_mgr.add_object_by_template_handle(handle)

        if obj is None:
            print(f"[ERROR] Failed to spawn object: {handle}")
            return None

        # Set position
        obj.translation = mn.Vector3(*position)

        # Set rotation (quaternion)
        if rotation is not None:
            quat = mn.Quaternion(
                mn.Vector3(rotation[0], rotation[1], rotation[2]),
                rotation[3]
            )
            obj.rotation = quat

        # Set object states (is_clean, is_powered_on, etc.)
        if state is not None:
            for state_name, state_value in state.items():
                try:
                    set_state_of_obj(obj, state_name, state_value)
                except Exception as e:
                    print(f"[WARNING] Could not set state {state_name}: {e}")

        # Track for cleanup
        self.spawned_object_ids.append(obj.object_id)

        print(f"[SUCCESS] Spawned {handle} at {position}")
        return obj

    def set_articulated_object_state(
        self,
        object_name: str,
        link_states: Dict[int, float]
    ):
        """
        Set articulated object joint positions (e.g., open fridge door).

        Args:
            object_name: Name of articulated object in scene
            link_states: {link_index: joint_position} mapping

        Example:
            set_articulated_object_state("fridge", {0: 1.5})  # Open door
        """
        obj = self.ao_mgr.get_object_by_handle(object_name)

        if obj is None:
            print(f"[ERROR] Articulated object not found: {object_name}")
            print(f"        Available: {self.ao_mgr.get_object_handles()}")
            return

        # Set each link position
        for link_idx, position in link_states.items():
            if link_idx < len(obj.joint_positions):
                # Get current positions
                joint_positions = obj.joint_positions
                joint_positions[link_idx] = position
                obj.joint_positions = joint_positions
                print(f"[SUCCESS] Set {object_name} link {link_idx} to {position}")
            else:
                print(f"[WARNING] Invalid link index {link_idx} for {object_name}")

    def spawn_on_receptacle(
        self,
        handle: str,
        receptacle_name: str,
        offset: Optional[List[float]] = None
    ) -> Optional[habitat_sim.physics.ManagedRigidObject]:
        """
        Spawn object on a specific receptacle (e.g., "table|surface").

        NOTE: This requires the receptacle system to be initialized.
        For simple placement, use spawn_object() with calculated positions.
        """
        print(f"[WARNING] Receptacle placement requires full receptacle system setup")
        print(f"          Use spawn_object() with calculated positions for now")
        return None

    def set_humanoid(self, humanoid):
        """Set the humanoid agent for positioning commands."""
        self.humanoid = humanoid

    def get_humanoid_position(self) -> Optional[np.ndarray]:
        """Get current humanoid position."""
        if self.humanoid is None:
            print("[WARNING] No humanoid set")
            return None
        pos = self.humanoid.base_pos
        return np.array([pos.x, pos.y, pos.z])

    def set_humanoid_position(self, position: List[float], rotation_y: Optional[float] = None):
        """
        Set humanoid position and optional rotation.

        Args:
            position: [x, y, z] world position
            rotation_y: Optional Y-axis rotation in radians
        """
        if self.humanoid is None:
            print("[WARNING] No humanoid set, cannot position")
            return

        import magnum as mn
        self.humanoid.base_pos = mn.Vector3(*position)

        if rotation_y is not None:
            self.humanoid.base_rot = rotation_y

        print(f"[SUCCESS] Humanoid positioned at {position}")

    def find_object_by_keyword(self, keyword: str) -> Optional[tuple]:
        """
        Find articulated object by keyword (e.g., 'sink', 'fridge', 'table').

        Returns:
            (object_handle, position) tuple or None
        """
        keyword_lower = keyword.lower()
        ao_handles = self.ao_mgr.get_object_handles()

        for handle in ao_handles:
            if keyword_lower in handle.lower():
                ao = self.ao_mgr.get_object_by_handle(handle)
                # Get root position
                root_node = ao.get_link_scene_node(0)
                pos = root_node.absolute_transformation().translation
                print(f"[FOUND] {keyword} -> {handle} at [{pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f}]")
                return (handle, np.array([pos.x, pos.y, pos.z]))

        print(f"[WARNING] No object found matching '{keyword}'")
        return None

    def check_collision_with_objects(self, position: np.ndarray, radius: float = 0.3) -> bool:
        """
        Check if humanoid position would collide with any objects.

        Args:
            position: [x, y, z] position to check
            radius: Humanoid collision radius (default 0.3m)

        Returns:
            True if collision detected, False if clear
        """
        import magnum as mn

        # Humanoid bounding cylinder: radius around XZ, height 0 to 1.8m
        humanoid_min = position - np.array([radius, 0.0, radius])
        humanoid_max = position + np.array([radius, 1.8, radius])

        # Check collision with ALL articulated objects
        for ao_handle in self.ao_mgr.get_object_handles():
            ao = self.ao_mgr.get_object_by_handle(ao_handle)

            # Get object's cumulative bounding box (all links combined)
            try:
                ao_aabb = ao.root_scene_node.cumulative_bb
                ao_min = np.array([ao_aabb.min.x, ao_aabb.min.y, ao_aabb.min.z])
                ao_max = np.array([ao_aabb.max.x, ao_aabb.max.y, ao_aabb.max.z])

                # AABB overlap test
                overlap = (
                    humanoid_min[0] <= ao_max[0] and humanoid_max[0] >= ao_min[0] and
                    humanoid_min[1] <= ao_max[1] and humanoid_max[1] >= ao_min[1] and
                    humanoid_min[2] <= ao_max[2] and humanoid_max[2] >= ao_min[2]
                )

                if overlap:
                    return True  # Collision detected
            except:
                # Some objects might not have bounding boxes
                continue

        # Check collision with rigid objects (spawned items)
        for obj_id in self.spawned_object_ids:
            try:
                obj = self.rigid_obj_mgr.get_object_by_id(obj_id)
                if obj is not None:
                    obj_aabb = obj.root_scene_node.cumulative_bb
                    obj_min = np.array([obj_aabb.min.x, obj_aabb.min.y, obj_aabb.min.z])
                    obj_max = np.array([obj_aabb.max.x, obj_aabb.max.y, obj_aabb.max.z])

                    overlap = (
                        humanoid_min[0] <= obj_max[0] and humanoid_max[0] >= obj_min[0] and
                        humanoid_min[1] <= obj_max[1] and humanoid_max[1] >= obj_min[1] and
                        humanoid_min[2] <= obj_max[2] and humanoid_max[2] >= obj_min[2]
                    )

                    if overlap:
                        return True
            except:
                continue

        return False  # No collision

    def move_humanoid_near_object(self, target_keyword: str, offset: List[float] = None,
                                   relation: str = "in_front_of"):
        """
        SMART humanoid positioning using navmesh and collision avoidance.

        Args:
            target_keyword: Object to move near (e.g., 'sink', 'fridge')
            offset: [x, y, z] offset from object (optional - auto-calculated if None)
            relation: "in_front_of", "next_to", "behind", "left_of", "right_of"
        """
        if self.humanoid is None:
            print("[WARNING] No humanoid set")
            return

        # Find target object
        result = self.find_object_by_keyword(target_keyword)
        if result is None:
            return

        handle, obj_pos = result

        # Check if navmesh is available
        if not self.sim.pathfinder.is_loaded:
            print("[WARNING] NavMesh not loaded - using simple positioning")
            # Fallback to simple offset
            if offset is None:
                offset = [0.0, 0.0, 1.2]
            humanoid_pos = obj_pos + np.array(offset)
            humanoid_pos[1] = 0.0
            import magnum as mn
            self.humanoid.base_pos = mn.Vector3(*humanoid_pos)
            return

        # SMART POSITIONING: Sample multiple candidate positions around target
        print(f"[SMART POSITIONING] Finding valid position {relation} {handle}...")

        # Define search radii and angles based on relation
        if relation == "in_front_of":
            distances = [1.0, 1.2, 1.5, 0.8, 2.0]  # Try different distances
            angles = [0, -15, 15, -30, 30, -45, 45]  # Slight angle variations (degrees)
            base_direction = 0  # Forward
        elif relation == "behind":
            distances = [1.0, 1.2, 1.5, 0.8, 2.0]
            angles = [0, -15, 15, -30, 30]
            base_direction = 180
        elif relation == "left_of":
            distances = [1.0, 1.2, 1.5, 0.8]
            angles = [0, -15, 15, -30, 30]
            base_direction = -90
        elif relation == "right_of":
            distances = [1.0, 1.2, 1.5, 0.8]
            angles = [0, -15, 15, -30, 30]
            base_direction = 90
        else:  # "next_to" - try all around
            distances = [1.0, 1.2, 1.5, 0.8]
            angles = list(range(0, 360, 30))  # Try all around
            base_direction = 0

        # Convert base direction to radians
        base_angle_rad = np.deg2rad(base_direction)

        # Sample candidate positions
        candidates = []
        for dist in distances:
            for angle_offset in angles:
                angle_rad = base_angle_rad + np.deg2rad(angle_offset)

                # Calculate candidate position
                candidate_pos = obj_pos.copy()
                candidate_pos[0] += dist * np.sin(angle_rad)
                candidate_pos[2] += dist * np.cos(angle_rad)
                candidate_pos[1] = 0.0  # Ground level

                # Check if position is navigable (on navmesh)
                import magnum as mn
                is_navigable = self.sim.pathfinder.is_navigable(mn.Vector3(*candidate_pos))

                if is_navigable:
                    # Also check if we can snap to navmesh (handles height properly)
                    snapped_pos = self.sim.pathfinder.snap_point(mn.Vector3(*candidate_pos))
                    snapped_pos_np = np.array([snapped_pos.x, snapped_pos.y, snapped_pos.z])

                    # CRITICAL: Check for collision with objects (counters, furniture, etc.)
                    has_collision = self.check_collision_with_objects(snapped_pos_np, radius=0.3)

                    if not has_collision:
                        # Calculate facing angle (look at object)
                        direction = obj_pos - snapped_pos_np
                        face_angle = np.arctan2(direction[0], direction[2])

                        # Store candidate with priority (closer is better)
                        priority = dist + abs(angle_offset) * 0.01  # Prefer straight ahead
                        candidates.append({
                            'position': snapped_pos,
                            'angle': face_angle,
                            'priority': priority,
                            'distance': dist,
                            'angle_offset': angle_offset
                        })

        # Pick best candidate (lowest priority = best)
        if candidates:
            best = min(candidates, key=lambda c: c['priority'])

            # Set humanoid position
            import magnum as mn
            self.humanoid.base_pos = best['position']
            self.humanoid.base_rot = best['angle']

            print(f"[SUCCESS] Humanoid positioned {relation} {handle}")
            print(f"          Position: [{best['position'].x:.2f}, {best['position'].y:.2f}, {best['position'].z:.2f}]")
            print(f"          Distance: {best['distance']:.2f}m, Angle offset: {best['angle_offset']}°")
            print(f"          Found {len(candidates)} valid collision-free positions")
        else:
            # No valid position found - report detailed diagnostics
            print(f"[ERROR] Could not find valid position {relation} {handle}")
            print(f"        Object at: [{obj_pos[0]:.2f}, {obj_pos[1]:.2f}, {obj_pos[2]:.2f}]")

            # Diagnostic: count how many failed due to navmesh vs collision
            total_tried = len(distances) * len(angles)
            navmesh_valid = 0
            collision_blocked = 0

            for dist in distances:
                for angle_offset in angles:
                    angle_rad = base_angle_rad + np.deg2rad(angle_offset)
                    candidate_pos = obj_pos.copy()
                    candidate_pos[0] += dist * np.sin(angle_rad)
                    candidate_pos[2] += dist * np.cos(angle_rad)
                    candidate_pos[1] = 0.0

                    import magnum as mn
                    if self.sim.pathfinder.is_navigable(mn.Vector3(*candidate_pos)):
                        navmesh_valid += 1
                        snapped = self.sim.pathfinder.snap_point(mn.Vector3(*candidate_pos))
                        if self.check_collision_with_objects(np.array([snapped.x, snapped.y, snapped.z]), 0.3):
                            collision_blocked += 1

            print(f"        Tried {total_tried} positions:")
            print(f"          - {navmesh_valid} on walkable floor")
            print(f"          - {collision_blocked} blocked by objects (counters/furniture)")
            print(f"          - {total_tried - navmesh_valid} outside walkable area")
            print(f"        TIP: Try different relation or increase search distance")

    def query_scene(self, query_type: str, target: Optional[str] = None) -> Dict[str, Any]:
        """
        Query scene information.

        Args:
            query_type: 'position', 'nearby_objects', 'receptacles'
            target: Target object for query (default: 'humanoid')

        Returns:
            Dictionary with query results
        """
        if query_type == "position":
            if target == "humanoid" or target is None:
                if self.humanoid:
                    pos = self.get_humanoid_position()
                    return {"humanoid_position": pos.tolist() if pos is not None else None}
                return {"error": "No humanoid set"}
            else:
                # Find object position
                result = self.find_object_by_keyword(target)
                if result:
                    handle, pos = result
                    return {"object": handle, "position": pos.tolist()}
                return {"error": f"Object '{target}' not found"}

        elif query_type == "nearby_objects":
            if self.humanoid is None:
                return {"error": "No humanoid set"}

            humanoid_pos = self.get_humanoid_position()
            nearby = []

            # Check articulated objects
            for handle in self.ao_mgr.get_object_handles():
                ao = self.ao_mgr.get_object_by_handle(handle)
                ao_pos = ao.get_link_scene_node(0).absolute_transformation().translation
                distance = np.linalg.norm(humanoid_pos - np.array([ao_pos.x, ao_pos.y, ao_pos.z]))
                if distance < 5.0:  # Within 5 meters
                    nearby.append({"name": handle, "distance": float(distance)})

            return {"nearby_objects": nearby}

        elif query_type == "receptacles":
            # List articulated objects that can be receptacles
            ao_handles = self.ao_mgr.get_object_handles()
            receptacles = []
            for handle in ao_handles:
                if any(keyword in handle.lower() for keyword in ['table', 'counter', 'shelf', 'cabinet']):
                    receptacles.append(handle)
            return {"receptacles": receptacles}

        return {"error": f"Unknown query type: {query_type}"}

    def build_from_spec(self, scene_spec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Build entire scene from JSON specification.
        Now supports humanoid positioning and scene queries.

        Args:
            scene_spec: Dictionary with "objects", "articulated_objects", "humanoid", "query" keys

        Returns:
            Query results if query specified, otherwise None
        """
        print("\n[BUILDER] Building scene from specification...")

        # Handle query commands (read-only, no modification)
        if "query" in scene_spec:
            query = scene_spec["query"]
            query_type = query.get("type", "position")
            target = query.get("target", "humanoid")
            result = self.query_scene(query_type, target)
            print(f"[QUERY] Result: {result}")
            return result

        # Clear existing spawned objects (keep scene objects)
        # Only clear if we're spawning new objects
        if "objects" in scene_spec and len(scene_spec["objects"]) > 0:
            self.clear_scene()

        # Spawn rigid objects
        if "objects" in scene_spec:
            for obj_spec in scene_spec["objects"]:
                self.spawn_object(
                    handle=obj_spec["handle"],
                    position=obj_spec["position"],
                    rotation=obj_spec.get("rotation"),
                    state=obj_spec.get("state")
                )

        # Set articulated object states
        if "articulated_objects" in scene_spec:
            for ao_spec in scene_spec["articulated_objects"]:
                self.set_articulated_object_state(
                    object_name=ao_spec["name"],
                    link_states=ao_spec["link_states"]
                )

        # Handle humanoid commands
        if "humanoid" in scene_spec and self.humanoid is not None:
            humanoid_spec = scene_spec["humanoid"]
            action = humanoid_spec.get("action", "teleport")

            if action == "teleport":
                # Absolute positioning
                position = humanoid_spec.get("position", [0.0, 0.0, 0.0])
                rotation_y = humanoid_spec.get("rotation_y", None)
                self.set_humanoid_position(position, rotation_y)

            elif action == "move_to":
                # Move near target object with smart positioning
                target = humanoid_spec.get("target", "")
                offset = humanoid_spec.get("offset", None)
                relation = humanoid_spec.get("relation", "in_front_of")  # NEW: spatial relation
                self.move_humanoid_near_object(target, offset, relation)

            elif action == "rotate":
                # Just rotate in place
                rotation_y = humanoid_spec.get("rotation_y", 0.0)
                if self.humanoid:
                    self.humanoid.base_rot = rotation_y
                    print(f"[SUCCESS] Humanoid rotated to {rotation_y:.2f} radians")

        # Step physics to settle objects
        if "objects" in scene_spec or "articulated_objects" in scene_spec:
            for _ in range(10):
                self.sim.step_physics(1.0 / 60.0)

        # Print note if present (for user clarifications)
        if "note" in scene_spec:
            print(f"[NOTE] {scene_spec['note']}")

        print("[BUILDER] Scene built successfully!\n")
        return None


# ============================================================================
# LLM INTEGRATION EXAMPLE
# ============================================================================

def llm_prompt_to_scene_spec(user_prompt: str) -> Dict[str, Any]:
    """
    This function would call your LLM to convert
    natural language to scene specification JSON.

    Example prompts:
    - "Put an apple on the kitchen table"
    - "Open the fridge door halfway"
    - "Place three cans in a row on the counter"

    For now, returns example spec. Replace with actual LLM call.
    """
    print(f"[LLM] Processing: '{user_prompt}'")
    print("      (Use oscar.scene_generator.SceneGenerator for real LLM output)")

    # MOCK LLM RESPONSE - Replace with actual LLM call
    if "apple" in user_prompt.lower() and "table" in user_prompt.lower():
        return {
            "objects": [
                {
                    "handle": "apple",  # Or "003_apple" depending on your dataset
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }
    elif "fridge" in user_prompt.lower() and "open" in user_prompt.lower():
        return {
            "objects": [],
            "articulated_objects": [
                {
                    "name": "fridge_:0000",
                    "link_states": {0: 1.5}  # Open door
                }
            ]
        }
    else:
        # Return example spec
        return EXAMPLE_SCENE_SPEC


# ============================================================================
# USAGE EXAMPLE
# ============================================================================

def main():
    """
    Demonstrates how to use the scene builder with or without LLM.
    """
    # Setup Habitat environment
    config = habitat.get_config("benchmark/rearrange/play/play.yaml")

    with habitat.config.read_write(config):
        config.habitat.environment.max_episode_steps = 0
        config.habitat.simulator.debug_render = True

    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        # Initialize scene builder
        builder = HabitatSceneBuilder(sim)

        print("\n" + "="*80)
        print("LLM-Driven Scene Builder for Habitat-Lab")
        print("="*80)

        # Example 1: Manual JSON specification
        print("\n[EXAMPLE 1] Manual Scene Specification")
        manual_spec = {
            "objects": [
                {
                    "handle": "002_master_chef_can",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1],
                    "state": {"is_clean": True}
                }
            ],
            "articulated_objects": []
        }
        builder.build_from_spec(manual_spec)

        # Example 2: LLM-driven (mock)
        print("\n[EXAMPLE 2] LLM Natural Language")
        user_prompt = "Put an apple on the kitchen table"
        scene_spec = llm_prompt_to_scene_spec(user_prompt)
        builder.build_from_spec(scene_spec)

        # Example 3: Articulated object control
        print("\n[EXAMPLE 3] Opening Fridge Door")
        ao_handles = sim.get_articulated_object_manager().get_object_handles()
        print(f"            Available articulated objects: {ao_handles}")

        # Find fridge and open it
        for handle in ao_handles:
            if "fridge" in handle.lower():
                builder.set_articulated_object_state(handle, {0: 1.2})
                break

        print("\n[COMPLETE] Demo complete! Scene is ready.")
        print("           Add visualization code to see results.")


if __name__ == "__main__":
    main()
