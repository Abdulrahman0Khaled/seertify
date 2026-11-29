# Bilingual rendering

The canonical content stores language separately from content. Arabic and English can coexist in a field. UI direction follows the selected editing language; mixed-direction runs must not reorder dates, email addresses, phone numbers, URLs or technical acronyms.

DOCX output sets RTL paragraph/run properties and language metadata for Arabic. Mixed Latin/Arabic runs use direction-aware output to retain URLs, dates, numbers and technical terms. Focused tests cover text read-back and mixed-script cases; latest visual browser run predates recent UI changes and review in desktop word processors remains open. Text read-back does not prove visual fidelity or ATS compatibility.

PDF conversion is optional and requires a configured private Gotenberg endpoint or LibreOffice binary. Neither converter was exercised end to end here. No scanned-PDF OCR, cross-platform font parity, or PDF visual quality is claimed until measured with synthetic Arabic, English and mixed-language samples.
