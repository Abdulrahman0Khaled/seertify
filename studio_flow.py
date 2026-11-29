"""Measured continuation ranges over one canonical editable paragraph.

Continuation views never own career facts. Ranges partition the original string;
rich nodes are sliced for display while canonical rich text stays intact.
"""
import copy
import functools
import json
import re


def slice_rich_text(rich, text, start, end):
    if not rich:
        return None
    cursor=0
    def visit(node):
        nonlocal cursor
        if node['type']=='text':
            value=node['text'];at=text.find(value,cursor)
            if at<0:
                at=cursor
            cursor=at+len(value)
            lo,hi=max(start,at)-at,min(end,cursor)-at
            if hi<=lo:
                return None
            return {**copy.deepcopy(node),'text':value[lo:hi]}
        if node['type']=='hardBreak':
            at=text.find('\n',cursor)
            if at<0:at=cursor
            cursor=at+1
            return copy.deepcopy(node) if start<=at<end else None
        if node['type'] in {'paragraph','heading'} and not node.get('content'):
            at=text.find('\n',cursor)
            if at<0:return None
            cursor=at+1
            return copy.deepcopy(node) if start<=at<end else None
        kept=[(i,v) for i,child in enumerate(node.get('content',[])) if (v:=visit(child)) is not None]
        if not kept:return None
        result={**copy.deepcopy(node),'content':[v for _,v in kept]}
        if node['type']=='orderedList':
            result['attrs']={**node.get('attrs',{}),'start':node.get('attrs',{}).get('start',1)+kept[0][0]}
        return result
    return visit(rich)


@functools.lru_cache(maxsize=128)
def _measured(text, rich_json, style_json, width):
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher
    from studio_documents import _rich_html
    import html
    style=json.loads(style_json);rich=json.loads(rich_json)
    from studio_fonts import studio_font_css
    css=studio_font_css()+f"""
    @page{{size:{width+40}px 100000px;margin:0}}*{{box-sizing:border-box}}body{{margin:0}}
    #measure{{width:{width}px;font-family:'{style['font_family']}','Studio Arabic',sans-serif;font-size:{style['font_size']}px;font-weight:{style['font_weight']};font-style:{'italic' if style['italic'] else 'normal'};line-height:{style['line_height']};letter-spacing:{style['letter_spacing']}px;direction:{style['direction']};text-align:{style['align']};padding:{style['padding']}px;text-indent:{style['text_indent']}px;white-space:pre-wrap;overflow-wrap:anywhere}}
    p{{margin:0}}ul,ol{{margin:0;padding-inline-start:20px}}"""
    body=_rich_html(rich) if rich else html.escape(text).replace('\n','<br>')
    rendered=HTML(string=f'<style>{css}</style><div id="measure">{body}</div>',url_fetcher=URLFetcher(allowed_protocols={'file','data'},allow_redirects=False)).render()
    indices=[i for i,ch in enumerate(text) if not ch.isspace()]
    compact=''.join(text[i] for i in indices);cursor=0;lines=[]
    for page in rendered.pages:
        for box in page._page_box.descendants():
            if type(box).__name__!='LineBox':continue
            value=''.join(getattr(c,'text','') for c in box.descendants() if type(c).__name__=='TextBox')
            value=''.join(value.split())
            if not value:
                lines.append((indices[cursor] if cursor<len(indices) else len(text),float(box.height)))
                continue
            at=compact.find(value,cursor)
            if at<0:
                raise ValueError('Could not map measured text to its canonical paragraph')
            cursor=at+len(value)
            end=indices[cursor] if cursor<len(indices) else len(text)
            lines.append((end,float(box.height)))
    if cursor!=len(compact) or not lines:
        raise ValueError('Measured paragraph did not preserve all canonical text')
    return tuple(lines)


def measured_lines(element,width):
    return _measured(element['text'],json.dumps(element.get('rich_text')),json.dumps(element['style'],sort_keys=True),round(width,3))


def printable_elements(document):
    """Derived stable display IDs allow existing PDF box guards to check each piece."""
    for element in document['elements']:
        fragments=element.get('flow_fragments',[])
        if not fragments:
            yield element
            continue
        for index,fragment in enumerate(fragments):
            start,end=fragment['start'],fragment['end']
            yield {**element,'id':element['id']+'-flow-'+str(index),'page_id':fragment['page_id'],'layout':fragment['layout'],'text':element['text'][start:end], 'rich_text':slice_rich_text(element.get('rich_text'),element['text'],start,end),'flow_fragments':[],'field_path':''}
