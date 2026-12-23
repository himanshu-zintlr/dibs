// A speech bubble carved as a glowing block: someone is asking for something.
export function hero(canvas) {
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: false, preserveDrawingBuffer: true });
  if (!gl) { canvas.classList.add('flat'); return () => {}; }
  const vs = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const fs = `precision highp float;uniform vec2 r;uniform float t;
  float h(vec2 p){return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453);}
  float n1(float x){float i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(h(vec2(i,1.)),h(vec2(i+1.,1.)),f);}
  float box(vec2 p,vec2 b,float c){vec2 q=abs(p)-b+c;return length(max(q,0.))+min(max(q.x,q.y),0.)-c;}
  float tail(vec2 p){p-=vec2(-.62,.72);float a=dot(p,normalize(vec2(-1.,.12))),b=dot(p,normalize(vec2(.78,.62)));return max(max(a-.3,b-.24),-p.y-.35);}
  float foot(vec2 p){return min(box(p,vec2(1.22,.78),.36),tail(p));}
  float map(vec3 p){
    float d=foot(p.xz);float y=p.y;
    float prism=length(max(vec2(d,y)+.03,0.))+min(max(d,y)+.03,0.)-.03;
    vec2 q=p.xz;float c=min(min(length(q-vec2(-.56,0.)),length(q)),length(q-vec2(.56,0.)))-.17;
    return max(prism,-max(c,-y-.2));}
  vec3 nor(vec3 p){vec2 e=vec2(.002,0.);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
  void main(){
    vec2 u=(gl_FragCoord.xy-.5*r)/min(r.x*.72,r.y);u*=2.7;
    float a=.5+sin(t*.22)*.2,b=-.66;
    mat2 ry=mat2(cos(a),-sin(a),sin(a),cos(a)),rx=mat2(cos(b),-sin(b),sin(b),cos(b));
    vec3 ro=vec3(u.x,u.y-.75,-6.),rd=vec3(0.,0.,1.);
    ro.yz=rx*ro.yz;rd.yz=rx*rd.yz;ro.xz=ry*ro.xz;rd.xz=ry*rd.xz;
    float s=0.;bool hit=false;vec3 p;
    for(int i=0;i<110;i++){p=ro+rd*s;float d=map(p);if(d<.0015){hit=true;break;}s+=d*.85;if(s>14.)break;}
    if(!hit){gl_FragColor=vec4(0.);return;}
    vec3 n=nor(p);float g=h(gl_FragCoord.xy+fract(t));
    vec3 coral=vec3(1.,.3,.14),peach=vec3(1.,.66,.5),wine=vec3(.62,.03,.22);
    vec3 c;
    if(n.y>.7){c=mix(coral,vec3(1.,.44,.22),smoothstep(-1.2,1.2,p.x-p.z));if(p.y<-.1)c*=.72;}
    else{float l=clamp(dot(n,normalize(vec3(-.45,.2,-.85))),0.,1.);c=mix(coral*.86,peach,l*smoothstep(-1.9,-.05,p.y));}
    if(p.y>-.2&&n.y<.7&&foot(p.xz)<-.1)c=coral*.55;
    float edge=dot(p.xz,vec2(cos(1.1),sin(1.1)));
    float fall=-p.y-1.15-.28*sin(edge*2.1+t*.3);
    float st=(n1(gl_FragCoord.x*.42)*.6+n1(gl_FragCoord.x*.09)*.4-.5)*.95;
    float k=smoothstep(-.25,.6,fall+st*smoothstep(-.5,.4,fall));
    c=mix(c,wine,smoothstep(-.7,.15,fall));c*=1.-k;c+=(g-.5)*.075*(1.-k);
    gl_FragColor=vec4(c,1.-k);}`;
  const make = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const prog = gl.createProgram();
  gl.attachShader(prog, make(gl.VERTEX_SHADER, vs)); gl.attachShader(prog, make(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { canvas.classList.add('flat'); return () => {}; }
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.bindAttribLocation(prog, 0, 'p'); gl.vertexAttribPointer(gl.getAttribLocation(prog, 'p'), 2, gl.FLOAT, false, 0, 0);
  const R = gl.getUniformLocation(prog, 'r'), T = gl.getUniformLocation(prog, 't');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let raf = 0, last = 0, dead = false;
  const draw = now => {
    const scale = Math.min(1.25, devicePixelRatio || 1, 1100 / Math.max(1, canvas.clientWidth));
    const w = Math.max(1, Math.round(canvas.clientWidth * scale)), hgt = Math.max(1, Math.round(canvas.clientHeight * scale));
    if (canvas.width !== w || canvas.height !== hgt) { canvas.width = w; canvas.height = hgt; gl.viewport(0, 0, w, hgt); }
    gl.uniform2f(R, w, hgt); gl.uniform1f(T, now / 1000); gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const loop = now => { if (dead) return; if (now - last > 33) { last = now; draw(now); } raf = requestAnimationFrame(loop); };
  const size = new ResizeObserver(() => draw(last)); size.observe(canvas);
  const seen = new IntersectionObserver(([e]) => { cancelAnimationFrame(raf); if (e.isIntersecting && !still && !dead) raf = requestAnimationFrame(loop); });
  seen.observe(canvas); draw(0);
  return () => { dead = true; cancelAnimationFrame(raf); size.disconnect(); seen.disconnect(); gl.getExtension('WEBGL_lose_context')?.loseContext(); };
}
