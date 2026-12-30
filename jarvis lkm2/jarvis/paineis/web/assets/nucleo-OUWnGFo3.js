import{c as e}from"./acoes-DG7Wz7Wl.js";var t={escutando:[.5,.84,1],falando:[1,.7,.36],pensando:[1,.78,.5],desligado:[1,.36,.38],ocioso:[.62,.86,1]},n={desligado:0,escutando:.16,falando:.3,pensando:.62,ocioso:.08},r={desligado:0,escutando:.35,falando:.55,pensando:1.3,ocioso:.18},i={desligado:15,escutando:45,falando:60,pensando:60,ocioso:30},a=`#version 300 es
in vec3 aPos; in float aTam; in float aInt;
uniform float uTempo, uRot, uInc, uAmp, uOnda, uPulso, uEscala, uAspecto, uDpr;
out float vBrilho; out float vInt;
mat3 rotY(float a){ float c=cos(a), s=sin(a); return mat3(c,0.,-s, 0.,1.,0., s,0.,c); }
mat3 rotX(float a){ float c=cos(a), s=sin(a); return mat3(1.,0.,0., 0.,c,s, 0.,-s,c); }
void main(){
  vec3 p = aPos; float r = length(p); vec3 n = r > 0.0 ? p / r : vec3(0.);
  float rip = sin(n.y*6.0 + uTempo*1.9) * sin(n.x*4.6 - uTempo*1.4 + n.z*3.0);
  float onda = sin(r*13.0 + uOnda*uTempo*4.2);
  float d = uAmp*(0.09*rip + 0.07*onda) + uPulso*0.025*sin(uTempo*1.7) + 0.012*rip;
  p += n * d * max(r, 0.25);
  p = rotX(uInc) * rotY(uRot) * p;
  float z = p.z + 6.0;
  vec2 tela = p.xy / z * 6.0 * uEscala;
  tela.x /= uAspecto;
  gl_Position = vec4(tela, 0.0, 1.0);
  // Luz de borda: na superfície, o contorno brilha mais que o centro (lê como esfera, não como nuvem).
  float sup = step(0.9, r);
  float borda = 1.0 - abs(p.z) / max(length(p), 0.001);
  float frente = clamp(0.62 - p.z*0.42, 0.18, 1.0);
  vBrilho = frente * mix(1.0, 0.35 + borda*1.25, sup) * (0.8 + uAmp*0.9);
  vInt = aInt;
  gl_PointSize = aTam * uDpr * (6.0 / z) * (0.75 + uEscala*1.5) * (1.0 + uAmp*0.5);
}`,o=`#version 300 es
precision highp float;
in float vBrilho; in float vInt; uniform vec3 uCor; uniform float uGeral; out vec4 o;
void main(){
  vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard;
  float g = exp(-r*r*14.0);
  vec3 c = mix(uCor, vec3(1.0), 0.18 + vInt*0.35);
  float a = g * vBrilho * uGeral * (0.55 + vInt*0.6);
  o = vec4(c * a, a);
}`,s=`#version 300 es
in float aAng;
uniform float uTempo, uRot, uInc, uEscala, uAspecto, uRaio, uTiltX, uTiltZ, uCabeca, uPontos, uDpr, uAltura, uFixo;
out float vA;
mat3 rotY(float a){ float c=cos(a), s=sin(a); return mat3(c,0.,-s, 0.,1.,0., s,0.,c); }
mat3 rotX(float a){ float c=cos(a), s=sin(a); return mat3(1.,0.,0., 0.,c,s, 0.,-s,c); }
mat3 rotZ(float a){ float c=cos(a), s=sin(a); return mat3(c,s,0., -s,c,0., 0.,0.,1.); }
void main(){
  float a = uPontos > 0.5 ? uCabeca : aAng;
  vec3 p = vec3(cos(a) * uRaio, uAltura, sin(a) * uRaio);
  p = rotX(uInc) * rotY(uRot*0.35) * rotZ(uTiltZ) * rotX(uTiltX) * p;
  float z = p.z + 6.0;
  vec2 tela = p.xy / z * 6.0 * uEscala;
  tela.x /= uAspecto;
  gl_Position = vec4(tela, 0.0, 1.0);
  float atras = clamp(0.62 - p.z*0.42, 0.16, 1.0);
  float rastro = fract((uCabeca - aAng) / 6.2831853);
  vA = uPontos > 0.5 ? 1.0 : uFixo > 0.0 ? uFixo * atras : atras * (0.08 + 0.92*pow(1.0 - rastro, 3.0));
  gl_PointSize = uPontos > 0.5 ? 7.0 * uDpr * (6.0/z) * (0.75 + uEscala*1.5) : 1.0;
}`,c=`#version 300 es
precision highp float;
in float vA; uniform vec3 uCor; uniform float uPontos, uGeral; out vec4 o;
void main(){
  float a = vA;
  if (uPontos > 0.5) { vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard; a = exp(-r*r*18.0); }
  vec3 c = mix(uCor, vec3(1.0), uPontos > 0.5 ? 0.65 : 0.1);
  a *= uGeral;
  o = vec4(c * a, a);
}`;function l(e,t,n){let r=(t,n)=>{let r=e.createShader(t);if(e.shaderSource(r,n),e.compileShader(r),!e.getShaderParameter(r,e.COMPILE_STATUS))throw Error(e.getShaderInfoLog(r)||`shader`);return r},i=e.createProgram();if(e.attachShader(i,r(e.VERTEX_SHADER,t)),e.attachShader(i,r(e.FRAGMENT_SHADER,n)),e.linkProgram(i),!e.getProgramParameter(i,e.LINK_STATUS))throw Error(e.getProgramInfoLog(i)||`link`);let a={},o=e.getProgramParameter(i,e.ACTIVE_UNIFORMS);for(let t=0;t<o;t++){let n=e.getActiveUniform(i,t).name;a[n]=e.getUniformLocation(i,n)}return{p:i,u:a}}function u(e){let t=2600,n=e?e.quantidade:0,r=3500+n,i=new Float32Array(r*5),a=Math.PI*(3-Math.sqrt(5));for(let e=0;e<t;e++){let t=1-e/2599*2,n=Math.sqrt(1-t*t),r=a*e,o=1+(Math.random()-.5)*.02;i.set([Math.cos(r)*n*o,t*o,Math.sin(r)*n*o,1.6+Math.random()*1.4,+(Math.random()<.07)],e*5)}for(let e=0;e<900;e++){let n=Math.random()*2-1,r=Math.random()*Math.PI*2,a=Math.random()**.7*.82,o=Math.sqrt(1-n*n);i.set([Math.cos(r)*o*a,n*a,Math.sin(r)*o*a,.9+Math.random()*1,.25+Math.random()*.5],(t+e)*5)}for(let t=0;t<n&&e;t++){let n=Math.random()*Math.PI*2,r=e.interno+Math.random()**1.6*(e.externo-e.interno),a=(Math.random()-.5)*.025;i.set([Math.cos(n)*r,a,Math.sin(n)*r,1+Math.random()*1.3,Math.random()<.08?1:.4+Math.random()*.4],(3500+t)*5)}return{dados:i,total:r}}var d={cores:t,orbitas:[{raio:1.3,tiltX:.22,tiltZ:.38,vel:1,fase:0},{raio:1.46,tiltX:-.5,tiltZ:-.24,vel:-.72,fase:2.1},{raio:1.62,tiltX:1.05,tiltZ:.12,vel:.5,fase:4}],latitudes:[0,.5,-.5]};function f(t,f,p=d){let m=t.getContext(`webgl2`,{alpha:!0,premultipliedAlpha:!0,antialias:!0,powerPreference:`low-power`});if(!m)return null;let h=l(m,a,o),g=l(m,s,c),_=p.cores,v=p.orbitas,y=p.latitudes,{dados:b,total:x}=u(p.anel),S=m.createVertexArray();m.bindVertexArray(S);let C=m.createBuffer();m.bindBuffer(m.ARRAY_BUFFER,C),m.bufferData(m.ARRAY_BUFFER,b,m.STATIC_DRAW);let w=m.getAttribLocation(h.p,`aPos`),T=m.getAttribLocation(h.p,`aTam`),E=m.getAttribLocation(h.p,`aInt`);m.enableVertexAttribArray(w),m.vertexAttribPointer(w,3,m.FLOAT,!1,20,0),m.enableVertexAttribArray(T),m.vertexAttribPointer(T,1,m.FLOAT,!1,20,12),m.enableVertexAttribArray(E),m.vertexAttribPointer(E,1,m.FLOAT,!1,20,16);let D=new Float32Array(257);for(let e=0;e<=256;e++)D[e]=e/256*Math.PI*2;let O=m.createVertexArray();m.bindVertexArray(O);let k=m.createBuffer();m.bindBuffer(m.ARRAY_BUFFER,k),m.bufferData(m.ARRAY_BUFFER,D,m.STATIC_DRAW);let A=m.getAttribLocation(g.p,`aAng`);m.enableVertexAttribArray(A),m.vertexAttribPointer(A,1,m.FLOAT,!1,4,0),m.bindVertexArray(null),m.enable(m.BLEND),m.blendFunc(m.ONE,m.ONE);let j=`ocioso`,M=[..._.ocioso],N=0,P=0,F=0,I=0,L=0,R=0,z=1,B=performance.now(),V=0,H=0,U=0,W=!0,G=0,K=0,q=1,J=()=>{q=Math.min(window.devicePixelRatio||1,2);let e=t.getBoundingClientRect();G=Math.max(1,Math.round(e.width*q)),K=Math.max(1,Math.round(e.height*q)),(t.width!==G||t.height!==K)&&(t.width=G,t.height=K)},Y=new ResizeObserver(J);Y.observe(t),J();let X=t=>{if(!W)return;if(U=requestAnimationFrame(X),document.hidden||document.documentElement.dataset.forma===`humanoide`){B=t;return}let a=e.alvo>.02||e.nivel>.02?60:p.qps??i[j];if(t-V<1e3/a-2)return;V=t;let o=Math.min(.1,Math.max(0,(t-B)/1e3));B=t;let s=o*(p.ritmo??1);L+=s,H++,e.nivel+=(e.alvo-e.nivel)*Math.min(1,o*14);let c=j===`desligado`?0:Math.min(1,e.nivel*1.6),l=Math.min(1,o/.22),u=_[j];for(let e=0;e<3;e++)M[e]+=(u[e]-M[e])*l;let d=n[j]+(j===`falando`?c*.25:0),b=j===`desligado`?.22:.5;F+=(d-F)*Math.min(1,o/b),I+=(r[j]-I)*Math.min(1,o/b),j===`desligado`&&F<.01&&(F=0),j===`desligado`&&Math.abs(I)<.01&&(I=0),N+=F*s,P+=I*s,R+=((j===`desligado`?1:j===`ocioso`?.4:0)-R)*l;let C=j===`desligado`?.55+.12*Math.sin(L*1.4):1;z+=(C-z)*l;let w=.46*Math.min(G,K)/K*(p.tamanho??1);f?.(c),m.viewport(0,0,G,K),m.clearColor(0,0,0,0),m.clear(m.COLOR_BUFFER_BIT);let T=G/K,E=.34+Math.sin(L*.11)*.06,D=j===`falando`?-1:j===`escutando`?1:j===`pensando`?-.6:.25;m.useProgram(h.p),m.uniform1f(h.u.uTempo,L),m.uniform1f(h.u.uRot,N),m.uniform1f(h.u.uInc,E),m.uniform1f(h.u.uAmp,c),m.uniform1f(h.u.uOnda,D),m.uniform1f(h.u.uPulso,R),m.uniform1f(h.u.uEscala,w),m.uniform1f(h.u.uAspecto,T),m.uniform1f(h.u.uDpr,q),m.uniform1f(h.u.uGeral,z),m.uniform3f(h.u.uCor,M[0],M[1],M[2]),m.bindVertexArray(S),m.drawArrays(m.POINTS,0,x),m.useProgram(g.p),m.uniform1f(g.u.uTempo,L),m.uniform1f(g.u.uRot,N),m.uniform1f(g.u.uInc,E),m.uniform1f(g.u.uEscala,w),m.uniform1f(g.u.uAspecto,T),m.uniform1f(g.u.uDpr,q),m.uniform1f(g.u.uGeral,z*(j===`desligado`?.7:1)),m.uniform3f(g.u.uCor,M[0],M[1],M[2]),m.bindVertexArray(O),m.uniform1f(g.u.uPontos,0),m.uniform1f(g.u.uTiltX,0),m.uniform1f(g.u.uTiltZ,0),m.uniform1f(g.u.uCabeca,0);for(let e of y)m.uniform1f(g.u.uAltura,e*(1+c*.04)),m.uniform1f(g.u.uRaio,Math.sqrt(1-e*e)*1.005*(1+c*.04)),m.uniform1f(g.u.uFixo,e===0?.16:.08),m.drawArrays(m.LINE_STRIP,0,257);m.uniform1f(g.u.uAltura,0),m.uniform1f(g.u.uFixo,0);for(let e of v){let t=((e.fase+P*e.vel)%(Math.PI*2)+Math.PI*2)%(Math.PI*2);m.uniform1f(g.u.uRaio,e.raio*(1+c*.05)),m.uniform1f(g.u.uTiltX,e.tiltX+(j===`pensando`?Math.sin(L*.7+e.fase)*.12:0)),m.uniform1f(g.u.uTiltZ,e.tiltZ),m.uniform1f(g.u.uCabeca,t),m.uniform1f(g.u.uPontos,0),m.drawArrays(m.LINE_STRIP,0,257),m.uniform1f(g.u.uPontos,1),m.drawArrays(m.POINTS,0,1)}m.bindVertexArray(null)};return U=requestAnimationFrame(X),{parar:()=>{W=!1,cancelAnimationFrame(U),Y.disconnect()},definirVisual:e=>{j=e},info:()=>({rotacao:N,cor:M.map(e=>Math.round(e*255)),quadros:H})}}export{f as n,d as t};