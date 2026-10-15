#!/usr/bin/env python3
"""
CV text extraction and heuristic parsing for the web app's
"personalise jobs by my CV" feature.

Everything here is a pure function over a file path or a string: the caller
(web_app.py) decides *where* the file lives (always inside the requesting
user's own workspace) and where the parsed result is stored. Nothing in this
module reads or writes shared state, so one user's CV can never leak into
another user's parse.

Supported formats: .pdf (text-based, via pypdf or the `pdftotext` binary),
.docx, .txt, .md, .tex.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import zipfile
from datetime import date
from pathlib import Path

ALLOWED_CV_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".tex"}
MAX_PDF_PAGES = 15


class CVExtractionError(Exception):
    """Raised when the uploaded file cannot be turned into text."""


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

def _extract_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        PdfReader = None

    if PdfReader is not None:
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception as exc:
                    raise CVExtractionError("The PDF is password-protected.") from exc
            return "\n".join((page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES])
        except CVExtractionError:
            raise
        except Exception as exc:
            raise CVExtractionError(f"Could not read the PDF: {exc}") from exc

    if shutil.which("pdftotext"):
        proc = subprocess.run(
            ["pdftotext", "-layout", "-l", str(MAX_PDF_PAGES), str(path), "-"],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode == 0:
            return proc.stdout
        raise CVExtractionError("pdftotext failed to read the PDF.")

    raise CVExtractionError(
        "PDF support is not installed on the server (pip install pypdf). "
        "Upload a DOCX or TXT version instead."
    )


def _extract_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise CVExtractionError("The file is not a valid .docx document.") from exc
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"<w:br/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(text)


def _extract_tex(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"(?<!\\)%.*", "", raw)                       # comments
    raw = re.sub(r"\\(begin|end)\{[^}]*\}", "\n", raw)          # environments
    raw = re.sub(r"\\\\", "\n", raw)                            # line breaks
    raw = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", raw)      # commands
    raw = raw.replace("{", " ").replace("}", " ").replace("&", " ")
    raw = raw.replace("--", "-")
    return raw


def extract_text(path: Path) -> str:
    """Return the plain text of a CV file. Raises CVExtractionError."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in ALLOWED_CV_EXTENSIONS:
        raise CVExtractionError(f"Unsupported file type: {ext or 'none'}")
    if ext == ".pdf":
        text = _extract_pdf(path)
    elif ext == ".docx":
        text = _extract_docx(path)
    elif ext == ".tex":
        text = _extract_tex(path)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    # Normalise whitespace but keep line structure (section detection needs it).
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Skill taxonomy (canonical name -> regex aliases, matched case-insensitively
# with non-word boundaries so "c++", ".net" and "node.js" work)
# ---------------------------------------------------------------------------

SKILL_ALIASES: dict[str, list[str]] = {
    # Programming languages
    "python": [r"python"],
    "javascript": [r"javascript", r"ecmascript", r"js"],
    "typescript": [r"typescript"],
    "java": [r"java(?!\s*script)"],
    "c++": [r"c\+\+", r"cpp"],
    "c#": [r"c#", r"c sharp"],
    "golang": [r"golang"],
    "rust": [r"rust"],
    "ruby": [r"ruby"],
    "php": [r"php"],
    "kotlin": [r"kotlin"],
    "swift": [r"swift"],
    "scala": [r"scala"],
    "dart": [r"dart"],
    "matlab": [r"matlab"],
    "bash": [r"bash", r"shell scripting"],
    "sql": [r"sql", r"t-sql", r"pl/sql"],
    # Web / backend
    "react": [r"react", r"react\.js", r"reactjs"],
    "next.js": [r"next\.js", r"nextjs"],
    "vue": [r"vue", r"vue\.js", r"vuejs"],
    "angular": [r"angular", r"angularjs"],
    "svelte": [r"svelte"],
    "node.js": [r"node\.js", r"nodejs", r"node"],
    "express": [r"express\.js", r"expressjs"],
    "django": [r"django"],
    "flask": [r"flask"],
    "fastapi": [r"fastapi"],
    "spring": [r"spring boot", r"spring"],
    ".net": [r"\.net", r"dotnet", r"asp\.net"],
    "laravel": [r"laravel"],
    "rails": [r"ruby on rails", r"rails"],
    "html": [r"html5?"],
    "css": [r"css3?", r"sass", r"scss"],
    "tailwind": [r"tailwind(?:\s*css)?"],
    "graphql": [r"graphql"],
    "rest": [r"rest(?:ful)?(?:\s+apis?)?"],
    "apis": [r"apis?", r"api design"],
    "grpc": [r"grpc"],
    "microservices": [r"micro-?services?"],
    # Data
    "postgresql": [r"postgre(?:s|sql)"],
    "mysql": [r"mysql"],
    "mongodb": [r"mongo(?:db)?"],
    "redis": [r"redis"],
    "elasticsearch": [r"elastic\s?search"],
    "sqlite": [r"sqlite"],
    "snowflake": [r"snowflake"],
    "bigquery": [r"bigquery"],
    "spark": [r"(?:apache\s+)?spark", r"pyspark"],
    "hadoop": [r"hadoop"],
    "kafka": [r"kafka"],
    "airflow": [r"airflow"],
    "dbt": [r"dbt"],
    "etl": [r"etl", r"elt"],
    "pandas": [r"pandas"],
    "numpy": [r"numpy"],
    "tableau": [r"tableau"],
    "power-bi": [r"power\s?bi"],
    "excel": [r"excel"],
    "data-analysis": [r"data analysis", r"data analytics"],
    "data-science": [r"data science"],
    "statistics": [r"statistics", r"statistical"],
    # AI / ML
    "machine-learning": [r"machine[\s-]learning", r"ml"],
    "deep-learning": [r"deep[\s-]learning"],
    "ai": [r"ai", r"artificial intelligence"],
    "llms": [r"llms?", r"large language models?"],
    "generative-ai": [r"generative ai", r"gen\s?ai"],
    "nlp": [r"nlp", r"natural language processing"],
    "computer-vision": [r"computer vision", r"opencv"],
    "pytorch": [r"pytorch"],
    "tensorflow": [r"tensorflow"],
    "keras": [r"keras"],
    "scikit-learn": [r"scikit[\s-]learn", r"sklearn"],
    "langchain": [r"langchain"],
    "hugging-face": [r"hugging\s?face"],
    "mlops": [r"mlops"],
    # Cloud / DevOps
    "docker": [r"docker"],
    "kubernetes": [r"kubernetes", r"k8s"],
    "terraform": [r"terraform"],
    "ansible": [r"ansible"],
    "aws": [r"aws", r"amazon web services"],
    "azure": [r"azure"],
    "gcp": [r"gcp", r"google cloud(?: platform)?"],
    "cloud": [r"cloud"],
    "serverless": [r"serverless", r"lambda"],
    "ci/cd": [r"ci\s?/\s?cd", r"continuous integration", r"continuous delivery"],
    "jenkins": [r"jenkins"],
    "github-actions": [r"github actions"],
    "gitlab": [r"gitlab"],
    "git": [r"git"],
    "linux": [r"linux", r"unix"],
    "nginx": [r"nginx"],
    "devops": [r"devops"],
    "prometheus": [r"prometheus"],
    "grafana": [r"grafana"],
    # Mobile
    "android": [r"android"],
    "ios": [r"ios"],
    "react-native": [r"react native"],
    "flutter": [r"flutter"],
    # Testing
    "pytest": [r"pytest"],
    "jest": [r"jest"],
    "selenium": [r"selenium"],
    "cypress": [r"cypress"],
    "test-automation": [r"test automation", r"automated testing", r"unit testing"],
    # Security
    "cybersecurity": [r"cyber\s?security", r"information security", r"penetration testing"],
    # Ways of working / business
    "agile": [r"agile"],
    "scrum": [r"scrum"],
    "jira": [r"jira"],
    "figma": [r"figma"],
    "ui/ux": [r"ui\s?/\s?ux", r"ux design", r"ui design", r"user experience"],
    "project-management": [r"project management", r"pmp"],
    "product-management": [r"product management"],
    "sap": [r"sap"],
    "salesforce": [r"salesforce"],
    "seo": [r"seo"],
    "digital-marketing": [r"digital marketing"],
}

# ---------------------------------------------------------------------------
#  مهارات غير تقنية — أُضيفت لأن القاموس الأصلي كان برمجياً بالكامل (115 مهارة
#  تقنية) فكان يُسقط مهارات أي مستخدم يعمل خارج البرمجة: مصمّم، مسوّق، محاسب،
#  إداري، معلّم، صحّي… وهذا يجعل المنصة عديمة الفائدة لأكثر مستخدميها العرب.
# ---------------------------------------------------------------------------
DOMAIN_SKILL_ALIASES: dict[str, list[str]] = {
    # ── التصميم والهوية البصرية ──────────────────────────────────────────
    "graphic-design": [r"graphic\s+design", r"graphic\s+designer", r"visual\s+design"],
    "brand-identity": [r"brand\s+identity", r"visual\s+identity", r"corporate\s+identity"],
    "logo-design": [r"logo\s+design", r"logotype"],
    "branding": [r"branding", r"brand\s+management", r"rebranding"],
    "adobe-photoshop": [r"adobe\s+photoshop", r"photoshop"],
    "adobe-illustrator": [r"adobe\s+illustrator", r"illustrator"],
    "adobe-indesign": [r"adobe\s+indesign", r"indesign"],
    "after-effects": [r"after\s+effects"],
    "premiere-pro": [r"premiere\s+pro"],
    "canva": [r"canva"],
    "typography": [r"typograph"],
    "print-production": [r"print\s+production", r"print[-\s]?ready", r"print\s+design"],
    "packaging-design": [r"packaging\s+design", r"packaging"],
    "motion-graphics": [r"motion\s+graphics", r"motion\s+design"],
    "art-direction": [r"art\s+direction", r"art\s+director"],
    "illustration": [r"illustration", r"digital\s+illustration"],
    "video-editing": [r"video\s+editing", r"video\s+editor", r"video\s+production"],
    "photography": [r"photograph", r"photo\s+editing", r"lightroom"],
    "3d-design": [r"\b3d\s+(?:design|modeling|rendering)", r"blender", r"autocad", r"sketchup", r"3ds\s+max"],
    "ui-design": [r"\bui\s+design", r"interface\s+design"],
    "ux-design": [r"\bux\s+design", r"user\s+experience", r"wireframe", r"prototyp"],
    "adobe-creative-suite": [r"creative\s+suite", r"adobe\s+(?:cc|creative\s+cloud)"],
    # ── التسويق ───────────────────────────────────────────────────────────
    "social-media-management": [r"social\s+media\s+(?:management|manager)", r"community\s+management"],
    "social-media-marketing": [r"social\s+media\s+marketing", r"social\s+media"],
    "content-marketing": [r"content\s+marketing", r"content\s+creation", r"content\s+strategy"],
    "copywriting": [r"copy\s?writing", r"copywriter", r"content\s+writing"],
    "google-ads": [r"google\s+ads", r"adwords", r"google\s+analytics", r"\bga4\b"],
    "facebook-ads": [r"facebook\s+ads", r"meta\s+ads", r"instagram\s+ads"],
    "email-marketing": [r"email\s+marketing", r"mailchimp", r"newsletter"],
    "marketing-strategy": [r"marketing\s+strategy", r"marketing\s+plan", r"marketing\s+campaign"],
    "market-research": [r"market\s+research", r"competitor\s+analysis"],
    "influencer-marketing": [r"influencer\s+marketing", r"influencer"],
    "media-buying": [r"media\s+buying", r"media\s+planning"],
    "public-relations": [r"public\s+relations", r"\bpr\b"],
    "marketing-materials": [r"marketing\s+materials", r"promotional\s+materials", r"advertising\s+materials"],
    "event-management": [r"event\s+management", r"event\s+planning"],
    # ── الأعمال والإدارة ──────────────────────────────────────────────────
    "business-development": [r"business\s+development"],
    "operations-management": [r"operations\s+management", r"operational\s+efficiency"],
    "administrative-support": [r"administrative\s+(?:support|work|assistant)", r"office\s+administration"],
    "office-management": [r"office\s+management", r"office\s+manager"],
    "data-entry": [r"data\s+entry"],
    "customer-service": [r"customer\s+service", r"customer\s+support", r"customer\s+satisfaction"],
    "client-relations": [r"client\s+relations", r"client\s+management", r"account\s+management"],
    "executive-assistance": [r"executive\s+(?:assistant|secretary)", r"executive\s+secretary"],
    "documentation": [r"documentation", r"record\s+keeping", r"filing"],
    "reporting": [r"reporting", r"report\s+preparation", r"performance\s+analysis"],
    "negotiation": [r"negotiation"],
    "strategic-planning": [r"strategic\s+planning", r"strategic\s+objectives"],
    "supply-chain": [r"supply\s+chain"],
    "procurement": [r"procurement", r"purchasing"],
    "inventory-management": [r"inventory\s+management"],
    "logistics": [r"logistics", r"shipping\s+and\s+receiving"],
    "quality-assurance": [r"quality\s+assurance", r"quality\s+control", r"\bqaqc\b"],
    "risk-management": [r"risk\s+management"],
    "iso-standards": [r"\biso\s?\d{4,5}\b", r"iso\s+standards"],
    "scheduling": [r"scheduling", r"calendar\s+management"],
    # ── الموارد البشرية ──────────────────────────────────────────────────
    "recruitment": [r"recruit", r"talent\s+acquisition", r"hiring"],
    "onboarding": [r"onboarding", r"new\s+hire"],
    "performance-management": [r"performance\s+management", r"performance\s+(?:review|appraisal)"],
    "hr-policies": [r"hr\s+(?:policies|policy|management|operations)", r"human\s+resources\s+(?:department|management|policies)"],
    "payroll": [r"payroll"],
    "employee-relations": [r"employee\s+relations", r"labor\s+law"],
    "training-development": [r"training\s+and\s+development", r"training\s+of\s+trainers", r"employee\s+training"],
    # ── المحاسبة والمالية ────────────────────────────────────────────────
    "accounting": [r"accounting", r"accountant", r"bookkeeping"],
    "financial-reporting": [r"financial\s+reporting", r"financial\s+statements"],
    "financial-analysis": [r"financial\s+analysis", r"financial\s+analyst"],
    "budgeting": [r"budgeting", r"budget\s+preparation"],
    "forecasting": [r"forecast"],
    "auditing": [r"audit"],
    "taxation": [r"taxation", r"\bvat\b", r"zakat", r"tax\s+compliance"],
    "invoicing": [r"invoic", r"accounts\s+receivable", r"accounts\s+payable"],
    "reconciliation": [r"reconcil"],
    "ifrs": [r"\bifrs\b", r"gaap"],
    "quickbooks": [r"quickbooks"],
    "oracle-erp": [r"oracle"],
    # ── التعليم والتدريب ─────────────────────────────────────────────────
    "teaching": [r"teaching", r"tutor", r"instructor", r"\bteacher\b"],
    "curriculum-development": [r"curriculum", r"lesson\s+plan"],
    "classroom-management": [r"classroom\s+management", r"student\s+assessment"],
    "e-learning": [r"e-?learning", r"online\s+training"],
    "instructional-design": [r"instructional\s+design"],
    # ── الصحة ────────────────────────────────────────────────────────────
    "patient-care": [r"patient\s+care", r"patient\s+safety"],
    "nursing": [r"nursing", r"\bnurse\b"],
    "medical-coding": [r"medical\s+coding", r"\bicd-?10\b"],
    "clinical-research": [r"clinical\s+(?:research|trials?)"],
    "pharmacy": [r"pharmac"],
    "first-aid": [r"first\s+aid", r"\bcpr\b", r"bls\s+certified"],
    "health-safety": [r"health\s+and\s+safety", r"\bhse\b", r"occupational\s+safety"],
    # ── القانون ──────────────────────────────────────────────────────────
    "legal-research": [r"legal\s+research"],
    "contract-drafting": [r"contract\s+(?:drafting|management)", r"legal\s+drafting"],
    "compliance": [r"compliance", r"regulatory"],
    "litigation": [r"litigation", r"legal\s+consult"],
    # ── المبيعات ─────────────────────────────────────────────────────────
    "sales-management": [r"sales\s+management", r"sales\s+strategy"],
    "lead-generation": [r"lead\s+generation", r"prospecting"],
    "b2b-sales": [r"b2b\s+sales", r"business\s+to\s+business"],
    "retail-sales": [r"retail\s+sales", r"point\s+of\s+sale", r"merchandising"],
    "crm": [r"\bcrm\b", r"customer\s+relationship"],
    "upselling": [r"upsell", r"cross[-\s]?sell"],
    # ── الهندسة (غير البرمجية) ───────────────────────────────────────────
    "civil-engineering": [r"civil\s+engineering"],
    "mechanical-engineering": [r"mechanical\s+engineering"],
    "electrical-engineering": [r"electrical\s+engineering"],
    "hvac": [r"\bhvac\b"],
    "maintenance": [r"preventive\s+maintenance", r"maintenance\s+(?:management|planning)"],
    "safety-standards": [r"safety\s+standards", r"safety\s+procedures"],
    # ── مهارات شخصية (كانت مُسقطة تماماً) ────────────────────────────────
    "communication": [r"communication\s+skills", r"effective\s+communication"],
    "teamwork": [r"teamwork", r"team\s+collaboration", r"cross[-\s]?functional\s+teams"],
    "leadership": [r"leadership", r"team\s+leadership"],
    "time-management": [r"time\s+management", r"meeting\s+deadlines"],
    "problem-solving": [r"problem\s+solving"],
    "critical-thinking": [r"critical\s+thinking"],
    "adaptability": [r"adaptability", r"flexibility"],
    "attention-to-detail": [r"attention\s+to\s+detail", r"detail[-\s]?oriented"],
    "presentation-skills": [r"presentation\s+skills", r"public\s+speaking"],
    "creativity": [r"creativity", r"creative\s+thinking"],
    "working-under-pressure": [r"under\s+pressure", r"fast[-\s]?paced"],
    "multitasking": [r"multi[-\s]?tasking"],
    "microsoft-office": [r"microsoft\s+office", r"ms\s+office", r"\bmsword\b"],
    "microsoft-powerpoint": [r"\bpowerpoint\b", r"ms\s+powerpoint"],
    "microsoft-outlook": [r"\boutlook\b"],
}

# دمج إضافي (لا يُلغي أي مهارة قائمة)
for _canon, _aliases in DOMAIN_SKILL_ALIASES.items():
    SKILL_ALIASES.setdefault(_canon, [])
    for _alias in _aliases:
        if _alias not in SKILL_ALIASES[_canon]:
            SKILL_ALIASES[_canon].append(_alias)

# ---------------------------------------------------------------------------
#  مرادفات عربية — المنصة عربية لكن كل الأنماط كانت إنجليزية، فسيرة عربية
#  صحيحة تماماً كانت تُخرج صفر مهارات. (الحدود \b لا تعمل مع العربية، لذلك
#  نعتمد على الجذر مع مسافة اختيارية.)
# ---------------------------------------------------------------------------
ARABIC_SKILL_ALIASES: dict[str, list[str]] = {
    "graphic-design": [r"تصميم\s*جرافيك", r"التصميم\s*الجرافيكي", r"مصمم\s*جرافيك"],
    "brand-identity": [r"هوية\s*بصرية", r"الهوية\s*البصرية", r"هوية\s*الشركة", r"هوية\s*تجارية"],
    "logo-design": [r"تصميم\s*شعار", r"الشعارات", r"شعار\s*تجاري"],
    "branding": [r"العلامة\s*التجارية", r"بناء\s*العلامة", r"إدارة\s*العلامة"],
    "adobe-photoshop": [r"فوتوشوب"],
    "adobe-illustrator": [r"إليستريتور", r"اليستريتور"],
    "after-effects": [r"أفتر\s*إفكت", r"موشن\s*جرافيك"],
    "social-media-marketing": [r"وسائل\s*التواصل\s*الاجتماعي", r"سوشيال\s*ميديا", r"التسويق\s*الرقمي"],
    "social-media-management": [r"إدارة\s*حسابات", r"إدارة\s*منصات\s*التواصل"],
    "copywriting": [r"كتابة\s*المحتوى", r"كتابة\s*الإعلانات", r"صياغة\s*المحتوى"],
    "content-marketing": [r"تسويق\s*المحتوى", r"إنتاج\s*المحتوى"],
    "market-research": [r"دراسة\s*السوق", r"بحوث\s*السوق", r"تحليل\s*المنافسين"],
    "marketing-strategy": [r"الخطة\s*التسويقية", r"الاستراتيجية\s*التسويقية", r"الحملات\s*التسويقية"],
    "project-management": [r"إدارة\s*المشاريع", r"إدارة\s*المشروعات"],
    "business-development": [r"تطوير\s*الأعمال", r"تطوير\s*الاعمال"],
    "operations-management": [r"إدارة\s*العمليات", r"العمليات\s*التشغيلية"],
    "administrative-support": [r"أعمال\s*إدارية", r"الاعمال\s*الادارية", r"السكرتارية\s*الإدارية"],
    "office-management": [r"إدارة\s*المكتب", r"إدارة\s*المكاتب"],
    "data-entry": [r"إدخال\s*البيانات"],
    "customer-service": [r"خدمة\s*العملاء", r"دعم\s*العملاء", r"رضا\s*العملاء"],
    "client-relations": [r"علاقات\s*العملاء", r"إدارة\s*العملاء"],
    "executive-assistance": [r"سكرتير\s*تنفيذي", r"السكرتارية", r"مساعد\s*تنفيذي"],
    "documentation": [r"الأرشفة", r"المحفوظات", r"حفظ\s*المستندات"],
    "reporting": [r"إعداد\s*التقارير", r"التقارير\s*الإدارية"],
    "strategic-planning": [r"التخطيط\s*الاستراتيجي"],
    "negotiation": [r"التفاوض", r"المفاوضات"],
    "procurement": [r"المشتريات", r"التوريد"],
    "inventory-management": [r"إدارة\s*المخزون", r"الجرد"],
    "logistics": [r"اللوجستيات", r"الشحن\s*والتخليص"],
    "quality-assurance": [r"ضبط\s*الجودة", r"ضمان\s*الجودة", r"مراقبة\s*الجودة"],
    "health-safety": [r"الصحة\s*والسلامة", r"السلامة\s*المهنية"],
    "recruitment": [r"التوظيف", r"استقطاب\s*الكفاءات", r"الاستقطاب"],
    "payroll": [r"الرواتب", r"مسير\s*الرواتب"],
    "training-development": [r"التدريب", r"تدريب\s*الموظفين", r"تطوير\s*الموظفين"],
    "performance-management": [r"تقييم\s*الأداء", r"إدارة\s*الأداء"],
    "accounting": [r"محاسب", r"المحاسبة", r"مسك\s*الدفاتر"],
    "financial-reporting": [r"التقارير\s*المالية", r"القوائم\s*المالية"],
    "financial-analysis": [r"التحليل\s*المالي"],
    "budgeting": [r"إعداد\s*الميزانية", r"الميزانيات"],
    "auditing": [r"المراجعة\s*الداخلية", r"التدقيق"],
    "taxation": [r"الضرائب", r"ضريبة\s*القيمة\s*المضافة", r"الزكاة"],
    "invoicing": [r"الفواتير", r"التحصيل", r"المدينون", r"الدائنون"],
    "teaching": [r"التدريس", r"معلم", r"مدرّس", r"مدرس"],
    "curriculum-development": [r"المناهج", r"إعداد\s*الدروس"],
    "e-learning": [r"التعليم\s*عن\s*بعد", r"التعليم\s*الإلكتروني"],
    "nursing": [r"التمريض", r"ممرض"],
    "patient-care": [r"رعاية\s*المرضى"],
    "pharmacy": [r"الصيدلة", r"صيدلي"],
    "legal-research": [r"البحث\s*القانوني", r"الاستشارات\s*القانونية"],
    "contract-drafting": [r"صياغة\s*العقود", r"إعداد\s*العقود"],
    "compliance": [r"الالتزام\s*التنظيمي", r"الامتثال"],
    "sales-management": [r"إدارة\s*المبيعات", r"المبيعات"],
    "lead-generation": [r"جلب\s*العملاء", r"توليد\s*العملاء\s*المحتملين"],
    "crm": [r"إدارة\s*علاقات\s*العملاء"],
    "microsoft-office": [r"أوفيس", r"مايكروسوفت\s*أوفيس"],
    "excel": [r"إكسل", r"اكسل"],
    "communication": [r"مهارات\s*التواصل", r"التواصل\s*الفعال"],
    "teamwork": [r"العمل\s*الجماعي", r"العمل\s*بروح\s*الفريق"],
    "leadership": [r"القيادة", r"مهارات\s*القيادة"],
    "time-management": [r"إدارة\s*الوقت", r"الالتزام\s*بالمواعيد"],
    "problem-solving": [r"حل\s*المشكلات", r"حل\s*المشاكل"],
    "critical-thinking": [r"التفكير\s*النقدي"],
    "creativity": [r"الإبداع", r"الابداع", r"التفكير\s*الإبداعي"],
    "attention-to-detail": [r"الاهتمام\s*بالتفاصيل", r"الدقة\s*في\s*التفاصيل"],
    "presentation-skills": [r"مهارات\s*العرض", r"العرض\s*والتقديم"],
    "working-under-pressure": [r"العمل\s*تحت\s*الضغط"],
    "adaptability": [r"المرونة", r"القدرة\s*على\s*التكيف"],
    "data-analysis": [r"تحليل\s*البيانات"],
}

for _canon, _aliases in ARABIC_SKILL_ALIASES.items():
    SKILL_ALIASES.setdefault(_canon, [])
    for _alias in _aliases:
        if _alias not in SKILL_ALIASES[_canon]:
            SKILL_ALIASES[_canon].append(_alias)

_B = r"(?<![A-Za-z0-9_])"
_E = r"(?![A-Za-z0-9_])"
_SKILL_PATTERNS = {
    canon: re.compile("|".join(f"{_B}(?:{a}){_E}" for a in aliases), re.IGNORECASE)
    for canon, aliases in SKILL_ALIASES.items()
}
# Reverse map used to normalise free-form skill strings (e.g. from the job
# portals or the profile form) onto the same canonical names.
_ALIAS_EXACT = {}
for _canon, _aliases in SKILL_ALIASES.items():
    _ALIAS_EXACT[_canon] = _canon
    for _a in _aliases:
        if re.fullmatch(r"[a-z0-9 .+#/\-]+", _a):
            _ALIAS_EXACT[_a] = _canon


def canonical_skill(skill: str) -> str:
    """Normalise a skill string onto the taxonomy's canonical name when possible."""
    s = (skill or "").strip().lower()
    if not s:
        return ""
    if s in _ALIAS_EXACT:
        return _ALIAS_EXACT[s]
    spaced = s.replace("-", " ").replace("_", " ")
    if spaced in _ALIAS_EXACT:
        return _ALIAS_EXACT[spaced]
    for canon, pat in _SKILL_PATTERNS.items():
        if pat.fullmatch(s) or pat.fullmatch(spaced):
            return canon
    return s


def extract_skills(text: str) -> dict[str, int]:
    """Return {canonical_skill: occurrence_count} for every taxonomy skill in text."""
    counts: dict[str, int] = {}
    if not text:
        return counts
    for canon, pat in _SKILL_PATTERNS.items():
        n = len(pat.findall(text))
        if n:
            counts[canon] = n
    # "react native" also matches "react"; keep both but don't double count
    # "javascript" just because "js" appears inside "node.js".
    if "node.js" in counts and "javascript" in counts:
        js_only = len(re.findall(rf"{_B}(?:javascript|ecmascript){_E}", text, re.I))
        bare_js = len(re.findall(rf"(?<![A-Za-z0-9_.])js{_E}", text, re.I))
        if js_only + bare_js == 0:
            counts.pop("javascript")
    return counts


# ---------------------------------------------------------------------------
#  إصلاح النص المكسور من استخراج PDF
#  ملفات PDF كثيرة تُخرج الكلمة مقطوعة: "Marketi ng" و"Afte r Effects" — فيفشل
#  أي مطابقة. نُعيد وصلها فقط عندما تكون الكلمة الناتجة مهارة معروفة.
# ---------------------------------------------------------------------------
_VOCAB_WORDS: set[str] = set()
for _aliases in SKILL_ALIASES.values():
    for _a in _aliases:
        _plain = _a.lower().replace(r"[\s-]", " ").replace(r"\s", " ")
        _plain = re.sub(r"[^a-z ]", " ", _plain)
        for _w in _plain.split():
            if len(_w) >= 3:
                _VOCAB_WORDS.add(_w)

_SPLIT_WORD_RE = re.compile(r"\b([A-Za-z]{2,})\s+([a-z]{1,4})\b")


def repair_text(text: str, passes: int = 3) -> str:
    """يعيد وصل الكلمات المقطوعة: 'Marketi ng' → 'Marketing'، 'Afte r' → 'After'."""
    if not text:
        return text
    for _ in range(passes):
        def _join(match: re.Match) -> str:
            head, tail = match.group(1), match.group(2)
            return head + tail if (head + tail).lower() in _VOCAB_WORDS else match.group(0)

        updated = _SPLIT_WORD_RE.sub(_join, text)
        if updated == text:
            break
        text = updated
    return text


# ---------------------------------------------------------------------------
# Section detection
# ---------------------------------------------------------------------------

_SECTION_HEADERS = {
    "summary": r"(?:professional\s+)?(?:summary|profile|about(?:\s+me)?|objective|career\s+objective"
               r"|نبذة(?:\s+عني)?|الملخص(?:\s+المهني)?|ملخص|الهدف(?:\s+الوظيفي)?)",
    "experience": r"(?:(?:professional|work|relevant|employment|career)\s+)?(?:experience|history)"
                  r"|employment|work\s+history|الخبرات?(?:\s+العملية|\s+المهنية)?|الخبرة|الخبرات\s+العملية",
    "education": r"education(?:al\s+background)?|academic(?:\s+background)?|qualifications"
                 r"|التعليم|المؤهلات(?:\s+العلمية)?|المؤهل\s+العلمي|الدراسة",
    "skills": r"(?:technical\s+|core\s+|key\s+)?(?:skills|competencies|technologies|tech\s+stack|tools)"
              r"|المهارات(?:\s+التقنية)?|المهارات\s+الفنية",
    "projects": r"(?:personal\s+|selected\s+|key\s+)?projects|المشاريع|مشاريع",
    "certifications": r"certifications?|certificates|courses|licenses|الشهادات|الدورات(?:\s+التدريبية)?",
    "languages": r"languages|اللغات",
    "other": r"publications|awards|honou?rs|volunteer(?:ing)?|interests|hobbies|references"
             r"|المنشورات|الجوائز|التطوع|الهوايات|المراجع",
}
_HEADER_RE = {
    name: re.compile(rf"^\s*[#*\-•\d.\s]*(?:{pat})\s*[:：\-–]?\s*$", re.IGNORECASE)
    for name, pat in _SECTION_HEADERS.items()
}
_INLINE_HEADER_RE = {
    name: re.compile(rf"^\s*[#*•\s]*(?:{pat})\s*[:：]\s*(.+)$", re.IGNORECASE)
    for name, pat in _SECTION_HEADERS.items()
}


def split_sections(text: str) -> dict[str, str]:
    """Split CV text into {section_name: body}. Text before any header is 'header'."""
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.split("\n"):
        stripped = line.strip()
        inline = next(((name, rx.match(stripped)) for name, rx in _INLINE_HEADER_RE.items() if rx.match(stripped)), None)
        if inline:
            current, match = inline
            sections.setdefault(current, []).append(match.group(1))
            continue
        matched = None
        if 0 < len(stripped) <= 45:
            for name, rx in _HEADER_RE.items():
                if rx.match(stripped):
                    matched = name
                    break
        if matched:
            current = matched
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_RX = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
def _date_rx(m: str, n: str, y: str) -> str:
    """'Mar 2021', '03/2021', '2021' with named groups for month-name, month-number, year."""
    return rf"(?:(?P<{m}>{_MONTH_RX})\s+|(?P<{n}>\d{{1,2}})\s*[/.\-]\s*)?(?P<{y}>(?:19|20)\d{{2}})"


_START = _date_rx("sm", "sn", "sy")
_END_DATE = _date_rx("em", "en", "ey")
_PRESENT_RX = r"(?P<present>present|current(?:ly)?|now|today|ongoing|to\s+date|الآن|حتى\s+الآن|حاليا|حاليًا|حالياً|الحاضر|الان)"
_RANGE_RE = re.compile(
    rf"{_START}\s*(?:-|–|—|to|until|till|إلى|الى|حتى)\s*(?:{_END_DATE}|{_PRESENT_RX})",
    re.IGNORECASE,
)

_EXPLICIT_YEARS_RES = [
    re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:professional\s+|industry\s+|work\s+|hands[\s-]on\s+|relevant\s+|total\s+)?experience", re.I),
    re.compile(r"experience\s+(?:of\s+)?(?:over\s+|more\s+than\s+)?(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I),
    re.compile(r"(\d{1,2})\s*\+?\s*(?:سنوات|سنة|عام|أعوام|اعوام)\s*(?:من\s*)?(?:ال)?خبر", re.I),
    re.compile(r"خبرة\s*(?:تزيد\s*عن|أكثر\s*من|اكثر\s*من)?\s*(\d{1,2})\s*\+?\s*(?:سنوات|سنة|عام|أعوام|اعوام)", re.I),
]

_ROLE_WORDS = re.compile(
    r"\b(engineer|developer|scientist|analyst|manager|designer|consultant|architect|specialist"
    r"|administrator|director|officer|accountant|teacher|nurse|technician|programmer|researcher"
    r"|intern|coordinator|executive|strategist|marketer|lead|devops|sre|tester|writer|product owner)s?\b"
    r"|مهندس|مطور|مبرمج|محلل|مدير|مصمم|مستشار|أخصائي|اخصائي|باحث|محاسب|معلم|فني",
    re.IGNORECASE,
)
_DEGREE_RE = re.compile(
    r"\b(ph\.?\s?d|doctorate|master'?s?|m\.?\s?sc|msc|m\.?\s?eng|mba|m\.?a\.|bachelor'?s?|b\.?\s?sc|bsc|b\.?\s?eng"
    r"|b\.?a\.|b\.?tech|m\.?tech|diploma|associate degree)\b|دكتوراه|ماجستير|بكالوريوس|دبلوم|ليسانس",
    re.IGNORECASE,
)
_SPOKEN_LANGS = {
    "English": r"english|الإنجليزية|الانجليزية|الإنكليزية",
    "Arabic": r"arabic|العربية",
    "Danish": r"danish|dansk|الدنماركية",
    "German": r"german|deutsch|الألمانية|الالمانية",
    "French": r"french|français|الفرنسية",
    "Spanish": r"spanish|español|الإسبانية|الاسبانية",
    "Italian": r"italian|الإيطالية",
    "Swedish": r"swedish|السويدية",
    "Norwegian": r"norwegian|النرويجية",
    "Dutch": r"dutch|الهولندية",
    "Turkish": r"turkish|التركية",
    "Russian": r"russian|الروسية",
    "Chinese": r"chinese|mandarin|الصينية",
    "Japanese": r"japanese|اليابانية",
    "Hindi": r"hindi|الهندية",
    "Urdu": r"urdu|الأردية",
    "Portuguese": r"portuguese|البرتغالية",
}
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+|00)?\d[\d\s().\-]{7,}\d")


