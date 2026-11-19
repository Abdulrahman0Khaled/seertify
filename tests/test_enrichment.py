import unittest

import enrichment as e

SAMPLE = """
<html><head><script type="application/ld+json">
{"@type":"JobPosting","datePosted":"2026-11-19","validThrough":"2026-12-19","employmentType":"FULL_TIME",
"description":"<p>We need a Backend Engineer with 4+ years of experience in C# and .NET, Kubernetes and SQL Server. PMP is a plus. Full-time, on-site in Riyadh. Salary 18000 SAR.</p>",
"hiringOrganization":{"name":"Interpay"},
"jobLocation":{"@type":"Place","address":{"@type":"PostalAddress","addressLocality":"Riyadh"}},
"baseSalary":{"@type":"MonetaryAmount","currency":"SAR","value":{"minValue":18000,"maxValue":22000}}}
</script></head><body>ignore</body></html>
"""


class ParsingTests(unittest.TestCase):
    def test_jsonld_jobposting_parsed(self):
        posting = e.parse_jobposting(SAMPLE)
        self.assertIsNotNone(posting)
        self.assertEqual(posting["employmentType"], "FULL_TIME")

    def test_fields_from_jsonld(self):
        posting = e.parse_jobposting(SAMPLE)
        desc = e._text(posting["description"])
        fields = e.extract_fields(desc)
        self.assertIn("c#", fields["skills"].value)
        self.assertEqual(fields["min_years"].value, 4)
        self.assertEqual(fields["work_mode"].value, "onsite")
        self.assertEqual(fields["salary"].value["min"], 18000)

    def test_employment_type(self):
        fields = e.extract_fields("This is a full-time role in Riyadh.")
        self.assertEqual(fields["employment_type"].value, "full_time")

    def test_no_invention_when_absent(self):
        fields = e.extract_fields("We are hiring a designer.")
        self.assertNotIn("min_years", fields)
        self.assertNotIn("salary", fields)
        self.assertNotIn("eligibility", fields)

    def test_saudi_national_flag(self):
        fields = e.extract_fields("Only Saudi nationals may apply for this role.")
        self.assertEqual(fields["eligibility"].value, "saudi_national")

    def test_html_text_strips_tags_and_entities(self):
        text = e._text("&lt;div&gt;Hello &amp; welcome&lt;/div&gt;")
        self.assertIn("Hello & welcome", text)
        self.assertNotIn("<div>", text)

    def test_posting_url_shape(self):
        self.assertTrue(e.is_posting_url(
            "https://jobs.lever.co/strategicgears/8a493b02-c2d2-466c-883e-f72cebaa7569"))
        self.assertFalse(e.is_posting_url("https://jobs.lever.co/dlocal?location=Riyadh"))
        self.assertTrue(e.is_posting_url("https://job-boards.greenhouse.io/northbeam/jobs/4715159006"))
        self.assertFalse(e.is_posting_url("https://apply.workable.com/foodics/"))

    def test_linkedin_is_never_fetched(self):
        result = e.enrich("https://sa.linkedin.com/jobs/view/x-123")
        self.assertEqual(result.error, "linkedin_policy")
        self.assertEqual(result.fields, {})


if __name__ == "__main__":
    unittest.main()
