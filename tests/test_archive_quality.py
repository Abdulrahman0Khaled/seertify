"""Archive quality regressions, including legacy schema and bounded maintenance."""
import tests
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from job_archive import JobArchive, extract_city, extract_company
from ops.backfill_city import backfill as backfill_city
from ops.backfill_company import backfill as backfill_company


class ArchiveQualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "archive.sqlite3"
        self.archive = JobArchive(self.path)

    def test_city_priority_aliases_and_boundaries(self):
        for args, expected in [(("الرياض, SA", "Dubai", "Jeddah"), "Riyadh"),
                               (("Saudi Arabia", "Engineer - جدة", "Riyadh"), "Jeddah"),
                               (("", "Engineer", "Based in أبو ظبي"), "Abu Dhabi"),
                               (("Doha, Qatar",), "Doha"), (("Medina",), "Madinah"),
                               (("Riyadhshire",), ""), ((None, None, None), "")]:
            with self.subTest(args=args):
                self.assertEqual(extract_city(*args), expected)

    def test_company_patterns_and_generic_rejection(self):
        for title, expected in [("Engineer at Acme", "Acme"), ("Engineer | Acme", "Acme"),
                                ("Engineer - Acme Company", "Acme Company"),
                                ("Engineer | Jobs in Riyadh | Tanqeeb Jobs", ""),
                                ("Engineer at Company", ""), ("Engineer - وظائف", ""),
                                ("Engineer | Careers", ""), ("Engineer - TanQeeb.com", ""),
                                ("Entry Level - Remote", ""), ("Engineer", "")]:
            self.assertEqual(extract_company(title), expected)

    def test_ingestion_fills_missing_fields_without_overwriting_existing(self):
        self.archive.record([{"id": "1", "title": "Engineer at Acme", "location": "Riyadh"}])
        with self.archive._connect() as con:
            self.assertEqual(tuple(con.execute("SELECT city,company FROM jobs").fetchone()), ("Riyadh", "Acme"))
        self.archive.record([{"id": "1", "title": "Engineer at Other", "location": "Dubai"}])
        with self.archive._connect() as con:
            self.assertEqual(tuple(con.execute("SELECT city,company,seen_count FROM jobs").fetchone()), ("Riyadh", "Acme", 2))
            con.execute("UPDATE jobs SET city=NULL,company=' '")
        self.archive.record([{"id": "1", "title": "Engineer at Acme", "location": "Riyadh"}])
        with self.archive._connect() as con:
            self.assertEqual(tuple(con.execute("SELECT city,company FROM jobs").fetchone()), ("Riyadh", "Acme"))

    def test_batched_backfills_are_idempotent_and_preserve_history(self):
        self.archive.record([{"id": str(i), "title": "Engineer at Acme", "location": "Riyadh"} for i in range(5)])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET city='',company=NULL")
            before = con.execute("SELECT job_id,raw,first_seen_at,last_seen_at,seen_count FROM jobs").fetchall()
        self.assertEqual(backfill_city(self.archive, 2), {"scanned": 5, "updated": 5})
        self.assertEqual(backfill_company(self.archive, 2), {"scanned": 5, "updated": 5})
        self.assertEqual(backfill_city(self.archive, 2)["updated"], 0)
        self.assertEqual(backfill_company(self.archive, 2)["updated"], 0)
        with self.archive._connect() as con:
            self.assertEqual(before, con.execute("SELECT job_id,raw,first_seen_at,last_seen_at,seen_count FROM jobs").fetchall())
        with self.assertRaises(ValueError):
            backfill_city(self.archive, 0)

    def test_dedupe_preference_no_deletion_and_default_analysis(self):
        jobs = [{"id": "a", "portal": "tanqeeb", "description": "Python " * 50},
                {"id": "b", "portal": "linkedin", "description": "Python"},
                {"id": "c", "portal": "linkedin", "description": "Python " * 10}]
        self.archive.record([dict(j, title="Engineer", company="Acme", location="Riyadh") for j in jobs])
        self.archive.record([{"id": "other-city", "title": "Engineer", "company": "Acme", "location": "Dubai"},
                             {"id": "unknown", "title": "Engineer", "location": "Riyadh"}])
        self.assertEqual(self.archive.dedupe_mark(), {"groups": 1, "marked": 2})
        self.assertEqual(self.archive.dedupe_mark(), {"groups": 1, "marked": 2})
        with self.archive._connect() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM jobs").fetchone()[0], 5)
            self.assertEqual([tuple(r) for r in con.execute("SELECT job_id,duplicate_of FROM jobs WHERE is_duplicate=1 ORDER BY job_id")], [("a", "c"), ("b", "c")])
        self.assertEqual(self.archive.stats()["total_jobs"], 3)
        self.assertEqual(self.archive.stats(include_duplicates=True)["total_jobs"], 5)
        self.assertEqual(self.archive.top("skill")[0]["n"], 1)
        self.assertEqual(self.archive.top("skill", 25, True)[0]["n"], 3)

    def test_dedupe_ties_keep_older_record_even_without_location(self):
        self.archive.record([{"id": key, "title": "Engineer", "company": "Acme"} for key in ("new", "old")])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET first_seen_at='2026-11-01' WHERE job_id='old'")
            con.execute("UPDATE jobs SET first_seen_at='2026-11-17' WHERE job_id='new'")
        self.assertEqual(self.archive.dedupe_mark()["marked"], 1)
        with self.archive._connect() as con:
            self.assertEqual(con.execute("SELECT duplicate_of FROM jobs WHERE job_id='new'").fetchone()[0], "old")

    def test_corpus_backfill_excludes_marked_duplicates(self):
        from market_insights import MarketCorpus
        self.archive.record([{"id": key, "title": "Engineer", "company": "Acme", "location": "Riyadh"}
                             for key in ("a", "b")])
        self.archive.dedupe_mark()
        corpus = MarketCorpus(Path(self.tmp.name) / "market.sqlite3")
        self.assertEqual(corpus.backfill_from_job_archive(self.path)["added"], 1)

    def test_legacy_schema_is_migrated_additively(self):
        with self.archive._connect() as con:
            con.execute("DROP INDEX idx_jobs_duplicate")
            con.execute("ALTER TABLE jobs DROP COLUMN is_duplicate")
            con.execute("ALTER TABLE jobs DROP COLUMN duplicate_of")
            con.execute("INSERT INTO jobs(job_id,title) VALUES ('old','Engineer')")
        JobArchive(self.path)
        JobArchive(self.path)
        with self.archive._connect() as con:
            self.assertEqual(tuple(con.execute("SELECT job_id,is_duplicate,duplicate_of FROM jobs").fetchone()), ("old", 0, None))


class BaytIndexTests(unittest.TestCase):
    def test_index_only_keeps_postings_and_never_calls_direct(self):
        import bayt_search
        response = Mock()
        response.read.return_value = json.dumps({"web": {"results": [
            {"url": "https://www.bayt.com/en/saudi-arabia/jobs/engineer-12345/", "title": "Engineer at Acme"},
            {"url": "https://evil.test/engineer-12345/"},
            {"url": "https://www.bayt.com/en/saudi-arabia/jobs/"}]}}).encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "fixture"}), \
             patch("urllib.request.urlopen", return_value=response) as get, \
             patch("bayt_direct.search", side_effect=AssertionError("direct access")):
            jobs, warnings, _ = bayt_search.search_index(["Engineer"])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(warnings, [])
        self.assertIn("api.search.brave.com", get.call_args.args[0].full_url)

    def test_missing_index_configuration_returns_warning(self):
        import bayt_search
        with patch.dict("os.environ", {}, clear=True):
            jobs, warnings, _ = bayt_search.search_index(["Engineer"])
        self.assertEqual(jobs, [])
        self.assertEqual(warnings[0]["code"], "SOURCE_CONFIGURATION")
