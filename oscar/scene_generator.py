#!/usr/bin/env python3
"""
Language-to-scene generation.

``SceneGenerator`` turns a natural-language request ("open the fridge and put
two cans on the counter") into a JSON scene specification that
``oscar.scene_builder.HabitatSceneBuilder`` can execute. It can also check a
rendered frame against the request with a vision-language model
(``verify_with_vision``).

The client uses the Anthropic Messages API; set ``ANTHROPIC_API_KEY`` first.
"""

import json
import os
import re
import base64
from typing import Dict, Any, Optional
import anthropic
import numpy as np


def fix_json_with_unquoted_keys(json_string: str) -> str:
    """
    Fix JSON with unquoted numeric keys.
    Handles: {0: 1.5} -> {"0": 1.5}
    """
    # Replace unquoted numeric keys before colons
    # This pattern is very aggressive and catches all cases
    fixed = re.sub(
        r'(?<=[\{\,\s])(\d+)(?=\s*:)',  # Positive lookbehind and lookahead
        r'"\1"',
        json_string
    )
    return fixed

# ============================================================================
# SYSTEM PROMPT
# ============================================================================

SCENE_BUILDER_SYSTEM_PROMPT = """You are a sophisticated scene specification generator for Habitat-Lab 3D simulator with humanoid control.

Your task: Convert natural language commands into VALID JSON specifications that can:
- Spawn and position objects
- Control articulated objects (doors, drawers, appliances)
- Position and move the humanoid character
- Query scene information

CRITICAL JSON FORMATTING RULES:
- ALL object keys MUST be enclosed in double quotes
- Numeric keys MUST be strings: use "0" not 0
- Use double quotes for strings, not single quotes
- No trailing commas

COMPLETE JSON FORMAT:
{
    "objects": [
        {
            "handle": "object_template_name",
            "position": [x, y, z],
            "rotation": [x, y, z, w],
            "state": {"is_clean": true, "is_powered_on": false},
            "on_receptacle": "table_top" // optional: place on receptacle
        }
    ],
    "articulated_objects": [
        {
            "name": "object_instance_name",
            "link_states": {"0": 1.5, "1": 0.8}
        }
    ],
    "humanoid": {
        "action": "move_to",    // teleport, move_to, rotate
        "target": "sink",       // object name for move_to
        "relation": "in_front_of",  // IMPORTANT: in_front_of, next_to, behind, left_of, right_of
        "offset": [0.0, 0.0, 1.5],  // optional manual offset (if not using relation)
        "rotation_y": 0.0       // facing angle for teleport
    },
    "query": {
        "type": "position",     // position, nearby_objects, receptacles
        "target": "humanoid"    // humanoid, object_name, receptacle_name
    }
}

=== AVAILABLE OBJECTS ===

YCB Objects (Common household items):
- "002_master_chef_can", "003_cracker_box", "004_sugar_box"
- "005_tomato_soup_can", "006_mustard_bottle", "007_tuna_fish_can"
- "008_pudding_box", "009_gelatin_box", "010_potted_meat_can"
- "011_banana", "024_bowl"
- "apple", "orange", "plate", "cup", "fork", "spoon", "knife"

Electronics & Phones (if available in scene):
- Search for: "phone", "cell_phone", "smartphone", "mobile"
- Search for: "laptop", "tablet", "remote"
- If not found, use: "002_master_chef_can" as placeholder and note it

Furniture keywords for search:
- Tables: "table", "desk", "dining_table"
- Seating: "chair", "sofa", "couch"
- Storage: "cabinet", "drawer", "shelf", "fridge", "refrigerator"
- Kitchen: "counter", "sink", "stove", "oven"

=== POSITION GUIDELINES ===

Y-axis heights:
- Floor: y = 0.0 to 0.1
- Table surface: y = 0.8 to 1.0
- Counter surface: y = 0.9 to 1.1
- Shelf heights: y = 1.2, 1.5, 1.8
- Human hand height: y = 1.0 to 1.2
- Human head height: y = 1.6 to 1.8

Typical scene coordinates (adjust based on context):
- Kitchen counter: x = -1 to 1, z = 2 to 4
- Dining table: x = 0, z = 0 to 2
- Living area: x = -3 to 3, z = -2 to 2

Spacing:
- Objects on same surface: 0.3 to 0.5m apart
- Humanoid to object interaction: 0.8 to 1.5m away
- Clear walkways: 1.0m minimum

=== ARTICULATED OBJECTS ===

Common articulated objects (MUST use exact names with "_:0000" suffix):
- Fridge: "fridge_:0000" or "refrigerator_:0000"
  - Link "0" = door, open = 1.2 to 1.5 radians (~70-85 degrees)
- Cabinet: "cabinet_:0000" or "kitchenCupboard_01_:0000"
  - Link "0" = door, open = 0.8 to 1.2 radians (~45-70 degrees)
- Drawer: "chestOfDrawers_01_:0000" or "kitchen_counter_:0000"
  - Link varies (0, 1, 2...), open = 0.3 to 0.8 meters (linear motion)
- Kitchen counter: "kitchen_counter_:0000"
  - Multiple drawer links

=== HUMANOID CONTROL ===

Humanoid positioning:
- Base position is ground-level (feet)
- Camera is at y + 1.6m (head height)
- Use "teleport" for absolute positioning
- Use "move_to" for relative positioning near objects

Examples:
1. Move humanoid in front of fridge (SMART - uses navmesh):
   "humanoid": {"action": "move_to", "target": "fridge", "relation": "in_front_of"}

2. Move humanoid next to sink (tries positions all around):
   "humanoid": {"action": "move_to", "target": "sink", "relation": "next_to"}

3. Move humanoid to the left of table:
   "humanoid": {"action": "move_to", "target": "table", "relation": "left_of"}

4. Teleport humanoid to specific position facing forward:
   "humanoid": {"action": "teleport", "position": [1.5, 0.0, 3.0], "rotation_y": 3.14}

CRITICAL: Always use "relation" field for move_to action! The system:
- Checks navmesh to ensure position is walkable (floor validation)
- Checks collision with ALL objects (counters, furniture, walls)
- Uses AABB bounding box overlap detection
- Tries 35-65 positions and picks best collision-free position
- Automatically faces humanoid toward target object
- Will NOT place humanoid inside/through objects

Rotation angles (rotation_y):
- 0.0 = North (forward)
- 1.57 (π/2) = East (right)
- 3.14 (π) = South (backward)
- 4.71 (3π/2) = West (left)

=== SCENE QUERIES ===

Query types:
- "position": Get position of humanoid or object
- "nearby_objects": List objects near humanoid
- "receptacles": List available receptacles (tables, counters, etc.)

=== EXAMPLE COMMANDS ===

"spawn a phone on the table":
{
    "objects": [{"handle": "002_master_chef_can", "position": [0.5, 1.0, 2.0], "rotation": [0,0,0,1]}],
    "note": "Using can as phone placeholder - actual phone model may vary"
}

"put humanoid next to the sink":
{
    "humanoid": {"action": "move_to", "target": "sink", "offset": [0, 0, 1.2]}
}

"open the fridge and place a banana inside":
{
    "objects": [{"handle": "011_banana", "position": [0.2, 1.2, 2.5], "rotation": [0,0,0,1]}],
    "articulated_objects": [{"name": "fridge_:0000", "link_states": {"0": 1.4}}]
}

"move humanoid to position x=2, z=3 facing the fridge":
{
    "humanoid": {"action": "teleport", "position": [2.0, 0.0, 3.0], "rotation_y": 0.0}
}

=== RULES ===

1. Output ONLY valid, parseable JSON
2. All keys in quotes, including numeric keys like "0", "1"
3. Use "_:0000" suffix for articulated object names
4. Y-axis is up, positions should be physically reasonable
5. Default rotation: [0, 0, 0, 1] (quaternion)
6. Humanoid base_pos is ground level (y = 0.0)
7. When object type is uncertain, suggest closest match and add "note" field
8. For missing objects (like phones), use placeholder and document it
9. Calculate reasonable positions based on scene context
10. Provide helpful "note" field for user clarification when needed
"""


