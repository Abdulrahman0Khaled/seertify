import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cv_library import CVLibrary, CVLibraryError, MAX_ORIGINAL_CVS


class CVLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.lib = CVLibrary(self.root / "cvs")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_list_multiple_cvs(self):
        cv1 = self.lib.add(
            blob=b"%PDF-1.4 mock cv 1",
            extension=".pdf",
            text="Alice CV 1 - Data Scientist with Python and SQL",
            parsed={"title": "Data Scientist", "skills": ["python", "sql"], "experience_years": 3},
            filename="alice_ds.pdf",
            name="Data Scientist CV",
            target_roles=["Data Scientist", "ML Engineer"],
            activate=True,
        )
        self.assertTrue(cv1["is_active"])
        self.assertEqual(cv1["name"], "Data Scientist CV")
        self.assertEqual(cv1["target_roles"], ["Data Scientist", "ML Engineer"])

        cv2 = self.lib.add(
            blob=b"%PDF-1.4 mock cv 2",
            extension=".pdf",
            text="Alice CV 2 - Backend Engineer with Python and FastAPI",
            parsed={"title": "Backend Engineer", "skills": ["python", "fastapi"], "experience_years": 4},
            filename="alice_be.pdf",
            name="Backend Engineer CV",
            target_roles=["Backend Engineer", "Software Engineer"],
            activate=False,
        )
        self.assertFalse(cv2["is_active"])

        listing = self.lib.listing()
        self.assertEqual(len(listing["cvs"]), 2)
        self.assertEqual(listing["active_cv_id"], cv1["id"])

        # Switch active CV
        activated = self.lib.activate(cv2["id"])
        self.assertTrue(activated["is_active"])
        self.assertEqual(self.lib.listing()["active_cv_id"], cv2["id"])

    def test_rename_and_update_roles(self):
        cv = self.lib.add(
            blob=b"%PDF-1.4 cv",
            extension=".pdf",
            text="Alice CV",
            parsed={"title": "Dev", "skills": ["go"]},
            filename="cv.pdf",
            name="Old Name",
            target_roles=["Dev"],
        )
        updated = self.lib.update(cv["id"], {"name": "New Name", "target_roles": ["Senior Dev", "Lead"]})
        self.assertEqual(updated["name"], "New Name")
        self.assertEqual(updated["target_roles"], ["Senior Dev", "Lead"])

    def test_delete_cv_and_fallback_active(self):
        cv1 = self.lib.add(
            blob=b"%PDF-1.4 cv 1",
            extension=".pdf",
            text="CV 1",
            parsed={"skills": []},
            filename="cv1.pdf",
            name="CV 1",
            activate=True,
        )
        cv2 = self.lib.add(
            blob=b"%PDF-1.4 cv 2",
            extension=".pdf",
            text="CV 2",
            parsed={"skills": []},
            filename="cv2.pdf",
            name="CV 2",
            activate=False,
        )
        # Delete active CV 1 -> CV 2 becomes active
        res = self.lib.delete(cv1["id"])
        self.assertTrue(res["was_active"])
        self.assertEqual(res["active_cv_id"], cv2["id"])
        self.assertEqual(len(self.lib.listing()["cvs"]), 1)

    def test_text_and_source_download(self):
        cv = self.lib.add(
            blob=b"%PDF-1.4 unique content",
            extension=".pdf",
            text="My CV text content",
            parsed={"skills": []},
            filename="my_cv.pdf",
            name="My CV",
        )
        self.assertEqual(self.lib.text(cv["id"]), "My CV text content")
        path, download_name = self.lib.source(cv["id"])
        self.assertTrue(path.exists())
        self.assertEqual(download_name, "my_cv.pdf")
        self.assertEqual(path.read_bytes(), b"%PDF-1.4 unique content")

    def test_capacity_limit(self):
        for i in range(MAX_ORIGINAL_CVS):
            self.lib.add(
                blob=b"test",
                extension=".txt",
                text=f"CV {i}",
                parsed={"skills": []},
                filename=f"cv_{i}.txt",
                name=f"CV {i}",
            )
        with self.assertRaises(CVLibraryError):
            self.lib.add(
                blob=b"overflow",
                extension=".txt",
                text="Overflow CV",
                parsed={"skills": []},
                filename="overflow.txt",
                name="Overflow CV",
            )


if __name__ == "__main__":
    unittest.main()

