"""Visual reconstruction and local exports using the existing resume services.

Source bytes remain in ResumeStore. Geometry and text refer to stable element
IDs, never to arbitrary screen pixels. External OCR uses the existing budgeted
Gemini PDF path only when explicitly selected for that upload.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import html
import io
import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import unicodedata
from pathlib import Path

from resume_documents import DocumentError, MAX_SOURCE_BYTES, ingest_document, _artifact_text

_SLOTS = threading.BoundedSemaphore(2)
_ROOT = Path(__file__).resolve().parent
_IMAGES = {"png", "jpg", "jpeg", "webp"}


def _worker(payload, render=False):
    if not _SLOTS.acquire(blocking=False):
        raise DocumentError("Document processing is busy.",429,"DOCUMENT_BUSY")
    try:
        command = [sys.executable, str(_ROOT / ("studio_documents.py" if render else "studio_processing.py"))]
        if render:
            command.append("--render-worker")
        worker_env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"LANG":"C.UTF-8",
                    "LC_ALL":"C.UTF-8","OMP_THREAD_LIMIT":"1"}
        # A queued canonical render already owns an isolated process group.
        # Keep its renderer child in that group so cancellation or a dead
        # supervisor cannot leave expensive descendants running independently.
        inherited_group = render and os.environ.get("STUDIO_RENDER_CHILD") == "1"
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=not inherited_group,env=worker_env)
        try:
            output,_ = proc.communicate(json.dumps(payload,ensure_ascii=False,allow_nan=False).encode(),timeout=55)
        except subprocess.TimeoutExpired:
            if inherited_group:
                proc.kill()
            else:
                os.killpg(proc.pid,signal.SIGKILL)
            proc.communicate()
            raise DocumentError("Document processing timed out.",422,"DOCUMENT_TIMEOUT") from None
        if proc.returncode or len(output)>30_000_000:
            raise DocumentError("Document exceeded processing limits.",422,"DOCUMENT_RESOURCE_LIMIT")
        try:
            result=json.loads(output)
        except (ValueError,UnicodeError):
            raise DocumentError("Document processing failed.",422,"DOCUMENT_PROCESSING_FAILED") from None
        if result.get("error"):
            code=result["error"]
            message=("A text block extends outside its page. Move or split the paragraph, or add a page before exporting."
                     if code=="LAYOUT_OVERFLOW" else "Document processing failed; check OCR dependencies and file readability.")
            raise DocumentError(message,
                                503 if code in {"LOCAL_OCR_UNAVAILABLE","RENDERER_UNAVAILABLE"} else 422,code)
        return result
    finally:
        _SLOTS.release()


def import_studio_document(blob, filename, *, processing_mode="local", ocr_service=None,
                           user_id="", reconstruction="professional", language_hint="auto"):
    if not isinstance(blob,bytes) or not blob:
        raise DocumentError("Choose a nonempty document.",400,"EMPTY_DOCUMENT")
    if len(blob)>MAX_SOURCE_BYTES:
        raise DocumentError("Document exceeds 5 MB.",413,"DOCUMENT_TOO_LARGE")
    if reconstruction not in {"original","professional","ats"} or processing_mode not in {"local","auto","external"}:
        raise DocumentError("Unsupported reconstruction or processing mode.")
    filename=Path(str(filename).replace("\\","/")).name[:120]
    ext=Path(filename).suffix.lower().lstrip(".")
    geometry={"pages":[]}
    usage={"charged":False}
    if ext in _IMAGES or ext=="pdf":
        if ext=="pdf" and not blob.startswith(b"%PDF-"):
            raise DocumentError("File signature does not match PDF.",415,"TYPE_MISMATCH")
        # Images are decoded only in the bounded subprocess, including external uploads.
        if processing_mode=="external" and ocr_service is None:
            raise DocumentError("External OCR is not configured.",503,"OCR_NOT_CONFIGURED")
        if processing_mode=="external" and ext in _IMAGES:
            # Reuse native-document transport, not a text-only model. Decode in a worker.
            converted=_worker({"blob":base64.b64encode(blob).decode(),"extension":ext,"convert_pdf":True})
            pdf_blob=base64.b64decode(converted["pdf"])
        else:
            pdf_blob=blob
        if processing_mode in {"auto","external"} and ocr_service is not None:
            from resume_ingestion import ingest_pdf_hybrid
            if ext in _IMAGES and processing_mode=="auto":
                # Prefer local OCR and only use the external path after an explicit choice.
                try:
                    geometry=_worker({"blob":base64.b64encode(blob).decode(),"extension":ext})
                    from resume_quality import assess_text_quality
                    lines=[line for page in geometry.get("pages",[]) for line in page.get("lines",[])]
                    text="\n".join(line.get("text", "") for line in lines)
                    confidences=[line["confidence"] for line in lines if isinstance(line.get("confidence"),(int,float))]
                    if assess_text_quality(text)["needs_ocr"] or (confidences and sum(confidences)/len(confidences)<0.6):
                        geometry={"pages":[]}
                except DocumentError:
                    geometry={"pages":[]}
                if not geometry.get("pages"):
                    converted=_worker({"blob":base64.b64encode(blob).decode(),"extension":ext,"convert_pdf":True})
                    pdf_blob=base64.b64decode(converted["pdf"])
            if ext=="pdf" or processing_mode=="external" or not geometry.get("pages"):
                result=ingest_pdf_hybrid(pdf_blob,"resume.pdf",user_id=user_id,ocr_service=ocr_service,
                                         processing_mode="external" if ext in _IMAGES else processing_mode,
                                         language_hint=language_hint)
                usage=result.get("usage",usage)
                # Geometry extraction never calls a provider; PDF.js can map local text.
                if ext=="pdf":
                    geometry=_worker({"blob":base64.b64encode(blob).decode(),"extension":ext,"allow_ocr":False})
            else:
                text="\n".join(line["text"] for page in geometry["pages"] for line in page["lines"])
                result=ingest_document(text.encode(),"extracted.txt")
        else:
            geometry=_worker({"blob":base64.b64encode(blob).decode(),"extension":ext})
            text="\n".join(line["text"] for page in geometry["pages"] for line in page["lines"])
            if not text.strip():
                raise DocumentError("No readable text found; use external OCR or a clearer scan.",422,"NO_TEXT")
            # Retain established PDF quality checks and canonical parser when possible.
            if ext=="pdf" and all(all(l["method"]!="tesseract" for l in p["lines"]) for p in geometry["pages"]):
                result=ingest_document(blob,filename)
            else:
                result=ingest_document(text.encode(),"extracted.txt")
        digest=hashlib.sha256(blob).hexdigest()
        for ev in result["document"].get("evidence",[]):
            ev.update(source_id=digest,source_type="import",status="extracted_unconfirmed")
        result["source"]={"filename":filename,"format":ext,"sha256":digest,"immutable":True}
        if any(l.get("method")=="tesseract" for p in geometry.get("pages",[]) for l in p["lines"]):
            result["extraction"].setdefault("warnings",[]).append("Local OCR may misread names, dates and mixed Arabic text; review extracted facts.")
    elif ext=="json":
        try:
            candidate=json.loads(blob)
        except (ValueError,UnicodeError):
            candidate=None
        if isinstance(candidate,dict) and "document_id" in candidate:
            from studio_model import validate_studio_document
            candidate=validate_studio_document(candidate)
            result=ingest_document(json.dumps(candidate["content"],ensure_ascii=False).encode(),filename)
            result["source"]={"filename":filename,"format":"json","sha256":hashlib.sha256(blob).hexdigest(),"immutable":True}
            for ev in result["document"].get("evidence",[]):
                ev["source_id"]=result["source"]["sha256"]
            result["extraction"]["visual_document"]=candidate
        else:
            result=ingest_document(blob,filename)
    else:
        result=ingest_document(blob,filename)
    extraction=result["extraction"]
    if any(page.get("columns_detected", 1) > 1 for page in geometry.get("pages", [])):
        extraction.setdefault("warnings", []).append("Multiple columns detected. Visual reading order was adjusted; review the extracted fields against the original because field classification may still be inaccurate.")
    extraction.setdefault("warnings",[]).extend(sorted({line["warning"]
        for page in geometry.get("pages",[]) for line in page.get("lines",[]) if line.get("warning")}))
    if extraction.get("ocr_used"):
        page_texts=extraction.get("page_texts") or [{"page_number":1,"text":extraction["text"],"method":"external_page_uncertain"}]
        for page_text in page_texts:
            page_number=page_text["page_number"]
            page=next((p for p in geometry.get("pages",[]) if p["page_number"]==page_number),None)
            known=_normalized(" ".join(l["text"] for l in page["lines"])) if page else ""
            missing=[line.strip() for line in page_text["text"].splitlines() if line.strip() and _normalized(line) not in known]
            if not missing:
                continue
            if page is None:
                page={"page_number":page_number,"width":794,"height":1123,"lines":[]}
                geometry.setdefault("pages",[]).append(page)
            for i,text in enumerate(missing):
                page["lines"].append({"text":text,"bbox":[48,48+(i%32)*30,698,26],"font_size":14,"method":"external_ocr_approximate"})
            extraction.setdefault("warnings",[]).append("External OCR returned text without coordinates. These source positions are approximate; use the reconstructed text selection.")
    extraction["visual_layout"]={**geometry,"reconstruction":reconstruction}
    extraction["text_sha256"]=hashlib.sha256(extraction["text"].encode()).hexdigest()
    result["source_blob"]=blob
    result["usage"]=usage
    return result


def reconstruct_document(resume_item):
    from studio_model import from_resume, validate_studio_document
    doc=from_resume(resume_item["document"],resume_item["id"],resume_item.get("sources"))
    snapshot=next((s["extraction"]["visual_document"] for s in resume_item.get("sources",[]) if s.get("extraction",{}).get("visual_document")),None)
    if snapshot:
        doc=copy.deepcopy(snapshot)
        doc.update(document_id=resume_item["id"],version_id=1,content=resume_item["document"],agent_operations=[])
        return validate_studio_document(doc)
    source=next((s for s in resume_item.get("sources",[]) if s.get("extraction",{}).get("visual_layout",{}).get("pages")),None)
    if source is None:
        return doc
    visual=source["extraction"]["visual_layout"]
    has_approximate=any(l.get("method")=="external_ocr_approximate" for p in visual["pages"] for l in p["lines"])
    original=visual.get("reconstruction")=="original" and not has_approximate
    # Keep every extracted source line editable; heuristic career mapping can be incomplete.
    doc["pages"],doc["elements"],doc["source_references"]=[],[],[]
    doc["sections"]=[{"id":"section-imported","title":"المستند المستورد" if doc["language"]=="ar" else "Imported document","order":0}]
    doc["layout"]["mode"]="free" if original else "ats"
    canonical_fields={}
    def walk(value,path=""):
        if isinstance(value,dict):
            for k,v in value.items():
                if k not in {"evidence","id","schema_version","language","section_order","career_level"}:
                    walk(v,f"{path}.{k}" if path else k)
        elif isinstance(value,list):
            for i,v in enumerate(value):
                walk(v,f"{path}.{i}")
        elif isinstance(value,str) and value.strip():
            canonical_fields.setdefault(value.strip(),[]).append(path)
    walk(doc["content"])
    imported_items=[]
    imported_section_index=len(doc["content"]["sections"])
    page_index,y,order=1,48,0
    if not original:
        doc["pages"].append({"id":"page-1","width":794,"height":1123})
    for page in visual["pages"]:
        source_page=int(page["page_number"])
        if original:
            page_index=source_page
            doc["pages"].append({"id":f"page-{page_index}","width":page["width"],"height":max(200,page["height"])})
        for i,line in enumerate(page["lines"]):
            text=line["text"]
            if not text.strip():
                continue
            order+=1
            stable=f"src-{source['source_id'][:12]}-p{source_page}-l{i}"
            matches=canonical_fields.get(text.strip(),[])
            field_path=matches.pop(0) if matches else ""
            if not field_path:
                if len(imported_items)>=40:
                    # Canonical custom sections hold up to forty items each.
                    doc["content"]["sections"].append({"id":f"imported-{imported_section_index}","title":"Imported source","items":imported_items})
                    imported_items=[];imported_section_index+=1
                field_path=f"sections.{imported_section_index}.items.{len(imported_items)}"
                imported_items.append(text[:4000])
                if len(text)>4000:
                    raise DocumentError("An imported line exceeds editable paragraph limits.",422,"TEXT_TOO_LARGE")
                doc["content"]["evidence"].append({"id":f"ev-{stable}","field_path":field_path,
                    "source_id":source["sha256"],"source_type":"import","original_text":text[:3000],
                    "status":"extracted_unconfirmed","confidence":line.get("confidence",0),"location":f"page:{source_page}","updated_at":""})
            bbox=line["bbox"]
            font=max(8,min(40,float(line.get("font_size",14)))) if original else 14
            height=max(font*1.4+4, bbox[3]+6) if original else max(28,(len(text)//85+1)*22+6)
            if not original and y+height>1070:
                page_index+=1; y=48
                doc["pages"].append({"id":f"page-{page_index}","width":794,"height":1123})
            doc["source_references"].append({"id":stable,"source_id":source["source_id"],"page_number":source_page,
                "bbox":None if line.get("method")=="external_ocr_approximate" else bbox,"text":text,"method":line.get("method","local")})
            doc["elements"].append({"id":stable,"type":"text","text":text,"page_id":f"page-{page_index}",
                "section_id":"section-imported","reading_order":order,"field_path":field_path,
                "source_reference_ids":[stable],"style":{"font_size":font,"font_weight":line.get("font_weight",400),
                "direction":"rtl" if re.search(r"[\u0600-\u06ff]",text) else "ltr","font_family":"IBM Plex Sans Arabic" if doc["language"]=="ar" else "Arial"},
                "layout":{"x":max(0,bbox[0]) if original else 48,"y":max(0,bbox[1]) if original else y,
                          "width":min(4000,max(1,bbox[2]+12)) if original else 698,"height":height}})
            y+=height+5
    if imported_items:
        doc["content"]["sections"].append({"id":f"imported-{imported_section_index}","title":"Imported source","items":imported_items})
    if has_approximate:
        doc["warnings"].append("External OCR provided text without source coordinates. Content was reflowed; original positions cannot be restored accurately.")
    doc["warnings"].append("Original positions are approximate; embedded graphics, exact fonts and complex columns may need manual adjustment.")
    return validate_studio_document(doc)


def _rich_html(node):
    if not node:
        return ""
    kind=node.get("type")
    if kind=="text":
        value=html.escape(node.get("text",""))
        for mark in node.get("marks",[]):
            typ=mark["type"]
            tag={"bold":"strong","italic":"em","underline":"u","strike":"s"}.get(typ)
            if tag:
                value=f"<{tag}>{value}</{tag}>"
            elif typ=="textStyle":
                attrs=mark.get("attrs",{})
                css=";".join(f"{k}:{html.escape(str(attrs[a]),quote=True)}" for a,k in
                    (("color","color"),("fontFamily","font-family"),("fontSize","font-size")) if attrs.get(a))
                value=f'<span style="{css}">{value}</span>'
            elif typ=="link":
                value=f'<a href="{html.escape(mark["attrs"].get("href",""),quote=True)}" rel="noopener noreferrer">{value}</a>'
        return value
    if kind=="hardBreak":
        return "<br>"
    inner="".join(_rich_html(child) for child in node.get("content",[]))
    tag={"paragraph":"p","heading":"p","bulletList":"ul","orderedList":"ol","listItem":"li","blockquote":"blockquote"}.get(kind)
    alignment=(node.get("attrs") or {}).get("textAlign")
    attrs=f' style="text-align:{alignment}"' if alignment else ""
    if kind=="orderedList":
        attrs+=f' start="{int((node.get("attrs") or {}).get("start",1))}"'
    return f"<{tag}{attrs}>{inner}</{tag}>" if tag else inner


def studio_html(document):
    from studio_model import validate_studio_document
    doc=validate_studio_document(document)
    output=[]
    page_rules=[]
    for page_index,page in enumerate(doc["pages"]):
        page_rules.append(f"@page studio{page_index}{{size:{page['width']}px {page['height']}px;margin:0}}")
        blocks=[]
        for e in sorted((e for e in doc["elements"] if e["page_id"]==page["id"]),key=lambda x:x["reading_order"]):
            s,g=e["style"],e["layout"]
            css=(f"left:{g['x']}px;top:{g['y']}px;width:{g['width']}px;min-height:{g['height']}px;"
                 f"font-family:'{html.escape(s['font_family'],quote=True)}', 'Studio Arabic', sans-serif;font-size:{s['font_size']}px;"
                 f"font-weight:{s['font_weight']};color:{s['color']};background:{s['background']};text-align:{s['align']};"
                 f"direction:{s['direction']};line-height:{s['line_height']};letter-spacing:{s['letter_spacing']}px;"
                 f"border:1px solid transparent;border-bottom:{s['border_width']}px solid {s['border_color']};"
                 f"padding:{s['padding']}px;border-radius:{s['border_radius']}px;text-indent:{s['text_indent']}px;"
                 f"font-style:{'italic' if s['italic'] else 'normal'};text-decoration:{'underline' if s['underline'] else 'none'};")
            body=_rich_html(e["rich_text"]) if e.get("rich_text") else html.escape(e["text"]).replace("\n","<br>")
            if e["type"] in {"line","shape"}:
                css+=f"height:{g['height']}px;border:{s['border_width']}px solid {s['border_color']};"
                if e["type"]=="line":
                    css+=f"border:1px solid transparent;border-bottom:{s['border_width']}px solid {s['border_color']};border-top:{s['border_width']}px solid {s['border_color']};"
            if e["type"]=="image" and e["url"]:
                css+=f"height:{g['height']}px;"
                body=f'<img alt="{html.escape(e["text"],quote=True)}" src="{html.escape(e["url"],quote=True)}" style="width:100%;height:100%;object-fit:contain">'
            elif e["url"]:
                body=f'<a href="{html.escape(e["url"],quote=True)}">{body}</a>'
            blocks.append(f'<div class="element" data-element-id="{e["id"]}" style="{css}">{body}</div>')
        output.append(f'<section class="page" style="page:studio{page_index};width:{page["width"]}px;height:{page["height"]}px">'+"".join(blocks)+"</section>")
    from studio_fonts import studio_font_css
    css=(studio_font_css(embedded=True)+
         "".join(page_rules)+
         "*{box-sizing:border-box}body{margin:0}.page{position:relative;break-after:page;background:white}"
         ".page:last-child{break-after:auto}.element{position:absolute;white-space:pre-wrap;overflow-wrap:anywhere}"
         "p{margin:0}ul,ol{margin:0;padding-inline-start:20px}a{color:inherit;text-decoration:underline}")
    return f'<!doctype html><html lang="{doc["language"]}"><head><meta charset="utf-8"><title>Resume</title><style>{css}</style></head><body>'+"".join(output)+"</body></html>"


def _docx(document):
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.section import WD_SECTION_START
    from docx.opc.constants import RELATIONSHIP_TYPE
    doc=Document()
    def rich_runs(node):
        if node.get("type")=="text":
            yield node["text"],node.get("marks",[])
        elif node.get("type")=="hardBreak":
            yield "\n",[]
        else:
            children=node.get("content",[])
            for i,child in enumerate(children):
                yield from rich_runs(child)
                if i<len(children)-1 and child.get("type") in {"paragraph","heading","listItem"}:
                    yield "\n",[]
    def paragraph_blocks(node, list_style=None):
        kind=node.get("type")
        if kind in {"paragraph","heading"}:
            return [(node,list_style or ("Heading 2" if kind=="heading" else None))]
        style="List Bullet" if kind=="bulletList" else "List Number" if kind=="orderedList" else list_style
        return [item for child in node.get("content",[]) for item in paragraph_blocks(child,style)]
    mixed_paper = len({(p["width"],p["height"]) for p in document["pages"]}) > 1
    for page_index,page in enumerate(document["pages"] if mixed_paper else document["pages"][:1]):
        section=doc.add_section(WD_SECTION_START.NEW_PAGE) if page_index else doc.sections[0]
        section.page_width=Inches(page["width"]/96)
        section.page_height=Inches(page["height"]/96)
        section.left_margin=section.right_margin=Inches(document["layout"]["padding"]/96)
        for e in sorted((e for e in document["elements"] if not mixed_paper or e["page_id"]==page["id"]),key=lambda x:x["reading_order"]):
            blocks = paragraph_blocks(e.get("rich_text")) if e.get("rich_text") else [(None, "Heading 2" if e["type"]=="heading" else None)]
            for block_index,(rich_block,paragraph_style) in enumerate(blocks):
                s=e["style"]
                p=doc.add_paragraph(style=paragraph_style)
                p.paragraph_format.page_break_before=e.get("page_break_before",False) and block_index==0
                p.paragraph_format.space_after=Pt(document.get("styles",{}).get("block_gap",6)*.75)
                p.paragraph_format.line_spacing=s["line_height"]
                p.paragraph_format.keep_with_next=e["type"]=="heading"
                p.paragraph_format.left_indent=Pt(s["padding"]*.75)
                p.paragraph_format.right_indent=Pt(s["padding"]*.75)
                p.paragraph_format.first_line_indent=Pt(s["text_indent"]*.75)
                if re.fullmatch(r"#[0-9a-fA-F]{6}",s["background"]):
                    shading=OxmlElement("w:shd");shading.set(qn("w:fill"),s["background"].lstrip("#"));p._p.get_or_add_pPr().append(shading)
                if s["direction"]=="rtl":
                    bidi=OxmlElement("w:bidi");bidi.set(qn("w:val"),"1");p._p.get_or_add_pPr().append(bidi)
                p.alignment={"center":WD_ALIGN_PARAGRAPH.CENTER,"right":WD_ALIGN_PARAGRAPH.LEFT if s["direction"]=="rtl" else WD_ALIGN_PARAGRAPH.RIGHT,
                    "end":WD_ALIGN_PARAGRAPH.RIGHT,
                    "start":WD_ALIGN_PARAGRAPH.LEFT,
                    "justify":WD_ALIGN_PARAGRAPH.JUSTIFY,"left":WD_ALIGN_PARAGRAPH.RIGHT if s["direction"]=="rtl" else WD_ALIGN_PARAGRAPH.LEFT}.get(s["align"],WD_ALIGN_PARAGRAPH.LEFT)
                if e["type"]=="image" and e["url"]:
                    picture_bytes=base64.b64decode(e["url"].split(",",1)[1])
                    from PIL import Image
                    with Image.open(io.BytesIO(picture_bytes)) as picture:
                        aspect=picture.width / picture.height
                    picture_width=min(e["layout"]["width"],e["layout"]["height"]*aspect,650)
                    p.add_run().add_picture(io.BytesIO(picture_bytes),width=Inches(picture_width/96))
                    if e["text"]:
                        p.add_run(e["text"])
                    continue
                for text,marks in (rich_runs(rich_block) if rich_block else [(e["text"],[])]):
                    run=p.add_run(text)
                    run.bold=s["font_weight"]>=600;run.italic=s["italic"];run.underline=s["underline"]
                    run.font.name=s["font_family"];run.font.size=Pt(s["font_size"]*.75)
                    color=s["color"]
                    link=e["url"]
                    for mark in marks:
                        kind,attrs=mark["type"],mark.get("attrs",{})
                        if kind=="bold":run.bold=True
                        elif kind=="italic":run.italic=True
                        elif kind=="underline":run.underline=True
                        elif kind=="strike":run.font.strike=True
                        elif kind=="link":link=attrs.get("href","")
                        elif kind=="textStyle":
                            color=attrs.get("color") or color
                            run.font.name=attrs.get("fontFamily") or run.font.name
                            if attrs.get("fontSize"):
                                size=str(attrs["fontSize"]);run.font.size=Pt(float(size[:-2])*(.75 if size.endswith("px") else 1))
                    if re.fullmatch(r"#[0-9a-fA-F]{6}",color):
                        run.font.color.rgb=RGBColor.from_string(color[1:])
                    rpr=run._r.get_or_add_rPr()
                    fonts=OxmlElement("w:rFonts");fonts.set(qn("w:cs"),run.font.name);rpr.append(fonts)
                    if s["direction"]=="rtl":
                        rtl=OxmlElement("w:rtl");rtl.set(qn("w:val"),"1");rpr.append(rtl)
                    if link:
                        hyperlink=OxmlElement("w:hyperlink")
                        hyperlink.set(qn("r:id"),p.part.relate_to(link,RELATIONSHIP_TYPE.HYPERLINK,is_external=True))
                        hyperlink.append(run._r);p._p.append(hyperlink)
                if e["type"]=="line" or s["border_width"]:
                    borders=OxmlElement("w:pBdr");bottom=OxmlElement("w:bottom")
                    for key,value in {"val":"single","sz":str(max(2,int(s["border_width"]*6))),"color":s["border_color"].lstrip("#")}.items():
                        bottom.set(qn("w:"+key),value)
                    borders.append(bottom);p._p.get_or_add_pPr().append(borders)
    buffer=io.BytesIO();doc.save(buffer);return buffer.getvalue()


def _normalized(value):
    return re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",value).casefold())


def _extraction_token_forms(token, *, bidi=False):
    """Allow PDF extractor reordering of intact mixed-direction runs only.

    For example the logical Arabic-conjunction token ``وSQL`` can be exposed
    as ``SQLو`` by pypdf. Reversing the order of whole directional runs permits
    that extraction representation without accepting missing/reversed letters
    inside Arabic or Latin words. All aliases share one multiplicity budget.
    The PDF renderer separately checks each laid-out element's complete text.
    """
    value = _normalized(token)
    if not bidi or not value:
        return frozenset((value,))
    runs = []
    directions = []
    for character in value:
        direction = unicodedata.bidirectional(character)
        group = "rtl" if direction in {"R", "AL"} else "number" if direction in {"EN", "AN"} else "ltr"
        if directions and group == directions[-1]:
            runs[-1] += character
        else:
            directions.append(group); runs.append(character)
    if "rtl" in directions and len(set(directions)) > 1:
        return frozenset((value, "".join(reversed(runs))))
    return frozenset((value,))


def validate_visual_artifact(document,blob,format):
    if format=="png":
        from PIL import Image
        with Image.open(io.BytesIO(blob)) as image:
            image.verify()
        return {"status":"valid_with_warnings","text_layer":False,"warnings":["PNG is a visual preview without editable text or ATS text layer."]}
    if format=="json":
        from studio_model import validate_studio_document
        restored=validate_studio_document(json.loads(blob))
        text="\n".join(e["text"] for e in restored["elements"])
    else:
        text=_artifact_text(blob,format)
    # Whitespace, ligatures and bidi reading order differ between renderers.
    # Check every element's Unicode tokens independently and report gaps, never fabricate success.
    normalized=_normalized(text)
    missing=[]
    expected_counts={}
    for e in document["elements"]:
        if e["type"] in {"line","shape"} or (e["type"]=="image" and format=="pdf"):
            continue
        tokens=re.findall(r"[^\W_]+(?:[.@+%-][^\W_]+)*",unicodedata.normalize("NFKC",e["text"]),re.UNICODE)
        for token in tokens:
            key=_extraction_token_forms(token,bidi=format=="pdf")
            if any(key):
                expected_counts[key]=expected_counts.get(key,0)+1
                if not any(form in normalized for form in key) and e["id"] not in missing:
                    missing.append(e["id"])
    # Presence alone would accept a renderer silently dropping repeated bullets
    # or a clipped paragraph after the first occurrence of each word.
    if any(sum(normalized.count(form) for form in forms)<count for forms,count in expected_counts.items()):
        missing.append("text-multiplicity")
    warnings=[]
    if format=="docx":
        warnings.append("Word uses editable reading-order paragraphs with inline marks; free positions, text boxes and columns may differ from PDF.")
    if document["language"]=="ar" and format=="pdf":
        warnings.append("Arabic text is embedded; mixed Arabic/Latin extraction order can vary between PDF readers. Review before submission.")
    if missing:
        raise DocumentError("Export text verification found missing element content.",422,"EXPORT_CONTENT_MISMATCH")
    return {"status":"valid_with_warnings" if warnings else "valid","text_layer":True,
        "checked_elements":len(document["elements"]),"missing_element_ids":missing,"warnings":warnings,
        "extracted_text":text[:200_000],"validation_scope":"Unicode token preservation against the current document; not real-world fact certification"}


def _render_inline(document,format):
    if format=="json":
        return json.dumps(document,ensure_ascii=False,indent=2).encode()
    if format=="html":
        return studio_html(document).encode()
    if format=="docx":
        return _docx(document)
    if format in {"pdf","png"}:
        from weasyprint import HTML
        from weasyprint.urls import URLFetcher
        # Pinned 70.x uses URLFetcher. Only embedded resources can be loaded;
        # no filesystem, remote network, redirect, or proxy access is possible.
        rendered=HTML(string=studio_html(document),url_fetcher=URLFetcher(
            allowed_protocols={"data"},allow_redirects=False)).render()
        text_ids={e["id"] for e in document["elements"] if e["type"] in {"text","heading"} and e["text"].strip()}
        text_elements={e["id"]:e for e in document["elements"] if e["id"] in text_ids}
        # Pinned WeasyPrint 70 supplies the used layout boxes. Check the actual
        # rendered paragraph heights, not only our estimated editor geometry;
        # PDF extractors can see clipped off-page text that a reader cannot.
        for page in rendered.pages:
            checked=set()
            for box in page._page_box.descendants():
                element=box.element
                element_id=element.get("data-element-id") if element is not None else None
                if element_id in text_ids and element_id not in checked:
                    checked.add(element_id)
                    if box.position_x < -2 or box.position_y < -2 or box.position_x+box.width > page.width+2 or box.position_y+box.height > page.height+2:
                        raise DocumentError("A text block extends outside its page.",422,"LAYOUT_OVERFLOW")
                    if box.height > text_elements[element_id]["layout"]["height"] + 2:
                        raise DocumentError("Text exceeds its allocated block. Review typography and pagination.",422,"LAYOUT_OVERFLOW")
                    actual_box=getattr(box,"_box",box)
                    rendered_text="".join(getattr(child,"text","") for child in actual_box.descendants())
                    expected=_normalized(text_elements[element_id]["text"])
                    if expected and _normalized(rendered_text)!=expected:
                        raise DocumentError("The renderer could not fit a complete paragraph on its page.",422,"LAYOUT_OVERFLOW")
        pdf=rendered.write_pdf()
        if format=="pdf":
            return pdf
        import pypdfium2
        source=pypdfium2.PdfDocument(pdf)
        try:
            from PIL import Image
            images=[page.render(scale=1.5).to_pil().convert("RGB") for page in source]
            if sum(i.width*i.height for i in images)>40_000_000:
                raise DocumentError("Preview exceeds pixel limits.",422,"PREVIEW_TOO_LARGE")
            sheet=Image.new("RGB",(max(i.width for i in images),sum(i.height for i in images)),"white")
            y=0
            for image in images:
                sheet.paste(image,(0,y));y+=image.height
            stream=io.BytesIO();sheet.save(stream,format="PNG");return stream.getvalue()
        finally:
            source.close()
    raise DocumentError("Choose PDF, DOCX, HTML, JSON or PNG.",415,"UNSUPPORTED_FORMAT")


def render_studio_document(document,format="pdf"):
    from studio_model import validate_studio_document
    doc=validate_studio_document(document)
    if format != "json":
        hidden={section["id"] for section in doc["sections"] if not section.get("visible",True)}
        doc["elements"]=[element for element in doc["elements"] if element["section_id"] not in hidden and element.get("visible",True)]
    if format not in {"pdf","docx","html","json","png"}:
        raise DocumentError("Unsupported output format.",415,"UNSUPPORTED_FORMAT")
    if len(doc["pages"])>15 or sum(p["width"]*p["height"] for p in doc["pages"])>20_000_000:
        raise DocumentError("Document exceeds export page or pixel limits.",422,"EXPORT_PAGE_LIMIT")
    if format in {"pdf","html","png"}:
        from studio_flow import printable_elements
        doc["elements"]=list(printable_elements(doc))
    elif format == "docx":
        # Word owns text flow; retain one editable paragraph, avoid duplicated continuations.
        for element in doc["elements"]:
            element["flow_fragments"]=[]
    result=_worker({"document":doc,"format":format},render=True)
    blob=base64.b64decode(result["blob"])
    if len(blob)>10_000_000:
        raise DocumentError("Export exceeds 10 MB.",413,"EXPORT_TOO_LARGE")
    validation=validate_visual_artifact(doc,blob,format)
    mimes={"pdf":"application/pdf","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "html":"text/html; charset=utf-8","json":"application/json","png":"image/png"}
    return {"blob":blob,"mime":mimes[format],"filename":f"resume-v{doc['version_id']}.{format}","validation":validation}


if __name__=="__main__" and "--render-worker" in sys.argv:
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(2_147_483_648,2_147_483_648))
    resource.setrlimit(resource.RLIMIT_CPU,(40,40))
    try:
        data=json.loads(sys.stdin.buffer.read(12_000_000))
        from studio_model import validate_studio_document
        blob=_render_inline(validate_studio_document(data["document"]),data["format"])
        print(json.dumps({"blob":base64.b64encode(blob).decode()}))
    except DocumentError as exc:
        print(json.dumps({"error":exc.code}))
    except ImportError:
        print(json.dumps({"error":"RENDERER_UNAVAILABLE"}))
    except Exception:
        print(json.dumps({"error":"DOCUMENT_RENDER_FAILED"}))
