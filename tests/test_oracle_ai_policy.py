from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import tempfile
import unittest

from oracle_ai_policy import decision


class AccountEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "policy.json"
        self.now = datetime(2026,11,16,12,tzinfo=timezone.utc)
        source = self.root / "synthetic-reviewed-evidence.json"
        source.write_text('{"synthetic":true}')
        proof = {"path":str(source),"sha256":hashlib.sha256(source.read_bytes()).hexdigest()}
        self.data = {"version":1,"region":"me-jeddah-1","period":"2026-11","scope":"tenancy",
            "reviewed_at":"2026-11-16T11:00:00+00:00","expires_at":"2026-11-16T13:00:00+00:00",
            "services":{"document_ocr":{"shared_usage_bounded":True,"exclusive_guard_admission":True,
                "sku":"B96110","billing_unit":"page_operations","free_units":5000,
                "guard_used_at_review":100,"shared_used_upper_bound":200,
                "account_rate_card":proof,"shared_usage_bound":proof}}}

    def write(self):
        self.path.write_text(json.dumps(self.data))
        self.path.chmod(0o600)

    def test_missing_proof_never_authorizes_public_free_allowance(self):
        self.assertFalse(decision("document_ocr","2026-11",109,5,path=self.path,now=self.now)["allowed"])

    def test_reviewed_bound_counts_only_new_local_reservations(self):
        self.write()
        result=decision("document_ocr","2026-11",109,5,path=self.path,now=self.now)
        self.assertTrue(result["allowed"])
        self.assertEqual(result["projected_shared_upper_bound"],214)

    def test_stale_shared_usage_unverified_and_excess_usage_are_blocked(self):
        self.write()
        self.assertFalse(decision("document_ocr","2026-11",4499,5,path=self.path,now=self.now)["allowed"])
        self.assertFalse(decision("document_ocr","2026-11",99,1,path=self.path,now=self.now)["allowed"])
        self.data["services"]["document_ocr"]["shared_usage_bounded"]=False
        self.write()
        self.assertFalse(decision("document_ocr","2026-11",100,1,path=self.path,now=self.now)["allowed"])
        self.data["expires_at"]="2026-11-16T11:30:00+00:00"
        self.write()
        self.assertFalse(decision("document_ocr","2026-11",100,1,path=self.path,now=self.now)["allowed"])

    def test_new_month_and_changed_evidence_cannot_reopen_allowance(self):
        self.write()
        self.assertFalse(decision("document_ocr","2026-12",0,5,path=self.path,now=self.now)["allowed"])
        (self.root/"synthetic-reviewed-evidence.json").write_text("changed")
        self.assertFalse(decision("document_ocr","2026-11",100,5,path=self.path,now=self.now)["allowed"])
