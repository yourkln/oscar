#!/usr/bin/env python3
"""
List the object templates and articulated objects available in a scene.

Usage:
    python scripts/inspect_scene_assets.py

Run from a directory that holds the Habitat ``data/`` folder (scenes,
humanoid assets), such as the partnr-planner checkout from docs/07_setup.md.
"""

import habitat
import habitat_sim


def inspect_scene_assets():
    """
    Load the scene and print all available assets.
    """
    print("\n" + "="*80)
    print("Habitat Scene Asset Inspector")
    print("="*80)

    # Initialize environment
    config = habitat.get_config("benchmark/rearrange/play/play.yaml")

    with habitat.config.read_write(config):
        config.habitat.environment.max_episode_steps = 0

    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        print(f"\n[SCENE] {sim.curr_scene_name}")
        print("="*80)

        # 1. Object Templates (Available to spawn)
        print("\n1. OBJECT TEMPLATES (available to spawn)")
        print("-"*80)
        template_mgr = sim.get_object_template_manager()
        all_templates = template_mgr.get_template_handles("")

        if len(all_templates) == 0:
            print("   [WARNING] No object templates found!")
            print("   This scene may not have dynamic objects configured.")
        else:
            print(f"   Total: {len(all_templates)} templates")
            print("\n   Showing first 50:")
            for i, template in enumerate(all_templates[:50], 1):
                print(f"   {i:3d}. {template}")
            if len(all_templates) > 50:
                print(f"   ... and {len(all_templates) - 50} more")

        # 2. Object Instances (Already in scene)
        print("\n" + "="*80)
        print("2. RIGID OBJECTS (already in scene)")
        print("-"*80)
        rom = sim.get_rigid_object_manager()
        scene_objects = rom.get_object_handles()

        if len(scene_objects) == 0:
            print("   No rigid objects in scene yet.")
        else:
            print(f"   Total: {len(scene_objects)} objects")
            for i, handle in enumerate(scene_objects, 1):
                obj = rom.get_object_by_handle(handle)
                pos = obj.translation
                print(f"   {i:3d}. {handle}")
                print(f"        Position: [{pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f}]")

        # 3. Articulated Objects (Furniture, cabinets, etc.)
        print("\n" + "="*80)
        print("3. ARTICULATED OBJECTS (furniture with moving parts)")
        print("-"*80)
        ao_mgr = sim.get_articulated_object_manager()
        ao_handles = ao_mgr.get_object_handles()

        if len(ao_handles) == 0:
            print("   No articulated objects in scene.")
        else:
            print(f"   Total: {len(ao_handles)} objects")
            for i, handle in enumerate(ao_handles, 1):
                ao = ao_mgr.get_object_by_handle(handle)
                pos = ao.translation
                num_joints = len(ao.joint_positions)
                print(f"   {i:3d}. {handle}")
                print(f"        Position: [{pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f}]")
                print(f"        Joints: {num_joints}")

                # Show joint info
                if num_joints > 0:
                    print(f"        Joint positions: {ao.joint_positions}")

        # 4. Search for common object types
        print("\n" + "="*80)
        print("4. SEARCHING FOR COMMON OBJECTS")
        print("-"*80)

        search_terms = [
            "apple", "banana", "bowl", "can", "box", "bottle",
            "plate", "cup", "fork", "knife", "spoon",
            "chair", "table", "002", "003", "004", "005"
        ]

        found_any = False
        for term in search_terms:
            matches = template_mgr.get_template_handles(term)
            if matches:
                found_any = True
                print(f"\n   '{term}' found:")
                for match in matches[:5]:
                    print(f"      - {match}")
                if len(matches) > 5:
                    print(f"      ... and {len(matches) - 5} more")

        if not found_any:
            print("   [WARNING] No common objects found!")
            print("   This scene may need additional object datasets loaded.")

        # 5. Stage info
        print("\n" + "="*80)
        print("5. STAGE/SCENE INFO")
        print("-"*80)
        print(f"   Scene name: {sim.curr_scene_name}")
        print(f"   Pathfinder loaded: {sim.pathfinder.is_loaded}")
        if sim.pathfinder.is_loaded:
            bounds = sim.pathfinder.get_bounds()
            print(f"   Navigable area bounds:")
            print(f"      Min: [{bounds[0][0]:.2f}, {bounds[0][1]:.2f}, {bounds[0][2]:.2f}]")
            print(f"      Max: [{bounds[1][0]:.2f}, {bounds[1][1]:.2f}, {bounds[1][2]:.2f}]")

        # 6. Configuration info
        print("\n" + "="*80)
        print("6. CONFIGURATION")
        print("-"*80)
        print(f"   Dataset: {config.habitat.dataset.data_path}")
        print(f"   Scenes dir: {config.habitat.dataset.scenes_dir}")
        print(f"   Additional object paths:")
        for path in config.habitat.simulator.additional_object_paths:
            print(f"      - {path}")

        print("\n" + "="*80)
        print("DONE")
        print("="*80)


if __name__ == "__main__":
    inspect_scene_assets()
