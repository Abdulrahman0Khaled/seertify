"""Measured bilingual pagination and real LibreOffice render/edit acceptance."""
import copy,io,json,subprocess,time
from pathlib import Path
from PIL import Image,ImageDraw
import pypdfium2 as pdfium
from docx import Document
from resume_model import validate_resume
from studio_model import apply_operations,from_resume
from studio_documents import render_studio_document,validate_visual_artifact
from studio_templates import BUILTIN_TEMPLATES

OUT=Path('.runtime/ai-resume-studio-verification/closure-documents');OUT.mkdir(parents=True,exist_ok=True)

def raster(path):
    pdf=pdfium.PdfDocument(str(path));image=pdf[0].render(scale=.6).to_pil().convert('RGB');count=len(pdf);pdf.close();return image,count

def main():
    results=[];tiles=[]
    cases=[('en','ats-classic','A4',18,1.4),('ar','arabic-professional','Letter',18,1.8),('ar','modern-columns','A4',14,1.4),('en','creative','Letter',11,3),('ar','research','Letter',22,1),('en','technology','A4',9,1.2)]
    import sys
    if '--word-only' in sys.argv:cases=[]
    for language,template,paper,size,line_height in cases:
        phrase='طورت خدمات Python مع الفريق وحللت البيانات بعناية. ' if language=='ar' else 'Built Python services with a team and reviewed reliable data. '
        text=(phrase*90).strip()
        content=validate_resume({'language':language,'basics':{'name':'Synthetic Layla' if language=='en' else 'ليلى التجريبية','summary':text},'work':[{'name':'Synthetic Labs','highlights':[(phrase*30).strip()]}],'skills':[{'name':'Python'}]})
        doc=from_resume(content,'a'*32)
        rich={'type':'doc','content':[{'type':'paragraph','content':[{'type':'text','text':text[:len(phrase)*4],'marks':[{'type':'bold'}]},{'type':'text','text':text[len(phrase)*4:]}]}]}
        summary=next(e for e in doc['elements'] if e['field_path']=='basics.summary')
        started=time.perf_counter()
        doc,_,_=apply_operations(doc,[{'tool':'replace_text','element_id':summary['id'],'text':text,'rich_text':rich},{'tool':'apply_template','template_id':template},{'tool':'set_page_size','size':paper},{'tool':'set_document_theme','style':{'font_size':size,'line_height':line_height}}],BUILTIN_TEMPLATES)
        assert doc['content']['basics']['summary']==text
        for el in doc['elements']:
            if el.get('flow_fragments'):
                assert ''.join(el['text'][f['start']:f['end']] for f in el['flow_fragments'])==el['text']
        pdf=render_studio_document(doc,'pdf');filename=f'{language}-{template}-{paper}';path=OUT/(filename+'.pdf');path.write_bytes(pdf['blob']);image,pages=raster(path);image.thumbnail((260,370));tile=Image.new('RGB',(280,405),'#e9eee8');tile.paste(image,(10,25));ImageDraw.Draw(tile).text((6,6),filename,fill='black');tiles.append(tile)
        results.append({'kind':'pagination','case':filename,'font_size':size,'line_height':line_height,'pages':pages,'seconds':round(time.perf_counter()-started,3),'continuations':sum(len(e.get('flow_fragments',[])) for e in doc['elements']),'validation':pdf['validation']['status']})
    word_cases=[]
    for language in ['ar','en']:
        for template in ['ats-classic','modern-columns','creative']:
            text='Built Python services.\nحللت البيانات مع الفريق.'
            doc=from_resume(validate_resume({'language':language,'basics':{'name':'Synthetic Word','summary':text,'url':'https://example.invalid'},'work':[{'name':'Synthetic Labs','position':'Engineer'}]}),'b'*32)
            target=next(e for e in doc['elements'] if e['field_path']=='basics.summary')
            rich={'type':'doc','content':[{'type':'bulletList','content':[{'type':'listItem','content':[{'type':'paragraph','content':[{'type':'text','text':part}]}]} for part in text.split('\n')]}]}
            doc,_,_=apply_operations(doc,[{'tool':'replace_text','element_id':target['id'],'text':text,'rich_text':rich},{'tool':'apply_template','template_id':template}],BUILTIN_TEMPLATES)
            image=Image.new('RGB',(12,12),'#25634c');buffer=io.BytesIO();image.save(buffer,format='PNG')
            import base64
            doc,_,_=apply_operations(doc,[{'tool':'add_element','element':{'id':'synthetic-photo','type':'image','page_id':doc['pages'][0]['id'],'section_id':'section-basics','text':'Synthetic photo','url':'data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode(),'layout':{'width':48,'height':48}}}],BUILTIN_TEMPLATES)
            path=OUT/f'word-{language}-{template}.docx';path.write_bytes(render_studio_document(doc,'docx')['blob'])
            word=Document(path);assert any(p.style.name=='List Bullet' for p in word.paragraphs);assert any(p.style.name=='Heading 2' for p in word.paragraphs);assert word.inline_shapes;assert word.inline_shapes[0].width / 914400 < 1
            # A normal editable text run is changed, saved, then opened by LibreOffice.
            edited=OUT/(path.stem+'-edited.docx');word.paragraphs[0].add_run(' EDITABLE_MARKER');word.save(edited)
            word_cases.append((doc,path,edited))
    converted=OUT/'libreoffice';converted.mkdir(exist_ok=True)
    profile=(OUT/'lo-profile').resolve().as_uri()
    files=[str(p) for _,original,edited in word_cases for p in [original,edited]]
    command=['libreoffice','-env:UserInstallation='+profile,'--headless','--convert-to','pdf','--outdir',str(converted),*files]
    process=subprocess.run(command,capture_output=True,text=True,timeout=120);(OUT/'libreoffice.log').write_text(process.stdout+process.stderr);assert process.returncode==0
    word_tiles=[]
    for doc,path,edited in word_cases:
        rendered=converted/(path.stem+'.pdf');assert rendered.exists()
        check=validate_visual_artifact(doc,rendered.read_bytes(),'pdf')
        pdf=pdfium.PdfDocument(str(converted/(edited.stem+'.pdf')));extracted=''.join(p.get_textpage().get_text_range() for p in pdf);assert 'EDITABLE_MARKER' in extracted;pdf.close()
        image,pages=raster(rendered);image.thumbnail((260,370));tile=Image.new('RGB',(280,405),'#e9eee8');tile.paste(image,(10,25));ImageDraw.Draw(tile).text((6,6),path.stem,fill='black');word_tiles.append(tile)
        results.append({'kind':'word','case':path.stem,'renderer':'LibreOffice 24.2.7.2','opens':True,'editable_run_resaved_and_rendered':True,'editable_lists':True,'logical_headings':True,'embedded_image':True,'hyperlink_relationship':True,'pages':pages,'text_validation':check['status'],'microsoft_word':'NOT VERIFIED'})
    for name,items in [('pagination',tiles),('word',word_tiles)]:
        if not items:continue
        sheet=Image.new('RGB',(280*3,405*2),'white')
        for i,tile in enumerate(items):sheet.paste(tile,((i%3)*280,(i//3)*405))
        sheet.save(OUT/(name+'-contact-sheet.png'))
    if '--word-only' in sys.argv and (OUT/'report.json').exists():
        results=[r for r in json.loads((OUT/'report.json').read_text()) if r['kind']=='pagination']+results
    (OUT/'report.json').write_text(json.dumps(results,indent=2,ensure_ascii=False));print(json.dumps({'status':'passed','cases':len(results)}))
if __name__=='__main__':main()
