"""Stable-ID document comparison and bounded, explicit selective restoration."""
import copy
from resume_store import ResumeError

def compare_documents(left, right):
    changes=[]
    def add(kind, target, key, before, after, supported=True):
        if before != after:
            changes.append(dict(id=f'{kind}:{target}:{key}',kind=kind,target=target,key=key,before=before,after=after,restorable=supported))
    for collection,kind in [('elements','element'),('sections','section')]:
        a={v['id']:v for v in left[collection]};b={v['id']:v for v in right[collection]}
        for identifier in sorted(a.keys()|b.keys()):
            if identifier not in a or identifier not in b:
                add(kind,identifier,'presence',a.get(identifier),b.get(identifier),False)
                continue
            keys=['text','rich_text','visible','page_break_before','reading_order','url'] if kind=='element' else ['title','order','visible']
            for key in keys:
                add(kind,identifier,key,a[identifier].get(key),b[identifier].get(key),key in {'text','rich_text','visible','page_break_before'})
            if kind=='element':
                for key in a[identifier]['style']:
                    add('style',identifier,key,a[identifier]['style'][key],b[identifier]['style'][key])
                # Geometry can be derived from flow; expose it without promising a precise inverse.
                add('element',identifier,'layout',a[identifier]['layout'],b[identifier]['layout'],False)
    for key in ['layout','styles','template_id','language']:
        add('document','',key,left[key],right[key],False)
    add('document','','page_sizes',[(p['width'],p['height']) for p in left['pages']],[(p['width'],p['height']) for p in right['pages']],False)
    # Include canonical fields with no visible element (e.g. private professional level).
    def leaves(value,path=''):
        if isinstance(value,dict):
            return {k:v for key,item in value.items() if key!='evidence' for k,v in leaves(item,path+'.'+key).items()}
        if isinstance(value,list):
            return {k:v for index,item in enumerate(value) for k,v in leaves(item,path+'.'+str(index)).items()}
        return {path.lstrip('.'):value}
    a,b=leaves(left['content']),leaves(right['content'])
    for path in sorted(a.keys()|b.keys()):
        add('canonical',path,'value',a.get(path),b.get(path),False)
    return {'changes':changes,'limitations':['Derived geometry, structural additions/deletions, order and global template/layout changes are shown; restore these through full version history. Selective restore supports text, inline formatting, element styles, visibility and explicit breaks.']}

def restoration_operation(current, source, expected, change_id):
    change=next((v for v in compare_documents(source,expected)['changes'] if v['id']==change_id),None)
    if not change or not change['restorable']:
        raise ResumeError('This difference requires full version restoration',422,'RESTORE_UNSUPPORTED')
    kind,target,key=change['kind'],change['target'],change['key']
    collection='sections' if kind=='section' else 'elements'
    now=next((v for v in current[collection] if v['id']==target),None)
    old=next((v for v in source[collection] if v['id']==target),None)
    was=next((v for v in expected[collection] if v['id']==target),None)
    if not now or not old or not was:
        raise ResumeError('The target no longer exists',409,'REVERT_CONFLICT')
    if kind=='style':
        if now['style'][key]!=was['style'][key]:
            raise ResumeError('This property changed since comparison',409,'REVERT_CONFLICT')
        return {'tool':'set_element_style','element_id':target,'style':{key:old['style'][key]}}
    if key in {'text','rich_text'}:
        if any(now[k]!=was[k] for k in ['text','rich_text']):
            raise ResumeError('This text changed since comparison',409,'REVERT_CONFLICT')
        return {'tool':'replace_text','element_id':target,'text':old['text'],'rich_text':copy.deepcopy(old['rich_text'])}
    if now[key]!=was[key]:
        raise ResumeError('This property changed since comparison',409,'REVERT_CONFLICT')
    if key=='visible':
        return {'tool':'set_section_visibility' if kind=='section' else 'set_element_visibility',('section_id' if kind=='section' else 'element_id'):target,'visible':old[key]}
    return {'tool':'set_page_break','element_id':target,'enabled':old[key]}
