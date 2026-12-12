"""`clew-sh` 선택 기능(초압축 규칙 프래그먼트) 및 `.mcp.json` 카탈로그 통합 단위 시험."""

import unittest
from pathlib import Path

from clew.core import adapters, mcp, render


class ClewShIntegrationTest(unittest.TestCase):
    def test_clew_sh_extra_is_registered(self) -> None:
        self.assertIn("clew-sh", adapters.EXTRA_NAMES)

    def test_render_includes_clew_sh_only_when_enabled(self) -> None:
        off_text = render.render("claude", "ko", rules=[], profile={"extras": []})
        on_text = render.render("claude", "ko", rules=[], profile={"extras": ["clew-sh"]})
        self.assertNotIn("## 고속 셸 (clew-sh MCP)", off_text)
        self.assertIn("## 고속 셸 (clew-sh MCP)", on_text)
        self.assertIn("run_batch", on_text)

    def test_mcp_catalog_prints_for_all_three_agents(self) -> None:
        catalog = adapters.repo_root() / "docs" / "core" / "clew-sh.mcp.json"
        self.assertTrue(catalog.is_file())
        servers = mcp.load_catalog(catalog)
        self.assertIn("clew-sh", servers)
        for agent in mcp.AGENTS:
            rendered = mcp.render_catalog(servers, agent)
            self.assertIn("clew-sh", rendered)

    def test_apply_rejects_unresolved_placeholder(self) -> None:
        catalog = adapters.repo_root() / "docs" / "core" / "clew-sh.mcp.json"
        servers = mcp.load_catalog(catalog)
        with self.assertRaises(mcp.McpError) as ctx:
            mcp.build_apply_commands(servers)
        self.assertIn("<CLEW_SH_EXE>", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
