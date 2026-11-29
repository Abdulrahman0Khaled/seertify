# Template system

The data model is independent of presentation. Initial export should favor a single-column, editable, ATS-readable DOCX with semantic headings. Templates are named and versioned separately from resume content; changing a template must not rewrite stored facts.

Six implemented single-column DOCX styles are exposed: ATS Classic, Modern Clean, Executive, Graduate, Technical, and Arabic Professional. They share a canonical document model and editable output. This naming and structure do not certify compatibility with every ATS. DOCX text read-back and RTL/mixed-script checks exist; visual review in Word-compatible applications and across installed fonts remains open.

PDF rendering is conditional on a configured private Gotenberg endpoint or an available LibreOffice binary. No arbitrary HTML-to-URL rendering, template expressions from user content, or public export URLs. docxtpl is not selected; its LGPL-2.1 license and unsandboxed Jinja template execution would require separate licensing and SSTI review. A PDF converter was not installed or exercised end to end in this workspace.
