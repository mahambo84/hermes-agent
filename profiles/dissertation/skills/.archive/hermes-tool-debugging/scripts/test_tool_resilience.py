#!/usr/bin/env python3
"""
Tool Handler Resilience Test Script

Run this to verify your tool handlers are resilient to edge cases.
Usage: python test_tool_resilience.py --tool web_render

Tests these scenarios:
- Empty payload {}
- Missing required key
- Empty string value
- None value
- Whitespace-only value
- Valid input (should still work)
"""

import argparse
import sys
import json
from pathlib import Path

# Add hermes-agent to path
HERMES_PATH = Path("/home/maksim/.hermes/hermes-agent")
sys.path.insert(0, str(HERMES_PATH))


def load_tool_handler(tool_name: str):
    """Load a tool handler from the registry."""
    try:
        from tools import registry
        registry.discover_builtin_tools()
        
        if tool_name not in registry.registry._tools:
            print(f"❌ Tool '{tool_name}' not found in registry")
            return None
        
        return registry.registry._tools[tool_name].handler
    except Exception as e:
        print(f"❌ Failed to load tool: {e}")
        return None


def test_handler(handler, test_cases):
    """Run resilience tests against a handler."""
    results = []
    
    for name, args in test_cases.items():
        try:
            result = handler(args)
            results.append({
                "test": name,
                "args": args,
                "result": result,
                "passed": True,
            })
        except Exception as e:
            results.append({
                "test": name,
                "args": args,
                "result": None,
                "passed": False,
                "error": str(e),
            })
    
    return results


def print_results(results: list[dict], tool_name: str):
    """Print test results in readable format."""
    print(f"\n{'='*60}")
    print(f"Tool Resilience Test Results: {tool_name}")
    print(f"{'='*60}\n")
    
    passed = 0
    failed = 0
    
    for r in results:
        status = "✅ PASS" if r["passed"] else "❌ FAIL"
        print(f"{status} | {r['test']}")
        
        if not r["passed"]:
            print(f"       Args: {r['args']}")
            if r.get("error"):
                print(f"       Error: {r['error']}")
            failed += 1
        else:
            passed += 1
        
        # Show result for skipped tests (expected behavior)
        if r["result"] and r["result"].get("status") == "skipped":
            print(f"       → Correctly returned: {r['result']}")
    
    print(f"\n{'='*60}")
    print(f"Summary: {passed} passed, {failed} failed")
    print(f"{'='*60}\n")
    
    return failed == 0


def main():
    parser = argparse.ArgumentParser(description="Test tool handler resilience")
    parser.add_argument("--tool", required=True, help="Tool name to test (e.g., web_render)")
    args = parser.parse_args()
    
    print(f"Testing tool: {args.tool}")
    print("Running resilience tests...\n")
    
    # Load the tool handler
    handler = load_tool_handler(args.tool)
    if not handler:
        sys.exit(1)
    
    # Define test cases
    test_cases = {
        "Empty payload": {},
        "Missing required key": {"mode": "text"},  # No "url" key
        "Empty string URL": {"url": ""},
        "None URL": {"url": None},
        "Whitespace-only URL": {"url": "   "},
        "Valid URL (should work)": {"url": "https://example.com"},
    }
    
    # Run tests
    results = test_handler(handler, test_cases)
    
    # Print results
    success = print_results(results, args.tool)
    
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
