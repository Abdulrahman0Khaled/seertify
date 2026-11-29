"""Run with /usr/bin/python3 after installing validation-only python3-uno.
Open, modify, save, reopen and render actual DOCX using LibreOffice Writer UNO.
"""
import json,subprocess,time
from pathlib import Path
import uno
from com.sun.star.beans import PropertyValue

OUT=Path('.runtime/ai-resume-studio-verification/closure-documents').resolve()
def prop(name,value):
    item=PropertyValue();item.Name=name;item.Value=value;return item

def main():
    profile=(OUT/'uno-profile').as_uri()
    process=subprocess.Popen(['libreoffice','-env:UserInstallation='+profile,'--headless','--accept=socket,host=127.0.0.1,port=2017;urp;StarOffice.ComponentContext','--norestore','--nodefault','--nofirststartwizard'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    context=uno.getComponentContext();resolver=context.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',context);remote=None
    try:
        for _ in range(100):
            try:remote=resolver.resolve('uno:socket,host=127.0.0.1,port=2017;urp;StarOffice.ComponentContext');break
            except Exception:time.sleep(.1)
        assert remote,'Writer UNO connection unavailable'
        desktop=remote.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop',remote)
        results=[]
        for original in sorted(OUT.glob('word-*.docx')):
            if original.stem.endswith('-edited') or 'uno' in original.stem:continue
            document=desktop.loadComponentFromURL(original.as_uri(),'_blank',0,(prop('Hidden',True),prop('ReadOnly',False),prop('UpdateDocMode',0),prop('MacroExecutionMode',uno.getConstantByName('com.sun.star.document.MacroExecMode.NEVER_EXECUTE'))))
            assert document is not None
            before=document.Text.String;marker='WRITER_EDITED_SYNTHETIC'
            cursor=document.Text.createTextCursor();cursor.gotoEnd(False);document.Text.insertString(cursor,'\n'+marker,False)
            saved=original.with_name(original.stem+'-uno-edited.docx');document.storeAsURL(saved.as_uri(),(prop('FilterName','Office Open XML Text'),prop('Overwrite',True)))
            document.close(True)
            reopened=desktop.loadComponentFromURL(saved.as_uri(),'_blank',0,(prop('Hidden',True),prop('ReadOnly',False),prop('UpdateDocMode',0),prop('MacroExecutionMode',uno.getConstantByName('com.sun.star.document.MacroExecMode.NEVER_EXECUTE'))))
            assert marker in reopened.Text.String
            assert all(word in reopened.Text.String for word in ['Synthetic','Python'])
            pdf=saved.with_suffix('.pdf');reopened.storeToURL(pdf.as_uri(),(prop('FilterName','writer_pdf_Export'),prop('Overwrite',True)))
            reopened.close(True)
            results.append({'file':original.name,'actual_writer_open_edit_save_reopen':True,'text_before_characters':len(before),'saved_bytes':saved.stat().st_size,'pdf_bytes':pdf.stat().st_size,'marker':marker,'microsoft_word':'NOT VERIFIED'})
        assert len(results)==6
        (OUT/'uno-report.json').write_text(json.dumps({'status':'passed','renderer':'LibreOffice Writer UNO','cases':results},indent=2));print('Passed: 6 actual Writer edit/save/reopen/render journeys')
        desktop.terminate()
    finally:
        process.terminate()
        try:process.wait(timeout=10)
        except subprocess.TimeoutExpired:process.kill()
if __name__=='__main__':main()
