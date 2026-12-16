#!/usr/bin/env python3
"""
Build a Habitat scene from natural-language requests.

Reads requests from the console, asks the LLM for a scene specification,
applies it with ``HabitatSceneBuilder`` and reports what changed. Without
``ANTHROPIC_API_KEY`` it falls back to a set of predefined scenes.

Usage:
    export ANTHROPIC_API_KEY=...
    python scripts/build_scene.py

Run from a directory that holds the Habitat ``data/`` folder (scenes,
humanoid assets), such as the partnr-planner checkout from docs/07_setup.md.
"""

import os
import time
import habitat
import habitat_sim
from oscar.scene_builder import HabitatSceneBuilder
from oscar.scene_generator import SceneGenerator


def main():
    """
    Full pipeline: Natural language -> LLM -> Scene specification -> Habitat visualization
    """
    print("\n" + "="*80)
    print("Complete LLM-Driven Scene Builder for Habitat-Lab")
    print("="*80)

    # Check API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("\n[ERROR] ANTHROPIC_API_KEY not set.")
        print("        Set it with: export ANTHROPIC_API_KEY='your-key-here'")
        print("\nRunning in DEMO mode with pre-defined scenes instead...\n")
        use_real_llm = False
    else:
        use_real_llm = True

    # Initialize Habitat environment
    print("\n[HABITAT] Initializing environment...")
    config = habitat.get_config("benchmark/rearrange/play/play.yaml")

    with habitat.config.read_write(config):
        config.habitat.environment.max_episode_steps = 0
        config.habitat.simulator.debug_render = True

    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        # Initialize scene builder
        builder = HabitatSceneBuilder(sim)

        # Initialize LLM scene generator (if API key available)
        if use_real_llm:
            generator = SceneGenerator()
        else:
            generator = None

        print("[HABITAT] Environment ready")
        print(f"          Scene: {sim.curr_scene_name}")
        template_mgr = sim.get_object_template_manager()
        all_templates = template_mgr.get_template_handles("")
        print(f"          Available object templates: {len(all_templates)}")
        print(f"          Articulated objects: {sim.get_articulated_object_manager().get_object_handles()}")

        # Main interaction loop
        print("\n" + "="*80)
        print("Interactive Scene Builder")
        print("="*80)
        print("Enter natural language descriptions to build scenes.")
        print("Commands:")
        print("  'clear'  - Remove all spawned objects")
        print("  'info'   - Show available objects")
        print("  'quit'   - Exit")
        print("="*80 + "\n")

        while True:
            try:
                user_input = input("\nYou: ").strip()

                if not user_input:
                    continue

                # Handle commands
                if user_input.lower() in ['quit', 'exit', 'q']:
                    print("Exiting...")
                    break

                elif user_input.lower() == 'clear':
                    builder.clear_scene()
                    print("[CLEARED] All spawned objects removed")
                    continue

                elif user_input.lower() == 'info':
                    # Get object templates
                    template_mgr = sim.get_object_template_manager()
                    templates = template_mgr.get_template_handles("")
                    print(f"\n[INFO] Available object templates ({len(templates)} total):")
                    for i, template in enumerate(templates[:20], 1):
                        print(f"       {i}. {template}")
                    if len(templates) > 20:
                        print(f"       ... and {len(templates) - 20} more")

                    # Get instantiated objects in scene
                    rom = sim.get_rigid_object_manager()
                    scene_objects = rom.get_object_handles()
                    print(f"\n[INFO] Objects in scene ({len(scene_objects)} total):")
                    for i, handle in enumerate(scene_objects[:10], 1):
                        print(f"       {i}. {handle}")
                    if len(scene_objects) > 10:
                        print(f"       ... and {len(scene_objects) - 10} more")

                    ao_handles = sim.get_articulated_object_manager().get_object_handles()
                    print(f"\n[INFO] Articulated objects ({len(ao_handles)} total):")
                    for i, handle in enumerate(ao_handles, 1):
                        print(f"       {i}. {handle}")
                    continue

                # Generate scene specification
                if use_real_llm:
                    print("\n[LLM] Generating scene specification...")
                    scene_spec = generator.generate_scene(user_input)
                else:
                    # Demo mode - use predefined specs
                    print("\n[DEMO] Using predefined scene (no API key)")
                    scene_spec = get_demo_scene(user_input)

                if not scene_spec:
                    print("[ERROR] Failed to generate scene specification")
                    continue

                # Auto-fix object handles and articulated object names
                scene_spec = fix_object_handles(scene_spec, sim)
                scene_spec = fix_articulated_object_names(scene_spec, sim)

                # Display specification
                print("\n[SPEC] Scene specification:")
                import json
                print(json.dumps(scene_spec, indent=2))

                # Build scene in Habitat
                print("\n[BUILD] Applying to Habitat environment...")
                builder.build_from_spec(scene_spec)

                # Step physics to visualize
                print("[PHYSICS] Settling objects...")
                for _ in range(30):
                    sim.step_physics(1.0 / 60.0)

                print("[SUCCESS] Scene built! Check your visualization.")

            except KeyboardInterrupt:
                print("\nExiting...")
                break
            except Exception as e:
                print(f"[ERROR] {e}")
                import traceback
                traceback.print_exc()


