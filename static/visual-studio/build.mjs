import {build} from 'esbuild';
import {mkdir,copyFile,cp,readFile,writeFile,readdir} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=path.dirname(fileURLToPath(import.meta.url));
await build({entryPoints:[path.join(root,'src/studio.js')],bundle:true,minify:true,format:'esm',target:['chrome120','firefox121','safari17'],outfile:path.join(root,'studio.js'),external:['/static/visual-studio/vendor/pdf.mjs'],legalComments:'eof'});
const vendor=path.join(root,'vendor');await mkdir(vendor,{recursive:true});
for(const name of ['pdf.mjs','pdf.worker.mjs'])await copyFile(path.join(root,'node_modules/pdfjs-dist/build',name),path.join(vendor,name));
for(const dir of ['cmaps','standard_fonts'])await cp(path.join(root,'node_modules/pdfjs-dist',dir),path.join(vendor,dir),{recursive:true});
// Include the entire installed production dependency tree, including bundled
// ProseMirror/Tiptap modules, so MIT copyright notices accompany distribution.
const tree=JSON.parse(execFileSync('npm',['ls','--all','--omit=dev','--json'],{cwd:root,encoding:'utf8'}));
const packages=new Map();
async function locate(name,version,parent){let cursor=parent;while(true){const base=path.join(cursor,'node_modules',name);try{const meta=JSON.parse(await readFile(path.join(base,'package.json'),'utf8'));if(meta.version===version)return{base,meta};}catch{}const next=path.dirname(cursor);if(next===cursor)throw new Error(`Cannot locate license for ${name}@${version}`);cursor=next;}}
async function visit(dependencies,parent){for(const [name,node]of Object.entries(dependencies||{})){if(!node.version)continue;const key=`${name}@${node.version}`;if(packages.has(key))continue;const{base,meta}=await locate(name,node.version,parent);const names=(await readdir(base)).filter(name=>/^(licen[sc]e|copying|notice)(\.|$)/i.test(name));let license='';for(const name of names){try{license+=`\n${name}\n${await readFile(path.join(base,name),'utf8')}`;}catch{}}
if(!license&&name.startsWith('@napi-rs/canvas-')){const parentPackage=await locate('@napi-rs/canvas',node.version,root);license='\nPlatform optional dependency, not shipped in the browser bundle. Shared upstream canvas license:\n'+await readFile(path.join(parentPackage.base,'LICENSE'),'utf8');}
if(!license)throw new Error(`Missing license text for ${key}`);
packages.set(key,{name,version:meta.version,license:meta.license,repository:meta.repository,notice:license});await visit(node.dependencies,base);}}
await visit(tree.dependencies,root);
const list=[...packages.values()].sort((a,b)=>a.name.localeCompare(b.name));
await writeFile(path.join(vendor,'LICENSES.txt'),list.map(pkg=>`${pkg.name} ${pkg.version} — ${pkg.license}\n${pkg.notice}`).join('\n\n========\n\n'));
await writeFile(path.join(vendor,'runtime-dependencies.json'),JSON.stringify(list.map(({notice,...pkg})=>pkg),null,2)+'\n');
console.log(`Built local editor; included license notices for ${list.length} runtime packages.`);
