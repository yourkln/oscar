#!/usr/bin/env python3
"""
Scene-building walkthrough that needs no LLM.

Applies hand-written scene specifications (object spawning, receptacle
placement, articulated-object states) to the default rearrangement scene.
Useful to check the simulator setup before using the language interface.

Usage:
    python scripts/build_scene_offline.py

Run from a directory that holds the Habitat ``data/`` folder (scenes,
humanoid assets), such as the partnr-planner checkout from docs/07_setup.md.
"""

import habitat
from oscar.scene_builder import HabitatSceneBuilder


def main():
    print("\n" + "="*80)
    print("Simple Scene Builder Demo (No LLM Required)")
    print("="*80)

    # Initialize Habitat
    config = habitat.get_config("benchmark/rearrange/play/play.yaml")
    with habitat.config.read_write(config):
        config.habitat.environment.max_episode_steps = 0

    with habitat.Env(config=config) as env:
        obs = env.reset()
        sim = env._sim

        # Create builder
        builder = HabitatSceneBuilder(sim)

        print(f"\n[SCENE] {sim.curr_scene_name}")
        print(f"[INFO] Scene loaded successfully")

        # Show available objects
        template_mgr = sim.get_object_template_manager()
        ycb_objects = template_mgr.get_template_handles("ycb")
        print(f"\n[AVAILABLE] {len(ycb_objects)} YCB objects found")

        # Example 1: Spawn objects manually
        print("\n" + "="*80)
        print("EXAMPLE 1: Spawning Objects Manually")
        print("="*80)

        scene_spec_1 = {
            "objects": [
                {
                    "handle": "data/objects/ycb/configs/002_master_chef_can.object_config.json",
                    "position": [0.5, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                },
                {
                    "handle": "data/objects/ycb/configs/011_banana.object_config.json",
                    "position": [0.3, 1.0, 2.1],
                    "rotation": [0, 0, 0, 1]
                },
                {
                    "handle": "data/objects/ycb/configs/013_apple.object_config.json",
                    "position": [0.7, 1.0, 2.1],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }

        print("\nBuilding scene with 3 objects...")
        builder.build_from_spec(scene_spec_1)
        print("Scene 1 complete!")

        # Example 2: Open articulated objects
        print("\n" + "="*80)
        print("EXAMPLE 2: Opening Articulated Objects")
        print("="*80)

        ao_mgr = sim.get_articulated_object_manager()
        ao_handles = ao_mgr.get_object_handles()

        print(f"\nFound {len(ao_handles)} articulated objects:")
        for handle in ao_handles:
            print(f"  - {handle}")

        # Open fridge if available
        fridge_handle = None
        for handle in ao_handles:
            if "fridge" in handle.lower():
                fridge_handle = handle
                break

        if fridge_handle:
            print(f"\nOpening {fridge_handle}...")
            builder.set_articulated_object_state(
                object_name=fridge_handle,
                link_states={0: 1.2}  # Open door to 1.2 radians
            )
            print("Fridge opened!")
        else:
            print("\nNo fridge found in scene.")

        # Example 3: Clear and rebuild
        print("\n" + "="*80)
        print("EXAMPLE 3: Clear and Rebuild")
        print("="*80)

        print("\nClearing previous objects...")
        builder.clear_scene()
        print("Scene cleared!")

        scene_spec_2 = {
            "objects": [
                {
                    "handle": "data/objects/ycb/configs/005_tomato_soup_can.object_config.json",
                    "position": [0.4, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                },
                {
                    "handle": "data/objects/ycb/configs/006_mustard_bottle.object_config.json",
                    "position": [0.6, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                },
                {
                    "handle": "data/objects/ycb/configs/008_pudding_box.object_config.json",
                    "position": [0.8, 1.0, 2.0],
                    "rotation": [0, 0, 0, 1]
                }
            ],
            "articulated_objects": []
        }

        print("\nBuilding new scene with different objects...")
        builder.build_from_spec(scene_spec_2)
        print("Scene 2 complete!")

        # Example 4: Interactive mode
        print("\n" + "="*80)
        print("EXAMPLE 4: Interactive Object Placement")
        print("="*80)

        print("\nEntering interactive mode...")
        print("Commands: 'spawn', 'open', 'clear', 'list', 'quit'")
        print("="*80 + "\n")

        while True:
            try:
                cmd = input("Command: ").strip().lower()

                if cmd == 'quit':
                    break

                elif cmd == 'list':
                    print("\nAvailable YCB objects:")
                    for i, obj in enumerate(ycb_objects[:10], 1):
                        short_name = obj.split("/")[-1].replace(".object_config.json", "")
                        print(f"  {i}. {short_name}")
                    if len(ycb_objects) > 10:
                        print(f"  ... and {len(ycb_objects) - 10} more")

                elif cmd == 'spawn':
                    obj_input = input("Object number (1-10): ").strip()
                    try:
                        idx = int(obj_input) - 1
                        if 0 <= idx < len(ycb_objects):
                            obj_handle = ycb_objects[idx]

                            # Random position on table
                            import random
                            x = random.uniform(0.3, 0.7)
                            z = random.uniform(1.9, 2.1)

                            obj = builder.spawn_object(
                                handle=obj_handle,
                                position=[x, 1.0, z],
                                rotation=[0, 0, 0, 1]
                            )

                            if obj:
                                # Settle physics
                                for _ in range(20):
                                    sim.step_physics(1.0 / 60.0)
                                print(f"Spawned at [{x:.2f}, 1.0, {z:.2f}]")
                        else:
                            print("Invalid number")
                    except ValueError:
                        print("Please enter a number")

                elif cmd == 'open':
                    if fridge_handle:
                        joint_input = input(f"Joint angle (0.0 - 1.5, current=1.2): ").strip()
                        try:
                            angle = float(joint_input)
                            builder.set_articulated_object_state(
                                object_name=fridge_handle,
                                link_states={0: angle}
                            )
                            print(f"Set to {angle} radians")
                        except ValueError:
                            print("Please enter a number")
                    else:
                        print("No fridge in scene")

                elif cmd == 'clear':
                    builder.clear_scene()
                    print("Scene cleared")

                else:
                    print("Unknown command. Try: spawn, open, clear, list, quit")

            except KeyboardInterrupt:
                print("\nExiting...")
                break
            except Exception as e:
                print(f"Error: {e}")

        print("\n" + "="*80)
        print("Demo Complete")
        print("="*80)


if __name__ == "__main__":
    main()
