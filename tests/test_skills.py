"""The bundled Agent Skills and plugin manifests stay loadable: valid frontmatter, names that match their folders."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillsTest(unittest.TestCase):
    def test_skill_frontmatter(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 4)
        for f in skills:
            with self.subTest(skill=f.parent.name):
                m = re.match(r"---\n(.*?)\n---\n", f.read_text(), re.S)
                self.assertIsNotNone(m, "frontmatter")
                fields = dict(line.split(": ", 1) for line in m.group(1).splitlines())
                self.assertEqual(fields["name"], f.parent.name)
                self.assertRegex(fields["name"], r"^[a-z0-9-]{1,64}$")
                self.assertTrue(0 < len(fields["description"]) <= 1024)
                self.assertNotIn("<", fields["description"])

    def test_plugin_manifests(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])


if __name__ == "__main__":
    unittest.main()
