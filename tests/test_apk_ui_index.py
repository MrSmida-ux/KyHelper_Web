import json
import tempfile
import unittest
from pathlib import Path

from tools.apk_ui_index import parse_catalog, parse_dump


SAMPLE = '''
public class PlayerData // TypeDefIndex: 1
{
    public Guid AccountId; // 0x10
    public int Level; // 0x18
    public void Load() { }
}
public class MailWnd : MonoBehaviour // TypeDefIndex: 2
{
    [SerializeField]
    private Button GetAllGiftBtn; // 0x130
    protected Button ReturnBtn; // 0x128
    private MailSaveData SelectMailData; // 0x198
    public Action CloseWndAction; // 0x1F8
    private void Awake() { }
    public void Close() { }
    public void ReceiveAll(List<Guid> ids) { }
}
public class Other // TypeDefIndex: 3
{
    public int X; // 0x10
}
'''


class ApkIndexTests(unittest.TestCase):
    def test_ui_fields_methods_and_sensitive_filter(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dump.cs"
            p.write_text(SAMPLE, encoding="utf-8")
            data = parse_dump(p)
        names = {c["name"]: c for c in data["classes"]}
        self.assertIn("MailWnd", names)
        self.assertNotIn("PlayerData", names)
        fields = {f["name"] for f in names["MailWnd"]["fields"]}
        self.assertIn("GetAllGiftBtn", fields)
        self.assertIn("ReturnBtn", fields)
        self.assertIn("CloseWndAction", fields)
        methods = {m["name"] for m in names["MailWnd"]["methods"]}
        self.assertIn("Close", methods)
        self.assertIn("ReceiveAll", methods)

    def test_catalog_excludes_urls_and_sensitive_keys(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "catalog.json"
            p.write_text(json.dumps({"m_InternalIds": [
                "Assets/Bundles/ATLAS/01_Main/a.png",
                "https://example.com/erolabsjwt=secret",
                "Assets/secret/token.json",
                "CN/setting/mail",
            ]}), encoding="utf-8")
            data = parse_catalog(p)
        self.assertEqual(data["resource_count"], 1)
        self.assertIn("Assets/Bundles/ATLAS/01_Main/a.png", data["resources"])


if __name__ == "__main__":
    unittest.main()
