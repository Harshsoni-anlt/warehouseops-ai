# SPDX-License-Identifier: Apache-2.0
"""The README says 19 tools are exposed over MCP. This pins that number.

Counted by reading the source rather than importing it, so it runs in a second
with nothing but pytest installed: take the adapters that
``src/api/routers/mcp.py`` registers as discovery sources, and collect every
``self.tools["name"] = ...`` assignment in each.

Run: pytest tests/test_mcp_tool_count.py -s     (-s prints the names)
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = ROOT / "src/api/services/mcp/adapters"


def registered_tools():
    router = (ROOT / "src/api/routers/mcp.py").read_text()
    modules = re.findall(r"src\.api\.services\.mcp\.adapters\.(\w+_adapter)", router)
    tools = {}
    for module in dict.fromkeys(modules):
        tree = ast.parse((ADAPTERS / f"{module}.py").read_text())
        tools[module] = [
            node.targets[0].slice.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Subscript)
            and ast.unparse(node.targets[0].value) == "self.tools"
        ]
    return tools


def test_nineteen_tools_are_registered():
    tools = registered_tools()
    for module, names in tools.items():
        print(f"\n{module} ({len(names)}): {', '.join(names)}")
    names = [n for group in tools.values() for n in group]
    assert len(tools) == 4
    assert len(names) == len(set(names)) == 19