def fix_object_handles(scene_spec, sim):
    """
    Auto-correct object handles by finding full template paths.

    Args:
        scene_spec: Scene specification dictionary
        sim: Habitat simulator instance

    Returns:
        Fixed scene specification
    """
    if "objects" not in scene_spec:
        return scene_spec

    template_mgr = sim.get_object_template_manager()

    for obj in scene_spec["objects"]:
        original_handle = obj["handle"]

        # If handle is already a full path, check if it exists
        if "/" in original_handle or original_handle.endswith(".object_config.json"):
            if template_mgr.get_library_has_handle(original_handle):
                continue

        # Search for matching template
        matches = template_mgr.get_template_handles(original_handle)

        if len(matches) == 1:
            print(f"[FIX] Object '{original_handle}' -> '{matches[0]}'")
            obj["handle"] = matches[0]
        elif len(matches) > 1:
            # Try to find exact match by name
            for match in matches:
                if original_handle in match:
                    print(f"[FIX] Object '{original_handle}' -> '{match}'")
                    obj["handle"] = match
                    break
            else:
                # Just use first match
                print(f"[FIX] Object '{original_handle}' -> '{matches[0]}' (multiple matches)")
                obj["handle"] = matches[0]

    return scene_spec


def fix_articulated_object_names(scene_spec, sim):
    """
    Auto-correct articulated object names by adding :0000 suffix if missing.

    Args:
        scene_spec: Scene specification dictionary
        sim: Habitat simulator instance

    Returns:
        Fixed scene specification
    """
    if "articulated_objects" not in scene_spec:
        return scene_spec

    ao_mgr = sim.get_articulated_object_manager()
    available_aos = ao_mgr.get_object_handles()

    for ao in scene_spec["articulated_objects"]:
        original_name = ao["name"]

        # Check if name exists exactly
        if original_name in available_aos:
            continue

        # Try adding :0000 suffix
        if not original_name.endswith("_:0000"):
            fixed_name = original_name + "_:0000"
            if fixed_name in available_aos:
                print(f"[FIX] Articulated '{original_name}' -> '{fixed_name}'")
                ao["name"] = fixed_name
                continue

        # Try finding partial match
        for available in available_aos:
            if original_name.lower() in available.lower():
                print(f"[FIX] Articulated '{original_name}' -> '{available}'")
                ao["name"] = available
                break

    return scene_spec


def get_demo_scene(user_input: str):
    """
    Returns demo scene specs when no API key is available.
    """
    user_lower = user_input.lower()

    if "apple" in user_lower or "banana" in user_lower:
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
    elif "can" in user_lower or "soup" in user_lower:
        return {
            "objects": [
                {
                    "handle": "002_master_chef_can",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                },
                {
                    "handle": "005_tomato_soup_can",
                    "position": [0.7, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }
    elif "fridge" in user_lower:
        return {
            "objects": [],
            "articulated_objects": [
                {
                    "name": "fridge_:0000",
                    "link_states": {0: 1.2}
                }
            ]
        }
    else:
        # Default: place a single can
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


if __name__ == "__main__":
    main()
