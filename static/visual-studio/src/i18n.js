import catalog from './locale-en.json';
const scope=document.body.dataset.studioScope||'session',key='resume-studio-language:'+scope;
let language='ar';try{language=localStorage.getItem(key)||'ar';}catch{}
const entries=Object.entries(catalog).sort((a,b)=>b[0].length-a[0].length);
const reverse=Object.fromEntries(Object.entries(catalog).map(([ar,en])=>[en,ar]));
export function t(text){if(language!=='en')return reverse[text]||text;let value=String(text);for(const [ar,en] of entries)value=value.split(ar).join(en);return value;}
export function mountLocale(){
 document.documentElement.lang=language;document.documentElement.dir=language==='en'?'ltr':'rtl';
 const select=document.createElement('select');select.id='interfaceLanguage';select.setAttribute('aria-label','Interface language / لغة الواجهة');select.innerHTML='<option value="ar">العربية</option><option value="en">English</option>';select.value=language;document.querySelector('.header-actions').prepend(select);select.onchange=()=>{try{localStorage.setItem(key,select.value);}catch{}location.reload();};
 const skip=node=>node.parentElement?.closest('.flow-fragment,.template-preview-page,.template-thumb,.ProseMirror,.textLayer,#originalViewer,#comparisonResults pre,[dir="auto"],#documentSelect,.template-name,#builderSuggestions [dir="auto"]');
 function translate(root){if(language!=='en')return;const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let node;while(node=walker.nextNode()){if(skip(node))continue;const result=t(node.nodeValue);if(result!==node.nodeValue)node.nodeValue=result;}const nodes=root.nodeType===1?[root,...root.querySelectorAll('*')]:[];for(const el of nodes){if(el.closest('.ProseMirror,.template-preview-page,.textLayer'))continue;for(const attr of ['aria-label','title','placeholder'])if(el.hasAttribute(attr)){const value=el.getAttribute(attr),result=t(value);if(value!==result)el.setAttribute(attr,result);}}}
 translate(document.documentElement);const observer=new MutationObserver(records=>{for(const r of records){if(r.type==='characterData'){if(!skip(r.target)){const result=t(r.target.nodeValue);if(result!==r.target.nodeValue)r.target.nodeValue=result;}}else if(r.type==='childList')for(const node of r.addedNodes){if(node.nodeType===1)translate(node);else if(node.nodeType===3&&!skip(node)){const result=t(node.nodeValue);if(result!==node.nodeValue)node.nodeValue=result;}}}});observer.observe(document.body,{childList:true,subtree:true,characterData:true});
 const originalConfirm=window.confirm.bind(window),originalPrompt=window.prompt.bind(window);window.confirm=message=>originalConfirm(t(message));window.prompt=(message,value)=>originalPrompt(t(message),value);
}