# ============================================================================
# LLM CLIENT
# ============================================================================

class SceneGenerator:
    """Generates scene specifications from natural language with an LLM."""

    def __init__(self, api_key: str = None, model: str = "claude-3-5-sonnet-20240620"):
        """
        Initialize the scene generator.

        Args:
            api_key: Anthropic API key (or set ANTHROPIC_API_KEY env var)
            model: Model identifier
        """
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError(
                "API key required. Set ANTHROPIC_API_KEY env var or pass api_key parameter"
            )

        self.model = model
        self.client = anthropic.Anthropic(api_key=self.api_key)

    def generate_scene(
        self,
        user_prompt: str,
        temperature: float = 0.3
    ) -> Dict[str, Any]:
        """
        Generate scene specification from natural language.

        Args:
            user_prompt: Natural language scene description
            temperature: Sampling temperature (0.0 = deterministic, 1.0 = creative)

        Returns:
            Scene specification dictionary
        """
        print(f"\n[LLM] Processing prompt: '{user_prompt}'")

        try:
            message = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                system=SCENE_BUILDER_SYSTEM_PROMPT,
                messages=[
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature
            )

            # Extract text response
            content = message.content[0].text

            # Clean up markdown code blocks if present
            content = content.strip()
            if content.startswith("```json"):
                content = content[7:]  # Remove ```json
            elif content.startswith("```"):
                content = content[3:]  # Remove ```

            if content.endswith("```"):
                content = content[:-3]  # Remove trailing ```

            content = content.strip()

            # Apply JSON fix for unquoted numeric keys
            content = fix_json_with_unquoted_keys(content)

            # Parse JSON
            scene_spec = json.loads(content)

            # Convert string keys to integers in link_states
            if "articulated_objects" in scene_spec:
                for ao in scene_spec["articulated_objects"]:
                    if "link_states" in ao:
                        # Convert string keys like "0" to integers 0
                        ao["link_states"] = {
                            int(k): v for k, v in ao["link_states"].items()
                        }

            print(f"[LLM] Successfully generated scene specification")
            print(f"         Objects: {len(scene_spec.get('objects', []))}")
            print(f"         Articulated: {len(scene_spec.get('articulated_objects', []))}")

            return scene_spec

        except json.JSONDecodeError as e:
            print(f"[ERROR] JSON parsing failed even after auto-fix: {e}")
            print(f"[ERROR] Content after fix attempt:")
            print(content)
            return {}
        except Exception as e:
            print(f"[ERROR] LLM API call failed: {e}")
            return {}

    def verify_with_vision(
        self,
        image: np.ndarray,
        user_command: str,
        original_spec: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Use a vision-language model to verify if command was executed correctly.

        Args:
            image: RGB image from simulation (H, W, 3) numpy array
            user_command: Original command (e.g., "put humanoid next to fridge")
            original_spec: The scene spec that was applied (optional, for context)

        Returns:
            {
                "success": bool,
                "analysis": str,
                "issues": [str],
                "correction": dict or None
            }
        """
        print(f"\n[VISION] Verifying scene for: '{user_command}'")

        try:
            # Encode image to base64
            import cv2
            _, buffer = cv2.imencode('.png', image if len(image.shape) == 3 else cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
            image_base64 = base64.b64encode(buffer).decode('utf-8')

            # Build verification prompt
            prompt = f"""You are verifying a 3D simulation screenshot to check if a command was executed correctly.

User command: "{user_command}"

Analyze this screenshot and verify:

1. **Humanoid Position** (if command involves humanoid):
   - Is humanoid visible and properly positioned?
   - NOT clipping through walls, floors, counters, or furniture
   - NOT inside objects (check if you can see through objects)
   - At appropriate distance from target (0.8-2.0m is good)
   - Facing the correct direction

2. **Object Placement** (if objects were spawned):
   - Objects visible and on appropriate surfaces
   - Not floating in air
   - Not inside other objects

3. **Articulated Objects** (if doors/drawers mentioned):
   - Visibly open/closed as requested
   - Appropriate opening angle

**CRITICAL CHECKS:**
- If humanoid appears to be INSIDE or THROUGH a counter/furniture, this is a FAILURE
- If humanoid is in an impossible position (e.g., floating, underground), this is a FAILURE

Respond in JSON format:
{{
    "success": true/false,
    "analysis": "1-2 sentence description of what you see",
    "issues": ["specific issue 1", "specific issue 2"],  // empty array if success=true
    "correction": {{  // only if issues detected
        "humanoid": {{
            "action": "move_to",
            "target": "object_name",
            "relation": "next_to"  // try different relation to avoid obstacles
        }}
    }}
}}

Be specific and actionable in corrections. Output ONLY the JSON, no extra text."""

            # Call the vision-language model
            message = self.client.messages.create(
                model="claude-3-5-sonnet-20241022",  # Vision model
                max_tokens=1500,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": image_base64
                                }
                            },
                            {
                                "type": "text",
                                "text": prompt
                            }
                        ]
                    }
                ]
            )

            # Parse response
            response_text = message.content[0].text.strip()

            # Clean markdown
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            elif response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()

            result = json.loads(response_text)

            # Print results
            print(f"[VISION] Success: {result.get('success', False)}")
            print(f"[VISION] Analysis: {result.get('analysis', 'N/A')}")
            if result.get('issues'):
                print(f"[VISION] Issues: {len(result['issues'])}")
                for issue in result['issues']:
                    print(f"         - {issue}")

            return result

        except Exception as e:
            print(f"[ERROR] Vision verification failed: {e}")
            return {
                "success": None,
                "analysis": f"Error: {e}",
                "issues": [],
                "correction": None
            }

    def chat_mode(self):
        """
        Interactive chat mode for testing scene generation.
        """
        print("\n" + "="*80)
        print("Scene Generator - Chat Mode")
        print("="*80)
        print("Enter scene descriptions in natural language.")
        print("Type 'quit' to exit.\n")

        while True:
            try:
                user_input = input("You: ").strip()

                if user_input.lower() in ['quit', 'exit', 'q']:
                    print("Exiting chat mode.")
                    break

                if not user_input:
                    continue

                scene_spec = self.generate_scene(user_input)

                if scene_spec:
                    print("\nGenerated JSON:")
                    print(json.dumps(scene_spec, indent=2))
                    print()

            except KeyboardInterrupt:
                print("\nExiting chat mode.")
                break
            except Exception as e:
                print(f"[ERROR] {e}")


# ============================================================================
# USAGE EXAMPLES
# ============================================================================

def main():
    """
    Interactive demo of language-to-scene generation.
    """
    print("\n" + "="*80)
    print("Scene Generator for Habitat-Lab")
    print("="*80)

    # Check for API key
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("\n[ERROR] ANTHROPIC_API_KEY not set.")
        print("        Export it: export ANTHROPIC_API_KEY='your-key-here'")
        print("        Or pass it: generator = SceneGenerator(api_key='...')")
        return

    # Initialize generator
    generator = SceneGenerator()

    # Example 1: Simple scene
    print("\n" + "-"*80)
    print("Example 1: Simple object placement")
    print("-"*80)
    prompt1 = "Place an apple on the kitchen table"
    spec1 = generator.generate_scene(prompt1)
    if spec1:
        print("Result:", json.dumps(spec1, indent=2))

    # Example 2: Multiple objects
    print("\n" + "-"*80)
    print("Example 2: Multiple objects")
    print("-"*80)
    prompt2 = "Put three soup cans in a row on the counter, spaced 30cm apart"
    spec2 = generator.generate_scene(prompt2)
    if spec2:
        print("Result:", json.dumps(spec2, indent=2))

    # Example 3: Articulated objects
    print("\n" + "-"*80)
    print("Example 3: Opening articulated objects")
    print("-"*80)
    prompt3 = "Open the fridge door halfway"
    spec3 = generator.generate_scene(prompt3)
    if spec3:
        print("Result:", json.dumps(spec3, indent=2))

    # Example 4: Complex scene
    print("\n" + "-"*80)
    print("Example 4: Complex scene")
    print("-"*80)
    prompt4 = "Create a dining table setup with a plate in the center, fork on the left, knife on the right, and a cup in the top right corner"
    spec4 = generator.generate_scene(prompt4)
    if spec4:
        print("Result:", json.dumps(spec4, indent=2))

    # Interactive mode
    print("\n" + "-"*80)
    print("Starting interactive chat mode...")
    print("-"*80)
    generator.chat_mode()


if __name__ == "__main__":
    main()
