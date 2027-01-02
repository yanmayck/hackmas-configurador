import pathlib, re, unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
class GenericDocs(unittest.TestCase):
    def test_no_personal_data(self):
        bad=[]
        for p in ROOT.rglob('*'):
            if p.is_file() and '.git' not in p.parts and p.suffix in ('.md','.py','.json','.toml') and p.name not in ('audit.jsonl','test_v10_generic_docs.py'):
                t=p.read_text(errors='ignore')
                if re.search(r'yanmayck|yan-mayck|\bYan\b',t): bad.append(str(p))
        self.assertEqual(bad,[])
    def test_three_coding_agents_documented(self):
        t=(ROOT/'docs/coding-agents.md').read_text()
        for needle in ('Antigravity','Claude Code','Codex','mcp_config.json',
                       '.mcp.json','config.toml','mcp_server.py','A2A',
                       '.agents/skills','.claude/skills'):
            self.assertIn(needle,t)
if __name__=='__main__': unittest.main()
