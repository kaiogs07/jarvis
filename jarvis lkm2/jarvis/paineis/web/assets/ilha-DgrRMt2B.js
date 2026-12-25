import"./fontes-Q9YX4GIQ.js";/* empty css               */import{i as e,n as t,r as n}from"./ponte-DnbmCRUA.js";var r={LISTENING:`ouvindo`,THINKING:`pensando`,PROCESSING:`pensando`,SPEAKING:`falando`,MUTED:`mudo`},i=document.getElementById(`raiz`);i.innerHTML=`
  <div class="ilha entrando" data-forma="compacta" data-estado="espera">
    <div class="topo">
      <div class="asa esq"><span class="orbe"></span><span class="marca"></span></div>
      <div class="vao"></div>
      <div class="asa dir">
        <span class="ouvindo-rotulo">Ouvindo</span>
        <span class="ondas"><i></i><i></i><i></i><i></i></span>
        <span class="miudo"></span>
      </div>
    </div>
    <div class="corpo resumo">
      <div class="agora"><span class="app"></span><span class="titulo"></span></div>
      <div class="chips"></div>
      <div class="rodape">
        <span class="dica"></span>
        <button type="button" class="encerrar" title="Encerrar o Jarvis">Encerrar</button>
      </div>
    </div>
    <div class="corpo aviso">
      <span class="aviso-titulo"></span>
      <span class="aviso-texto"></span>
    </div>
  </div>`;var a=i.querySelector(`.ilha`),o=e=>a.querySelector(e),s={compacta:{w:200,h:32}},c=`compacta`;function l(){let e=s[c]||s.compacta;a.style.width=`${e.w}px`,a.style.height=`${e.h}px`}function u(e,t){o(e).textContent=t?String(t):``}function d(e,t){let n=document.createElement(`span`);n.className=`chip`;let r=document.createElement(`b`);return r.textContent=e,n.append(r,document.createTextNode(t)),n}function f(e){u(`.marca`,e.nome||`Jarvis`),u(`.miudo`,e.clima),e.acento&&document.documentElement.style.setProperty(`--acento`,String(e.acento)),u(`.agora .app`,e.app),u(`.agora .titulo`,e.titulo),o(`.agora`).classList.toggle(`vazia`,!e.app);let t=o(`.chips`);t.replaceChildren(),e.clima&&t.append(d(`Clima`,` ${e.clima}${e.cidade?` · ${e.cidade}`:``}`)),e.proximo&&t.append(d(`Agenda`,` ${e.proximo}`)),e.lembrete&&t.append(d(`Lembrete`,` ${e.lembrete}`)),u(`.dica`,e.dica)}e(e=>{switch(e.tipo){case`geo`:s=e.formas||s,document.documentElement.style.setProperty(`--barra`,`${Number(e.barra)||32}px`),document.documentElement.style.setProperty(`--entalhe`,`${Number(e.entalhe)||0}px`),l();break;case`forma`:c=String(e.forma)||`compacta`,a.dataset.forma=c,l();break;case`estado`:a.dataset.estado=r[String(e.estado)]||`espera`;break;case`resumo`:f(e);break;case`aviso`:u(`.aviso-titulo`,e.titulo),u(`.aviso-texto`,e.texto);break;case`entrar`:a.classList.remove(`saindo`),a.classList.add(`entrando`),requestAnimationFrame(()=>requestAnimationFrame(()=>a.classList.remove(`entrando`)));break;case`sair`:a.classList.add(`saindo`)}}),a.addEventListener(`click`,()=>n({tipo:`abrir`})),o(`.encerrar`).addEventListener(`click`,e=>{e.stopPropagation(),n({tipo:`encerrar`})}),t().then(()=>{l(),requestAnimationFrame(()=>{a.classList.remove(`entrando`),n({tipo:`pronto`})})});