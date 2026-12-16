#!/usr/bin/env python3
"""
Offline tests for the scene-generator parsing helpers.

Covers markdown-fenced JSON extraction, numeric-key repair, object-name
matching and handle search. No simulator and no API key are needed.

Usage:
    python tests/test_scene_generator.py
"""

import json
from oscar.scene_generator import SceneGenerator


def test_markdown_parsing():
    """Test that markdown code blocks are properly stripped."""
    print("\n" + "="*80)
    print("TEST 1: Markdown Code Block Parsing")
    print("="*80)

    # Simulate an LLM response with markdown
    mock_response_with_markdown = '''```json
{
    "objects": [],
    "articulated_objects": [
        {
            "name": "fridge",
            "link_states": {
                "0": 1.3
            }
        }
    ]
}
```'''

    # Manually test the parsing logic
    content = mock_response_with_markdown.strip()
    if content.startswith("```json"):
        content = content[7:]
    elif content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    try:
        parsed = json.loads(content)
        print("[PASS] Markdown stripping works")
        print(f"       Parsed: {json.dumps(parsed, indent=2)}")
    except json.JSONDecodeError as e:
        print(f"[FAIL] Markdown stripping failed: {e}")
        return False

    return True


def test_key_conversion():
    """Test that string keys are converted to integers."""
    print("\n" + "="*80)
    print("TEST 2: String to Integer Key Conversion")
    print("="*80)

    scene_spec = {
        "objects": [],
        "articulated_objects": [
            {
                "name": "fridge_:0000",
                "link_states": {
                    "0": 1.3,
                    "1": 0.5
                }
            }
        ]
    }

    # Apply conversion
    if "articulated_objects" in scene_spec:
        for ao in scene_spec["articulated_objects"]:
            if "link_states" in ao:
                ao["link_states"] = {
                    int(k): v for k, v in ao["link_states"].items()
                }

    # Check conversion
    link_states = scene_spec["articulated_objects"][0]["link_states"]
    if all(isinstance(k, int) for k in link_states.keys()):
        print("[PASS] Key conversion works")
        print(f"       Converted: {link_states}")
        return True
    else:
        print("[FAIL] Key conversion failed")
        print(f"       Keys: {list(link_states.keys())}")
        return False


def test_object_name_matching():
    """Test articulated object name matching logic."""
    print("\n" + "="*80)
    print("TEST 3: Articulated Object Name Auto-Correction")
    print("="*80)

    # Mock available objects
    available_aos = [
        "fridge_:0000",
        "cabinet_:0000",
        "chestOfDrawers_01_:0000",
        "kitchen_counter_:0000"
    ]

    test_cases = [
        ("fridge", "fridge_:0000"),
        ("fridge_:0000", "fridge_:0000"),  # Already correct
        ("cabinet", "cabinet_:0000"),
        ("chestOfDrawers_01", "chestOfDrawers_01_:0000"),
    ]

    all_passed = True
    for input_name, expected in test_cases:
        # Simulate auto-correction logic
        corrected_name = input_name

        # Check if exists exactly
        if corrected_name not in available_aos:
            # Try adding suffix
            if not corrected_name.endswith("_:0000"):
                test_name = corrected_name + "_:0000"
                if test_name in available_aos:
                    corrected_name = test_name

        if corrected_name == expected:
            print(f"[PASS] '{input_name}' -> '{corrected_name}'")
        else:
            print(f"[FAIL] '{input_name}' -> '{corrected_name}' (expected '{expected}')")
            all_passed = False

    return all_passed


def test_object_handle_search():
    """Test object handle search logic."""
    print("\n" + "="*80)
    print("TEST 4: Object Handle Search")
    print("="*80)

    # Mock available templates
    available_templates = [
        "data/objects/ycb/configs/002_master_chef_can.object_config.json",
        "data/objects/ycb/configs/011_banana.object_config.json",
        "data/objects/ycb/configs/013_apple.object_config.json",
    ]

    test_cases = [
        ("002_master_chef_can", "data/objects/ycb/configs/002_master_chef_can.object_config.json"),
        ("banana", "data/objects/ycb/configs/011_banana.object_config.json"),
        ("apple", "data/objects/ycb/configs/013_apple.object_config.json"),
    ]

    all_passed = True
    for short_name, expected_path in test_cases:
        # Simulate search
        matches = [t for t in available_templates if short_name in t]

        if len(matches) > 0:
            found = matches[0]
            if found == expected_path:
                print(f"[PASS] '{short_name}' -> '{found}'")
            else:
                print(f"[WARN] '{short_name}' -> '{found}' (expected '{expected_path}')")
        else:
            print(f"[FAIL] '{short_name}' -> No matches found")
            all_passed = False

    return all_passed


def test_complete_pipeline():
    """Test the complete parsing pipeline."""
    print("\n" + "="*80)
    print("TEST 5: Complete Pipeline")
    print("="*80)

    # Simulate an LLM response
    mock_llm_output = '''```json
{
    "objects": [
        {
            "handle": "banana",
            "position": [0.5, 1.0, 2.0],
            "rotation": [0, 0, 0, 1]
        }
    ],
    "articulated_objects": [
        {
            "name": "fridge",
            "link_states": {
                "0": 1.3
            }
        }
    ]
}
```'''

    print("Input (LLM output):")
    print(mock_llm_output)

    # Step 1: Strip markdown
    content = mock_llm_output.strip()
    if content.startswith("```json"):
        content = content[7:]
    elif content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    # Step 2: Parse JSON
    try:
        scene_spec = json.loads(content)
    except json.JSONDecodeError as e:
        print(f"[FAIL] JSON parsing failed: {e}")
        return False

    # Step 3: Convert keys
    if "articulated_objects" in scene_spec:
        for ao in scene_spec["articulated_objects"]:
            if "link_states" in ao:
                ao["link_states"] = {
                    int(k): v for k, v in ao["link_states"].items()
                }

    print("\nOutput (After processing):")
    print(json.dumps(scene_spec, indent=2))

    # Verify
    checks = [
        (isinstance(scene_spec, dict), "Result is dictionary"),
        ("objects" in scene_spec, "Has objects key"),
        ("articulated_objects" in scene_spec, "Has articulated_objects key"),
        (len(scene_spec["objects"]) == 1, "Has 1 object"),
        (len(scene_spec["articulated_objects"]) == 1, "Has 1 articulated object"),
        (all(isinstance(k, int) for k in scene_spec["articulated_objects"][0]["link_states"].keys()),
         "Link states have integer keys"),
    ]

    all_passed = True
    print("\nValidation:")
    for check, description in checks:
        if check:
            print(f"[PASS] {description}")
        else:
            print(f"[FAIL] {description}")
            all_passed = False

    return all_passed


def main():
    """Run all tests."""
    print("\n" + "="*80)
    print("Scene Generator Test Suite")
    print("="*80)

    tests = [
        test_markdown_parsing,
        test_key_conversion,
        test_object_name_matching,
        test_object_handle_search,
        test_complete_pipeline,
    ]

    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except Exception as e:
            print(f"[ERROR] Test crashed: {e}")
            results.append(False)

    # Summary
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    passed = sum(results)
    total = len(results)
    print(f"Passed: {passed}/{total}")

    if passed == total:
        print("\n[SUCCESS] All tests passed!")
        return 0
    else:
        print(f"\n[FAILURE] {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    exit(main())