def _month_index(month_name: str | None, month_num: str | None, year: str, default: int) -> int:
    m = default
    if month_name:
        m = _MONTHS.get(month_name[:3].lower(), default)
    elif month_num and 1 <= int(month_num) <= 12:
        m = int(month_num)
    return int(year) * 12 + (m - 1)


def estimate_years_from_ranges(text: str, today: date | None = None) -> float:
    """Sum non-overlapping employment date ranges (in years)."""
    today = today or date.today()
    now_idx = today.year * 12 + (today.month - 1)
    intervals = []
    for m in _RANGE_RE.finditer(text):
        start = _month_index(m.group("sm"), m.group("sn"), m.group("sy"), 1)
        if m.group("present"):
            end = now_idx
        else:
            end = _month_index(m.group("em"), m.group("en"), m.group("ey"), 1)
        if end < start or start > now_idx:
            continue
        intervals.append((start, min(end, now_idx)))
    if not intervals:
        return 0.0
    intervals.sort()
    merged = [list(intervals[0])]
    for s, e in intervals[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum(e - s for s, e in merged)
    return round(min(months / 12.0, 45.0), 1)


def _explicit_years(text: str) -> int | None:
    found = []
    for rx in _EXPLICIT_YEARS_RES:
        for m in rx.finditer(text):
            try:
                n = int(m.group(1))
            except (TypeError, ValueError):
                continue
            if 0 < n <= 45:
                found.append(n)
    return max(found) if found else None


def _seniority_for(years: float | None, title: str) -> str:
    t = (title or "").lower()
    if re.search(r"\b(principal|staff|head of|director|lead|architect)\b|قائد|رئيس", t):
        return "lead"
    if re.search(r"\b(senior|sr\.?)\b|أول|خبير", t):
        return "senior"
    if re.search(r"\b(junior|jr\.?|intern|trainee|graduate|entry)\b|مبتدئ|متدرب", t):
        return "junior"
    if years is None:
        return ""
    if years < 2:
        return "junior"
    if years < 5:
        return "middle"
    if years < 9:
        return "senior"
    return "lead"


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip(" \t-–—•|*·:")


def _guess_title(sections: dict[str, str], lines: list[str]) -> str:
    def pick(candidates):
        for raw in candidates:
            line = _clean_line(raw)
            if not line or "@" in line or len(line) > 130 or _HEADER_RE["experience"].match(line):
                continue
            # نُزيل النطاقات الزمنية أولاً: السطور الحقيقية للمسمّى تحمل تواريخ،
            # وكان رفضها بسبب وجود التاريخ يُفرغ المسمّى الوظيفي تماماً.
            stripped = re.sub(r"\(?(?:19|20)\d{2}.*$", "", line)
            # وبقايا تواريخ بصيغة شهر/سنة أو يوم/شهر تُترك كذيل مشوّه (", 02/")
            stripped = re.sub(r"[\s,|()–—-]*\d{1,2}/\d{0,4}.*$", "", stripped)
            stripped = stripped.strip(" \t-–—|,")
            if not stripped:
                continue
            parts = [p.strip() for p in re.split(r"\s[|•·–—-]\s|\s{2,}|\|", stripped) if p.strip()]
            for part in parts or [stripped]:
                if _ROLE_WORDS.search(part) and len(part) <= 70:
                    return _clean_line(part)
        return ""

    title = pick(lines[:10])
    if not title and sections.get("experience"):
        title = pick(sections["experience"].split("\n")[:14])
    return title


def _guess_name(lines: list[str]) -> str:
    for raw in lines[:5]:
        line = _clean_line(raw)
        if not line or "@" in line or re.search(r"\d", line):
            continue
        if _ROLE_WORDS.search(line) or any(rx.match(line) for rx in _HEADER_RE.values()):
            continue
        words = line.split()
        if 2 <= len(words) <= 5 and len(line) <= 50:
            return line
    return ""


def _first_paragraph(text: str, limit: int = 500) -> str:
    para = re.split(r"\n\s*\n", text.strip())[0] if text.strip() else ""
    para = re.sub(r"\s+", " ", para).strip()
    return (para[: limit - 1] + "…") if len(para) > limit else para


_KNOWN_LOCATIONS = [
    # Remote
    r"remote|عن بُعد|عن بعد|work from home|telecommute",
    # Arab countries / cities
    r"riyadh|الرياض", r"jeddah|جدة", r"dammam|الدمام", r"saudi arabia|السعودية|المملكة العربية السعودية|ksa",
    r"dubai|دبي", r"abu dhabi|أبو ظبي|ابوظبي", r"uae|الإمارات|الامارات",
    r"cairo|القاهرة", r"alexandria|الإسكندرية|الاسكندرية", r"egypt|مصر",
    r"amman|عمان", r"jordan|الأردن|الاردن",
    r"doha|الدوحة", r"qatar|قطر",
    r"kuwait|الكويت", r"manama|المنامة", r"bahrain|البحرين", r"muscat|مسقط", r"oman|عمان|سلطنة عمان",
    r"beirut|بيروت", r"lebanon|لبنان",
    # Europe / Nordic / International
    r"copenhagen|københavn|كوبنهاغن", r"aarhus|århus|آرهوس", r"odense|أودنسه", r"aalborg|ألبورغ", r"denmark|danmark|الدنمارك",
    r"london|لندن", r"manchester|مانشستر", r"united kingdom|uk|بريطانيا|المملكة المتحدة",
    r"berlin|برلين", r"munich|münchen|ميونخ", r"frankfurt|فرانكفورت", r"germany|deutschland|ألمانيا",
    r"amsterdam|أمستردام", r"netherlands|هولندا",
    r"paris|باريس", r"france|فرنسا",
    r"stockholm|ستوكهولم", r"sweden|السويد",
    r"oslo|أوسلو", r"norway|النرويج",
    r"dublin|دبلن", r"ireland|أيرلندا|ايرلندا",
    r"zurich|zürich|زيورخ", r"switzerland|سويسرا",
    r"new york|نيويورك", r"san francisco|سان فرانسيسكو", r"california|كاليفورنيا", r"united states|usa|أمريكا|الولايات المتحدة",
    r"toronto|تورونتو", r"vancouver|فانكوفر", r"canada|كندا",
]

def _guess_location(sections: dict[str, str], lines: list[str]) -> str:
    # First search header lines
    header_scope = (sections.get("header", "") or "\n".join(lines[:10])).lower()
    for loc_pat in _KNOWN_LOCATIONS:
        m = re.search(rf"\b(?:{loc_pat})\b", header_scope, re.IGNORECASE)
        if m:
            clean = m.group(0).strip()
            # If comma separated like "Copenhagen, Denmark"
            for line in header_scope.split("\n"):
                if m.group(0) in line:
                    parts = [p.strip() for p in re.split(r"[|•·–—,]", line) if p.strip()]
                    for p in parts:
                        if m.group(0) in p.lower() and len(p) <= 40 and "@" not in p:
                            return p.title()
            return clean.title()
    return ""


def build_suggested_queries(title: str, skills: list[str]) -> list[str]:
    queries: list[str] = []
    if title:
        short = re.sub(r"\b(senior|junior|sr\.?|jr\.?|lead|principal|staff)\b", "", title, flags=re.I)
        short = _clean_line(re.sub(r"\s+", " ", short))
        for q in (short, title):
            if q and q.lower() not in {x.lower() for x in queries}:
                queries.append(q)
    generic = {"ai", "apis", "rest", "git", "cloud", "linux", "agile", "scrum", "jira", "excel", "sql", "html", "css"}
    strong = [s for s in skills if s not in generic]
    for s in strong[:4]:
        q = s.replace("-", " ")
        if q.lower() not in {x.lower() for x in queries}:
            queries.append(q)
    if len(strong) >= 2:
        queries.append(f"{strong[0].replace('-', ' ')} {strong[1].replace('-', ' ')}")
    return queries[:7]


def parse_cv(text: str, today: date | None = None) -> dict:
    """Turn raw CV text into a structured, JSON-serialisable profile."""
    text = (text or "").translate(_ARABIC_DIGITS)
    warnings: list[str] = []
    if len(text.strip()) < 80:
        warnings.append(
            "Very little text could be extracted. If this is a scanned/image PDF, "
            "upload a text-based PDF or a DOCX instead."
        )

    # إصلاح كلمات فكّها استخراج PDF قبل أي مطابقة أو استخراج
    text = repair_text(text)
    sections = split_sections(text)
    lines = [l for l in text.split("\n") if l.strip()]

    # Skills: weight mentions in the skills section higher.
    counts = extract_skills(text)
    for skill, n in extract_skills(sections.get("skills", "")).items():
        counts[skill] = counts.get(skill, 0) + n
    skills = [s for s, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    # Experience
    explicit = _explicit_years(text)
    exp_text = sections.get("experience", "")
    if not exp_text:
        exp_text = "\n".join(l for l in lines if not _DEGREE_RE.search(l))
    from_ranges = estimate_years_from_ranges(exp_text, today)
    if explicit is not None:
        years, source = float(explicit), "explicit"
    elif from_ranges > 0:
        years, source = from_ranges, "date_ranges"
    else:
        years, source = None, None

    title = _guess_title(sections, lines)

    edu_lines = []
    for l in (sections.get("education", "") or text).split("\n"):
        if _DEGREE_RE.search(l):
            cl = _clean_line(l)
            if cl and cl not in edu_lines:
                edu_lines.append(cl[:160])
        if len(edu_lines) >= 2:
            break

    lang_section = sections.get("languages", "")
    languages = []
    for name, pat in _SPOKEN_LANGS.items():
        language_name = rf"(?<![A-Za-z])(?:{pat})(?![A-Za-z])"
        if lang_section:
            found = re.search(language_name, lang_section, re.I)
        else:
            # Dataset names and countries do not prove spoken proficiency.
            proficiency = r"(?:native|fluent|bilingual|professional working proficiency|full professional proficiency|working proficiency|mother tongue|بطلاقة|اللغة الأم|اللغة الام|لغة أم|لغة ام)"
            found = re.search(rf"{proficiency}\s+(?:in\s+)?{language_name}|{language_name}\s*[:(\-]?\s*{proficiency}", text, re.I)
        if found:
            languages.append(name)
    if not languages:
        warnings.append("Spoken languages were not confirmed. Add a Languages section or declare proficiency in your profile.")

    email_m = _EMAIL_RE.search(text)
    email = email_m.group(0) if email_m else ""
    phone_m = _PHONE_RE.search(sections.get("header", "") or "\n".join(lines[:8]))
    phone = _clean_line(phone_m.group(0)) if phone_m else ""

    summary = _first_paragraph(sections.get("summary", ""))
    location = _guess_location(sections, lines)

    return {
        "name": _guess_name(lines),
        "email": email,
        "phone": phone,
        "title": title,
        "location": location,
        "experience_years": int(round(years)) if years is not None else None,
        "experience_source": source,
        "seniority": _seniority_for(years, title),
        "skills": skills,
        "skill_counts": counts,
        "education": "; ".join(edu_lines),
        "languages": languages,
        "summary": summary,
        "sections_found": sorted(k for k in sections if k != "header"),
        "suggested_queries": build_suggested_queries(title, skills),
        "text_chars": len(text),
        "warnings": warnings,
    }
