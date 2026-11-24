'use strict';
(() => {
  const root=document.documentElement, stage=document.querySelector('#orbit-stage');
  if(!stage)return;
  const integrated=stage.hasAttribute('data-afaq-scene');
  const canvas=document.querySelector('#constellation');if(!canvas)return;
  const ctx=canvas.getContext('2d');
  const glowCanvas=document.querySelector('#aurora'), control=document.querySelector(integrated?'#orbitMotion':'#motion-toggle');
  if(!glowCanvas||!control)return;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const compact=matchMedia('(max-width: 650px), (pointer: coarse)');
  const buttons=[...document.querySelectorAll('[data-orbit]')];
  const copy=[['سيرتيفاي','من خبرتك تبدأ الاحتمالات.'],['فرص','مسارات جديدة، في متناول بحثك.'],['أثر','مكان لخبرتك، ومساحة لأثرك.']];
  let motion=integrated?window.AfaqDesign.motion:!reduced.matches, inView=true, ready=false, raf=0, last=0, lastPaint=0;
  let elapsed=0, chosenAt=0, selected=0, network=false, W=1,H=1,DPR=1,particles=[],dust=[];
  let points=[],nodes=[],atlas=null,sprites=[],palette=[],area={x:0,y:0,w:1,h:1};
  const glyphs='أفقعملفرصمهاراتخبرةبياناتتصميمطموح';
  const pointer={x:-10000,y:-10000};
  let light=integrated&&stage.dataset.sceneTheme!=='auto'?stage.dataset.sceneTheme==='light':root.dataset.theme==='light';

  // Full-stage aurora: domain-warped blue ribbons. It shares the particle
  // frame clock, uses a half-resolution buffer, and has a CSS fallback.
  function makeAurora(){
    // Touch devices use the existing CSS aurora; reserve the fragment shader
    // for desktop so scrolling and editing keep the mobile GPU available.
    if(compact.matches || reduced.matches)return null;
    const gl=glowCanvas.getContext('webgl',{alpha:false,antialias:false,depth:false,powerPreference:'low-power'});
    if(!gl)return null;
    const vertex='attribute vec2 position;void main(){gl_Position=vec4(position,0.,1.);}';
    const fragment=`precision mediump float;
      uniform vec2 resolution;uniform vec2 pointer;uniform float time;uniform float light;
      float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
      float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+1.),f.x),f.y);}
      float field(vec2 p){float n=0.;float a=.52;for(int i=0;i<4;i++){n+=noise(p)*a;p=mat2(1.6,1.2,-1.2,1.6)*p+2.7;a*=.48;}return n;}
      void main(){vec2 uv=gl_FragCoord.xy/resolution;vec2 p=(gl_FragCoord.xy-.5*resolution)/resolution.y;float t=time*.23;
        vec2 warp=vec2(field(p*1.6+vec2(t*.21,0.)),field(p*1.8+vec2(4.,-t*.17)));
        float flow=field(p*2.1+warp*2.+vec2(t*.22,-t*.12));
        float center=.12*sin(p.x*2.3+t*.65)+.12*sin(p.x*4.1-t*.31+warp.x*3.);
        float a=exp(-pow((p.y-center+.1)/(.13+.15*warp.y),2.));
        float b=exp(-pow((p.y-center-.24+.11*sin(p.x*3.-t*.5))/.1,2.));
        float ribs=.5+.5*sin(p.x*10.+flow*8.+t*.75);
        float veil=.38+.62*field(vec2(p.x*6.+warp.x*2.,p.y*1.5-t*.22));
        float composition=1.-smoothstep(.25,.95,uv.x);
        vec3 ink=mix(vec3(.028,.045,.12),vec3(.82,.89,.98),light);
        vec3 blue=mix(vec3(.10,.22,.8),vec3(.35,.61,.94),light);
        vec3 ice=mix(vec3(.24,.65,1.),vec3(.42,.77,.96),light);
        vec3 col=ink+blue*a*veil*(.95+.35*ribs)*composition;
        col+=ice*b*veil*composition*.6;
        col+=blue*flow*.16;
        float m=exp(-length(uv-pointer)*4.);col+=ice*m*.055;
        col=mix(col,ink,smoothstep(.2,.95,uv.x)*.7);
        gl_FragColor=vec4(col,1.);
      }`;
    function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);return null;}return s;}
    const vs=shader(gl.VERTEX_SHADER,vertex),fs=shader(gl.FRAGMENT_SHADER,fragment);
    if(!vs||!fs)return null;
    const program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS))return null;
    gl.useProgram(program);gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    const position=gl.getAttribLocation(program,'position');gl.enableVertexAttribArray(position);gl.vertexAttribPointer(position,2,gl.FLOAT,false,0,0);
    const u={};['resolution','pointer','time','light'].forEach(k=>u[k]=gl.getUniformLocation(program,k));
    stage.classList.add('gl-ready');
    return {resize(){const scale=Math.min(innerWidth<621?.48:.38,620/W);glowCanvas.width=Math.max(2,Math.round(W*scale));glowCanvas.height=Math.max(2,Math.round(H*scale));gl.viewport(0,0,glowCanvas.width,glowCanvas.height);gl.uniform2f(u.resolution,glowCanvas.width,glowCanvas.height);},draw(){gl.uniform1f(u.time,elapsed*.001+4);gl.uniform1f(u.light,light?1:0);gl.uniform2f(u.pointer,pointer.x/W,1-pointer.y/H);gl.drawArrays(gl.TRIANGLES,0,3);}};
  }
  let aurora=null;
  try{aurora=makeAurora();}catch{/* Letter choreography works without WebGL. */}

  function paintAtlas(){
    palette=light?['#2359aa','#3075c2','#264b81']:['#83baff','#b7e6ff','#d9eaff'];
    atlas=document.createElement('canvas');atlas.width=glyphs.length*32;atlas.height=palette.length*32;
    const g=atlas.getContext('2d');g.font='600 21px Plex';g.textAlign='center';g.textBaseline='middle';
    palette.forEach((color,row)=>{g.fillStyle=color;[...glyphs].forEach((ch,col)=>g.fillText(ch,col*32+16,row*32+16));});
    sprites=palette.map(color=>{const c=document.createElement('canvas');c.width=c.height=32;const g=c.getContext('2d'),rgb=parseInt(color.slice(1),16),v=`${rgb>>16},${rgb>>8&255},${rgb&255}`,gradient=g.createRadialGradient(16,16,0,16,16,16);gradient.addColorStop(0,`rgba(${v},1)`);gradient.addColorStop(.2,`rgba(${v},.9)`);gradient.addColorStop(.45,`rgba(${v},.22)`);gradient.addColorStop(1,`rgba(${v},0)`);g.fillStyle=gradient;g.fillRect(0,0,32,32);return c;});
  }
  function sample(word){
    const off=document.createElement('canvas');off.width=Math.ceil(area.w);off.height=Math.ceil(area.h);
    const g=off.getContext('2d',{willReadFrequently:true});
    let size=Math.min(area.h*1.1,area.w*.6);g.font=`700 ${size}px Ruqaa, Plex`;
    const measure=g.measureText(word).width;if(measure>area.w*.81){size*=area.w*.81/measure;g.font=`700 ${size}px Ruqaa, Plex`;}
    let metrics=g.measureText(word);const glyphHeight=metrics.actualBoundingBoxAscent+metrics.actualBoundingBoxDescent;const fit=Math.min(1,area.h*.85/Math.max(1,glyphHeight));if(fit<1){size*=fit;g.font=`700 ${size}px Ruqaa, Plex`;metrics=g.measureText(word);}g.textAlign='center';g.textBaseline='alphabetic';g.direction='rtl';g.fillStyle='white';const baseline=(area.h-metrics.actualBoundingBoxAscent-metrics.actualBoundingBoxDescent)*.5+metrics.actualBoundingBoxAscent;g.fillText(word,area.w*.5,baseline);
    const image=g.getImageData(0,0,off.width,off.height).data,pts=[];
    for(let y=0;y<off.height;y+=2.5)for(let x=0;x<off.width;x+=2.5){if(image[(Math.floor(y)*off.width+Math.floor(x))*4+3]>140)pts.push({x:area.x+x,y:area.y+y});}
    return pts;
  }
  function makeNodes(){
    nodes=Array.from({length:22},(_,i)=>{const angle=i*2.4,r=.4+((i*37)%100)/180;return {x:area.x+area.w*.5+Math.cos(angle)*area.w*.43*r,y:area.y+area.h*.48+Math.sin(angle)*area.h*.38*r,phase:i*.8};});
  }
  function setTargets(asNetwork){network=asNetwork;particles.forEach((p,i)=>{if(!asNetwork){const target=points[Math.floor(i/particles.length*points.length)];p.tx=target?.x??area.x+area.w/2;p.ty=target?.y??area.y+area.h/2;}});}
  function select(index,restart=false){
    selected=index;chosenAt=elapsed;points=sample(copy[index][0]);setTargets(false);
    document.querySelector('#orbit-caption').textContent=integrated&&root.lang==='en'?['Experience opens possibilities.','New directions, within reach.','A place for your experience.'][index]:copy[index][1];
    document.querySelector('.scene-number').textContent=`0${index+1} — 03`;
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));
    if(restart)particles.forEach((p,i)=>{p.x=area.x+area.w*.5+Math.cos(i*2.4)*area.w*.48;p.y=area.y+area.h*.48+Math.sin(i*2.4)*area.h*.45;p.vx=p.vy=0;p.letter=1;});
    if(!motion){particles.forEach(p=>{p.x=p.tx;p.y=p.ty;p.letter=0;});draw(0);}
  }
  function resize(){
    const r=stage.getBoundingClientRect(),pane=document.querySelector('.scene-interface').getBoundingClientRect();
    if(r.width<1||r.height<1)return;
    const nextDPR=Math.min(devicePixelRatio||1,compact.matches?1.25:1.6);
    // Safari fires resize when its address bar or keyboard moves. Reuse the
    // particles unless the actual scene geometry or pixel density changed.
    if(particles.length&&W===r.width&&H===r.height&&DPR===nextDPR)return;
    W=r.width;H=r.height;DPR=nextDPR;canvas.width=Math.round(W*DPR);canvas.height=Math.round(H*DPR);
    area=integrated?{x:pane.left-r.left+8,y:pane.top-r.top+22,w:pane.width-16,h:Math.max(40,pane.height-54)}:{x:pane.left-r.left-15,y:pane.top-r.top+4,w:pane.width+30,h:pane.height-82};
    const count=integrated?(compact.matches?420:1100):(compact.matches?600:1800);
    particles=Array.from({length:count},(_,i)=>({x:0,y:0,vx:0,vy:0,tx:0,ty:0,color:i%3,glyph:i%glyphs.length,phase:i*.7,letter:1,size:.7+(i%6)*.12}));
    dust=integrated?[]:Array.from({length:innerWidth<621?28:55},(_,i)=>({x:((i*61.7)%100)/100*W,y:((i*43.3)%100)/100*H,phase:i*.9,size:.4+(i%4)*.2}));
    makeNodes();aurora?.resize();select(selected,true);if(!motion)particles.forEach(p=>{p.x=p.tx;p.y=p.ty;p.letter=0;});draw(0);
  }
  function draw(dt){
    if(!ctx||!ready)return;
    aurora?.draw();ctx.setTransform(DPR,0,0,DPR,0,0);ctx.clearRect(0,0,W,H);
    const f=dt/16.7;
    ctx.fillStyle=palette[0];dust.forEach(p=>{const y=(p.y-elapsed*.008+H*20)%H;ctx.globalAlpha=.16+.12*Math.sin(p.phase+elapsed*.001);ctx.beginPath();ctx.arc(p.x+Math.sin(elapsed*.0006+p.phase)*8,y,p.size,0,Math.PI*2);ctx.fill();});
    const activeNodes=nodes.map(n=>({x:n.x+Math.sin(elapsed*.0009+n.phase)*22,y:n.y+Math.cos(elapsed*.0008+n.phase)*17}));
    // A long, visible flowing line ties the letter field to its network phase.
    if(motion){ctx.globalAlpha=light?.14:.17;ctx.strokeStyle=palette[0];ctx.lineWidth=.75;for(let j=0;j<4;j++){ctx.beginPath();for(let i=0;i<=80;i++){const a=i/80*Math.PI*2,phase=elapsed*.00033+j*.18,x=area.x+area.w*.5+Math.cos(a+phase)*area.w*(.37+j*.015),y=area.y+area.h*.49+Math.sin(a)*area.h*.30+Math.sin(a*2+phase*2)*15; i?ctx.lineTo(x,y):ctx.moveTo(x,y);}ctx.stroke();}}
    if(network){ctx.globalAlpha=light?.2:.25;ctx.strokeStyle=palette[1];ctx.lineWidth=.6;ctx.beginPath();activeNodes.forEach((n,i)=>{const next=activeNodes[(i+3)%activeNodes.length];ctx.moveTo(n.x,n.y);ctx.lineTo(next.x,next.y);});ctx.stroke();}
    ctx.globalCompositeOperation=light?'source-over':'lighter';
    for(let i=0;i<particles.length;i++){
      const p=particles[i];let tx=p.tx,ty=p.ty;
      if(network){const n=activeNodes[i%nodes.length];tx=n.x+Math.sin(p.phase)*13;ty=n.y+Math.cos(p.phase)*13;}
      else if(motion){tx+=Math.sin(elapsed*.001+p.phase)*1.5;ty+=Math.cos(elapsed*.0009+p.phase)*1.2;}
      if(dt){let ax=(tx-p.x)*(network?.017:.032),ay=(ty-p.y)*(network?.017:.032);const dx=p.x-pointer.x,dy=p.y-pointer.y,d=Math.hypot(dx,dy);if(d<90&&d>0){ax+=dx/d*(1-d/90)*4;ay+=dy/d*(1-d/90)*4;}const damping=Math.pow(.80,f);p.vx=(p.vx+ax*f)*damping;p.vy=(p.vy+ay*f)*damping;p.x+=p.vx*f;p.y+=p.vy*f;}
      const targetLetter=network?.9:Math.min(1,Math.hypot(tx-p.x,ty-p.y)/70);p.letter+=(targetLetter-p.letter)*(dt?Math.min(1,.11*f):0);
      const alpha=.7+.2*Math.sin(p.phase+elapsed*.0015);
      if(p.letter<.96){const radius=(3.6+p.size)*(1+Math.sin(elapsed*.002+p.phase)*.1);ctx.globalAlpha=alpha*(1-p.letter);ctx.drawImage(sprites[p.color],p.x-radius,p.y-radius,radius*2,radius*2);}
      if(p.letter>.04){const size=12+p.size*4;ctx.globalAlpha=alpha*p.letter*.76;ctx.drawImage(atlas,p.glyph*32,p.color*32,32,32,p.x-size/2,p.y-size/2,size,size);}
    }
    ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
  }
  function frame(now){
    raf=0;if(!ready||!motion||!inView||document.hidden)return;
    if(!lastPaint)lastPaint=now;
    if(now-lastPaint<(compact.matches?50:30)){raf=requestAnimationFrame(frame);return;}
    const dt=Math.min(last?now-last:33,60);last=now;lastPaint=now;elapsed+=dt;
    const age=elapsed-chosenAt;if(age>5600)select((selected+1)%copy.length);else if(age>2950&&!network)setTargets(true);
    draw(dt);raf=requestAnimationFrame(frame);
  }
  function sync(){cancelAnimationFrame(raf);raf=0;last=0;lastPaint=0;if(!ready)return;if(motion&&inView&&!document.hidden)raf=requestAnimationFrame(frame);else draw(0);}
  function motionUI(){if(integrated){stage.dataset.motion=motion?'playing':'paused';return;}root.dataset.motion=motion?'playing':'paused';root.classList.toggle('motion-reduced',!motion);control.setAttribute('aria-pressed',String(!motion));control.innerHTML=motion?'<svg aria-hidden="true"><use href="#pause"/></svg><span>إيقاف الحركة</span>':'<span aria-hidden="true">▷</span><span>تشغيل المشهد</span>';}
  if(!integrated)control.addEventListener('click',()=>{motion=!motion;motionUI();if(!motion&&ready){if(!network)particles.forEach(p=>{p.x=p.tx;p.y=p.ty;p.letter=0;});}sync();});
  if(!integrated)reduced.addEventListener('change',()=>{motion=!reduced.matches;motionUI();if(ready&&!motion)select(selected);sync();});
  buttons.forEach(b=>b.addEventListener('click',()=>select(Number(b.dataset.orbit))));
  document.querySelector('#replay').addEventListener('click',()=>{if(integrated){window.AfaqDesign.setMotion(true);motion=window.AfaqDesign.motion;}else motion=true;motionUI();if(ready)select(0,true);sync();});
  addEventListener('afaq:theme',()=>{light=integrated&&stage.dataset.sceneTheme!=='auto'?stage.dataset.sceneTheme==='light':root.dataset.theme==='light';if(ready){paintAtlas();draw(0);}});
  document.querySelector('#hero').addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;const r=stage.getBoundingClientRect();pointer.x=e.clientX-r.left;pointer.y=e.clientY-r.top;});
  document.querySelector('#hero').addEventListener('pointerleave',()=>{pointer.x=pointer.y=-10000;});
  document.addEventListener('visibilitychange',sync);
  addEventListener('pagehide',()=>{cancelAnimationFrame(raf);raf=0;});
  addEventListener('pageshow',sync);
  if('IntersectionObserver' in window){new IntersectionObserver(entries=>{inView=entries[0].isIntersecting;stage.dataset.inView=String(inView);sync();}).observe(stage);}
  let timer;addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>{if(ready)resize();},130);});
  glowCanvas.addEventListener('webglcontextlost',e=>{e.preventDefault();aurora=null;stage.classList.remove('gl-ready');});
  glowCanvas.addEventListener('webglcontextrestored',()=>{try{aurora=makeAurora();aurora?.resize();draw(0);}catch{aurora=null;}});
  if(integrated){
    addEventListener('afaq:motion',event=>{motion=event.detail.enabled;motionUI();if(ready&&!motion)select(selected);sync();});
    new MutationObserver(()=>{if(ready)select(selected);}).observe(root,{attributes:true,attributeFilter:['lang']});
    if('ResizeObserver' in window)new ResizeObserver(()=>{if(ready)resize();}).observe(stage);
    window.AfaqScene={get state(){return {ready,motion,inView,elapsed,word:copy[selected][0],webgl:!!aurora};}};
  }
  motionUI();
  if('IntersectionObserver' in window){const io=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.remove('before');io.unobserve(e.target);}}),{threshold:.08});document.querySelectorAll('.section-heading,.field-notes,.preparation-grid').forEach(el=>{el.classList.add('reveal');if(motion)el.classList.add('before');io.observe(el);});}
  // Font requests settle even if the optional display face fails; Plex remains
  // a readable fallback, and controls/search never depend on the effect.
  Promise.allSettled([document.fonts.load('700 160px Ruqaa','سيرتيفاي فرص أثر'),document.fonts.load('600 20px Plex')]).then(()=>{
    if(!ctx)return;ready=true;paintAtlas();resize();stage.classList.add('canvas-ready');document.querySelector('.hero').classList.add('has-canvas');sync();
  });
})();
