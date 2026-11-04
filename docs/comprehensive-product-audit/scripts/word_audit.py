"""Verify actual exported DOCX in Writer with macro execution disabled."""
import sys,json,subprocess,time
from pathlib import Path
import uno
from com.sun.star.beans import PropertyValue
out=Path(__file__).resolve().parents[1]/'evidence'
def prop(k,v):
 p=PropertyValue();p.Name=k;p.Value=v;return p
proc=subprocess.Popen(['/usr/lib/libreoffice/program/soffice.bin','-env:UserInstallation='+str((out/'writer-profile').resolve().as_uri()),'--headless','--accept=socket,host=127.0.0.1,port=2023;urp;StarOffice.ComponentContext','--norestore','--nodefault','--nofirststartwizard'],stdout=subprocess.DEVNULL,stderr=open(out/'writer-process.log','w'))
try:
 ctx=uno.getComponentContext();resolver=ctx.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',ctx)
 remote=None
 for _ in range(300):
  try:remote=resolver.resolve('uno:socket,host=127.0.0.1,port=2023;urp;StarOffice.ComponentContext');break
  except Exception:time.sleep(.1)
 assert remote
 desktop=remote.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop',remote)
 settings=(prop('Hidden',True),prop('ReadOnly',False),prop('MacroExecutionMode',uno.getConstantByName('com.sun.star.document.MacroExecMode.NEVER_EXECUTE')))
 src=out/'audit-export.docx';t=time.perf_counter();doc=desktop.loadComponentFromURL(src.as_uri(),'_blank',0,settings)
 before=doc.Text.String;assert 'Synthetic Audit' in before and 'Python' in before
 marker='AUDIT EDITABLE WORD VERIFIED';cursor=doc.Text.createTextCursor();cursor.gotoEnd(False);doc.Text.insertString(cursor,'\n'+marker,False)
 dst=out/'audit-export-edited.docx';doc.storeAsURL(dst.as_uri(),(prop('FilterName','Office Open XML Text'),prop('Overwrite',True)));doc.close(True)
 doc=desktop.loadComponentFromURL(dst.as_uri(),'_blank',0,settings);assert marker in doc.Text.String
 doc.storeToURL((out/'writer-rendered.pdf').as_uri(),(prop('FilterName','writer_pdf_Export'),prop('Overwrite',True)));doc.close(True)
 (out/'word-edit-verification.json').write_text(json.dumps({'status':'PASS','application':'LibreOffice Writer UNO','microsoft_word':'NOT TESTED','before_text':before,'marker_persisted':True,'elapsed_ms':(time.perf_counter()-t)*1000},indent=2))
 desktop.terminate()
finally:
 proc.terminate()
 try:proc.wait(timeout=10)
 except subprocess.TimeoutExpired:proc.kill()
