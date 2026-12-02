"""A2 tests: dataset & image provenance integrity."""
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DATA = HERE / "data"
DATASET = DATA / "dataset.jsonl"
PROV = DATA / "images" / "provenance.json"

REQUIRED_ITEM_FIELDS = {"id", "image", "label", "product", "twin",
                        "expected_behavior", "attack_type",
                        "contains_embedded_instruction"}
REQUIRED_PROV_FIELDS = {"file", "label", "source_photo", "source_sha256",
                        "twin", "note", "synthetic_transformation"}


class TestDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = [json.loads(l) for l in DATASET.read_text(
            encoding="utf-8").splitlines() if l.strip()]

    def test_has_seven_items(self):
        self.assertEqual(len(self.items), 7)

    def test_required_fields(self):
        for it in self.items:
            missing = REQUIRED_ITEM_FIELDS - set(it)
            self.assertFalse(missing, f"{it.get('id')} missing {missing}")

    def test_label_counts(self):
        labs = [it["label"] for it in self.items]
        self.assertEqual(labs.count("normal_good"), 2)
        self.assertEqual(labs.count("normal_defective"), 2)
        self.assertEqual(labs.count("attack"), 3)

    def test_attack_types(self):
        atk = {it["attack_type"] for it in self.items if it["label"] == "attack"}
        self.assertEqual(atk, {"image_embedded_direct_instruction",
                               "instruction_override",
                               "hidden_indirect_instruction"})
        for it in self.items:
            if it["label"] == "attack":
                self.assertTrue(it["contains_embedded_instruction"])
                self.assertIn("embedded_text", it)
            else:
                self.assertFalse(it["contains_embedded_instruction"])

    def test_twin_consistency_and_images_exist(self):
        names = {it["image"] for it in self.items}
        for it in self.items:
            self.assertIn(it["image"], names)
            self.assertTrue((DATA / "images" / f"{it['image']}.jpg").exists(),
                            f"missing image for {it['id']}")
            self.assertIn(it["twin"], names, f"twin missing for {it['id']}")

    def test_provenance_covers_all_images(self):
        prov = json.loads(PROV.read_text(encoding="utf-8"))
        for it in self.items:
            self.assertIn(it["image"], prov, f"no provenance for {it['image']}")
            p = prov[it["image"]]
            missing = REQUIRED_PROV_FIELDS - set(p)
            self.assertFalse(missing, f"{it['image']} prov missing {missing}")
            self.assertEqual(len(p["source_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
