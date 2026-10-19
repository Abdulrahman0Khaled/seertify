"""Direct portal parsing, WARP isolation and anonymous public search contracts."""
import tests
import html
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

import bayt_direct
import jadarat_direct
import tanqeeb_direct
from portal_http import PortalFailure, PortalHTTP, proxy_url


class DirectPortalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = patch.dict("os.environ", {"PORTAL_HTTP_CACHE_DIR": self.tmp.name,
            "PORTAL_PROXY_ENABLED": "false", "PORTAL_PROXY_PORTALS": "tanqeeb,bayt,jadarat"})
        self.cache.start()
        self.addCleanup(self.cache.stop)

    def response(self, status=200, text="", headers=None):
        result = Mock(status_code=status, headers=headers or {})
        result.__enter__ = Mock(return_value=result)
        result.__exit__ = Mock(return_value=False)
        result.iter_content.return_value = [text.encode()]
        return result

    def card(self, **values):
        attrs = {"data-job-id": "123", "data-job-url": "/jobs-in-saudi/all/jobs/0123.html",
            "data-job-name": "Accountant", "data-job-name-alt": "محاسب", "data-job-company": "Example",
            "data-job-state": "Riyadh", "data-job-date": "19 October 2026", "data-job-closed": "0", **values}
        rendered = " ".join(key + '="' + html.escape(value, quote=True) + '"' for key, value in attrs.items())
        return '<article ' + rendered + '><div class="job-card-description-source d-none">' + html.escape(
            "<p>Financial accounting, VAT and reporting.</p>") + "</div></article>"

    def test_proxy_applies_only_to_selected_sessions_and_ignores_global_proxy_environment(self):
        with patch.dict("os.environ", {"PORTAL_PROXY_ENABLED": "true", "PORTAL_PROXY_PORTALS": "tanqeeb",
                                      "PORTAL_PROXY_URL": "http://127.0.0.1:40000", "HTTPS_PROXY": "http://unrelated.invalid"}):
            with PortalHTTP("tanqeeb") as client, PortalHTTP("jadarat") as other:
                self.assertEqual(client.session.proxies["https"], "http://127.0.0.1:40000")
                self.assertFalse(client.session.trust_env)
                self.assertEqual(other.session.proxies, {})
            with requests.Session() as ordinary:
                self.assertTrue(ordinary.trust_env)

    def test_proxy_configuration_requires_a_loopback_endpoint_without_credentials(self):
        for value in ("http://external.invalid:40000", "http://user:pass@127.0.0.1:40000",
                      "http://127.0.0.1:40000/path", "socks5h://127.0.0.1:40000"):
            with self.subTest(value=value), patch.dict("os.environ", {"PORTAL_PROXY_ENABLED": "true", "PORTAL_PROXY_URL": value}):
                with self.assertRaises(PortalFailure):
                    proxy_url("tanqeeb")

    def test_posting_urls_and_redirects_cannot_escape_the_target_site(self):
        with PortalHTTP("tanqeeb") as client:
            for url in ("http://127.0.0.1/private", "https://saudi.tanqeeb.com.evil.test/job",
                        "https://user:pass@saudi.tanqeeb.com/", "https://api.search.brave.com/res/v1/web/search"):
                with self.subTest(url=url), self.assertRaises(PortalFailure):
                    client.safe_url(url)
            with patch.object(client.session, "request", return_value=self.response(302, headers={"Location": "https://evil.test/"})) as send:
                with self.assertRaises(PortalFailure):
                    client._request("GET", "/", gate=False)
                send.assert_called_once()

    def test_robots_disallowed_keyword_urls_are_not_requested(self):
        with PortalHTTP("tanqeeb") as client:
            client.robots["saudi.tanqeeb.com"] = "User-agent: *\nDisallow: /*?keywords\n"
            with patch.object(client.session, "request") as send:
                with self.assertRaises(PortalFailure) as caught:
                    client.text("/jobs/search?keywords=accountant")
                self.assertEqual(caught.exception.code, "SOURCE_ROBOTS_DISALLOWED")
                send.assert_not_called()
            client._gate("https://saudi.tanqeeb.com/s/jobs/accountant?search_period=14")

    def test_proxy_failure_and_rate_limits_are_distinct_and_not_retried(self):
        with PortalHTTP("bayt") as client:
            with patch.object(client.session, "request", side_effect=requests.exceptions.ProxyError("private message")) as send:
                with self.assertRaises(PortalFailure) as caught:
                    client._request("GET", "/", gate=False)
                self.assertEqual(caught.exception.provider, "warp_proxy")
                self.assertNotIn("private message", str(caught.exception))
                send.assert_called_once()
            with patch.object(client.session, "request", return_value=self.response(429, headers={"Retry-After": "120"})) as send:
                with self.assertRaises(PortalFailure) as caught:
                    client._request("GET", "/", gate=False)
                self.assertEqual(caught.exception.retry_after, 120)
                send.assert_called_once()

    def test_read_limit_bounds_decompressed_responses(self):
        with PortalHTTP("tanqeeb") as client, patch("portal_http.MAX_BODY", 10):
            with patch.object(client.session, "request", return_value=self.response(200, "x" * 11)):
                with self.assertRaises(PortalFailure) as caught:
                    client._request("GET", "/", gate=False)
                self.assertEqual(caught.exception.code, "SOURCE_PAYLOAD_TOO_LARGE")

    def test_tanqeeb_reads_full_cards_and_filters_closed_foreign_and_unrelated_jobs(self):
        text = '<div id="jobs_list">' + self.card() + self.card(**{"data-job-id": "closed", "data-job-closed": "1"})
        text += self.card(**{"data-job-id": "foreign", "data-job-url": "/jobs-in-egypt/all/jobs/0124.html"})
        text += self.card(**{"data-job-id": "unrelated", "data-job-name": "Nurse", "data-job-name-alt": "ممرض"}) + "</div>"
        with PortalHTTP("tanqeeb") as client:
            jobs = tanqeeb_direct.parse_cards(text, "accountant", client)
        self.assertEqual([job["id"] for job in jobs], ["0123.html"])
        self.assertEqual(jobs[0]["source_job_id"], "123")
        self.assertEqual(jobs[0]["description"], "Financial accounting, VAT and reporting.")
        self.assertEqual(jobs[0]["date"], "2026-10-19")
        self.assertEqual(jobs[0]["location"], "Riyadh, Saudi Arabia")

    def test_tanqeeb_rejects_a_homepage_redirect_or_challenge_as_search_success(self):
        with PortalHTTP("tanqeeb") as client:
            for text in ("<title>Just a moment</title>", "<title>Tanqeeb home</title>"):
                with self.subTest(text=text), self.assertRaises(PortalFailure):
                    tanqeeb_direct.parse_cards(text, "accountant", client)
            self.assertEqual(tanqeeb_direct.parse_cards('<div id="jobs_list"></div>', "accountant", client), [])

    def test_tanqeeb_arabic_cards_keep_their_posting_links_and_gregorian_dates(self):
        text = '<div id="jobs_list">' + self.card(**{"data-job-url": "/ar/jobs-in-saudi/all/jobs/0123.html",
            "data-job-name": "محاسب", "data-job-date": "١٩ أكتوبر ٢٠٢٦"}) + "</div>"
        with PortalHTTP("tanqeeb") as client:
            jobs = tanqeeb_direct.parse_cards(text, "محاسب", client)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["date"], "2026-10-19")
        self.assertEqual(jobs[0]["url"], "https://saudi.tanqeeb.com/jobs-in-saudi/all/jobs/0123.html")

    def test_tanqeeb_uses_the_published_category_path_with_its_original_case(self):
        pages = ['<a href="/s/jobs/Python-developer-jobs">Python Developer Jobs</a>',
                 '<a href="/ar/s/وظائف/محاسبين">وظائف محاسبين</a>']
        index = tanqeeb_direct.categories(pages)
        self.assertEqual(tanqeeb_direct.category_for("Python developer", index), "/s/jobs/Python-developer-jobs")
        self.assertEqual(tanqeeb_direct.category_for("محاسب", index), "/ar/s/وظائف/محاسبين")

    def test_jadarat_parses_the_actual_contract_title_date_description_and_public_link(self):
        row = {"JobId": "job-uuid", "JobIdEncrypted": "opaque/+==", "JobTitleAr": "Generic occupation",
               "ContractJobTitleAr": "محاسب", "ContractJobTitleEn": "Accountant", "EmployerName": "Example",
               "Cities": {"List": [{"NameEn": "Riyadh"}]}, "PublishDateGregorian": "1900-01-01",
               "PublishDateGregorianForSort": "2026-10-19", "JobDescription": "Financial accounting"}
        data = {"data": {"ResponseStatus": {"OK": True}, "JobPosts": {"Data": {"List": [row]}}}}
        job = jadarat_direct.parse_jobs(data, "محاسب", 5)[0]
        self.assertEqual(job["title"], "محاسب")
        self.assertEqual(job["id"], "jadarat-opaque/+==")
        self.assertEqual(job["source_job_id"], "job-uuid")
        self.assertEqual(job["date"], "2026-10-19")
        self.assertEqual(job["url"], "https://jadarat.sa/JobDetails?Param=opaque%2F%2B%3D%3D")
        self.assertIn("Financial accounting", job["description"])

    def test_jadarat_distinguishes_valid_empty_data_from_schema_failure(self):
        self.assertEqual(jadarat_direct.parse_jobs({"data": {"JobPosts": {"Data": {"List": []}}}}, "q", 5), [])
        for data in ({"data": {}}, {"data": {"ResponseStatus": {"OK": False}}},
                     {"data": {"JobPosts": {"Data": {"List": "invalid"}}}}):
            with self.subTest(data=data), self.assertRaises(PortalFailure):
                jadarat_direct.parse_jobs(data, "q", 5)

    def test_jadarat_uses_current_script_versions_and_an_anonymous_csrf_session(self):
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.session.headers = {}
        client.session.cookies = [Mock(name="unused")]
        cookie = Mock()
        cookie.name = "nr2Users"
        cookie.value = "crf%3Dcsrf%2Bvalue%3D%3Buid%3D0%3Bunm%3D"
        client.session.cookies = [cookie]
        client.text.side_effect = lambda path, **kw: '"' + (jadarat_direct.BOOTSTRAP if "Jadarat.controller" in path else jadarat_direct.SEARCH) + '", "current-api-version"'
        def fetch(path, **kwargs):
            if path == "/moduleservices/moduleversioninfo":
                return {"versionToken": "current-module-version"}
            if path == jadarat_direct.BOOTSTRAP:
                self.assertEqual(client.session.headers["X-CSRFToken"], "")
                return {"data": {"Guid": "anonymous"}}
            self.assertEqual(client.session.headers["X-CSRFToken"], "csrf+value=")
            query = kwargs["payload"]["screenData"]["variables"]["FilterJobPost"]["KeyWord"]
            self.assertIn(query, ("محاسب", "accountant"))
            self.assertEqual(client.session.headers["OutSystems-Locale"], "ar-SA" if query == "محاسب" else "en-US")
            self.assertEqual(kwargs["payload"]["clientVariables"]["Locale"], client.session.headers["OutSystems-Locale"])
            self.assertEqual(kwargs["payload"]["versionInfo"]["moduleVersion"], "current-module-version")
            return {"data": {"JobPosts": {"Data": {"List": []}}}}
        client.json.side_effect = fetch
        with patch.object(jadarat_direct, "PortalHTTP", return_value=client):
            self.assertEqual(jadarat_direct.search(["محاسب", "accountant"]), ([], [], 0))

    def test_bayt_verification_page_is_a_failure_and_not_an_empty_result(self):
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.text.return_value = "<html><title>Just a moment</title></html>"
        with patch.object(bayt_direct, "PortalHTTP", return_value=client):
            jobs, warnings, _ = bayt_direct.search(["accountant"])
        self.assertEqual(jobs, [])
        self.assertEqual(warnings[0]["code"], "SOURCE_RESPONSE_INVALID")
        self.assertEqual(warnings[0]["provider"], "bayt")


if __name__ == "__main__":
    unittest.main()
