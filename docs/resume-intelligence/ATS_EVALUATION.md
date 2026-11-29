# ATS evaluation

ATS checks report observable document properties, not a universal ATS score. A parser score must never be presented as a hiring probability.

Evaluate exported documents by extracting their text independently and checking: contact details as literal text; heading and section order; dates; employer/title association; bullet order; language; reading order; Unicode replacement/cid artifacts; and coverage of job terms that are actually supported by evidence. Report unsupported job requirements as gaps. Never stuff keywords.

DOCX should use a simple reading order and semantic headings. PDF output is available only through an explicitly configured private Gotenberg service or installed LibreOffice and only after PDF text extraction/round-trip checks. Neither converter was exercised end to end. Multi-column layouts, icons-only contact details and graphics-only text are not accepted without specific evidence that extraction remains correct.

There is no calibrated external ATS benchmark in this repository. Establish a human-reviewed synthetic benchmark before setting numeric quality thresholds.
