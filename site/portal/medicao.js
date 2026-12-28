/* Medição do CNPJ Vigia. Mapa completo em docs/medicao.md.
   Regra: nunca enviar CNPJ, razão social, nome, telefone ou valor digitado. */
(()=>{
const GA='G-FCJVKV40Q7',d=document,w=window,q=new URLSearchParams(location.search);
const guarda=(k,v)=>{try{return v===undefined?localStorage.getItem(k):v===null?localStorage.removeItem(k):localStorage.setItem(k,v)}catch(e){return null}};
if(q.get('interno')==='1')guarda('cv_interno','1');
if(q.get('interno')==='0')guarda('cv_interno',null);
const ativo=location.hostname==='cnpjvigia.com.br'&&guarda('cv_interno')!=='1';
w.dataLayer=w.dataLayer||[];
const gtag=function(){w.dataLayer.push(arguments)};
const b=d.body.dataset,ctx={tipo_pagina:b.tipo||'outra'};
if(b.editoria)ctx.editoria=b.editoria;
if(b.materia)ctx.materia=b.materia;
if(ativo){
 gtag('consent','default',{ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied',analytics_storage:'granted'});
 gtag('js',new Date());
 gtag('config',GA,{...ctx,allow_google_signals:false,allow_ad_personalization_signals:false});
 const s=d.createElement('script');s.async=true;s.src='https://www.googletagmanager.com/gtag/js?id='+GA;d.head.appendChild(s);
}
w.cvEventos=[];
w.cvMede=(nome,p)=>{const dados={...ctx,...p};w.cvEventos.push([nome,dados]);if(ativo)gtag('event',nome,{...dados,transport_type:'beacon'})};

d.addEventListener('click',e=>{
 const a=e.target.closest&&e.target.closest('a[href]');if(!a)return;
 const h=a.getAttribute('href');
 const zona=a.closest('[data-zona]'),local=zona?zona.dataset.zona:'texto';
 if(h==='/#consulta'||h==='#consulta')return cvMede('clique_consulta',{local});
 if(h==='#espera')return cvMede('clique_lista_espera',{local});
 if(h==='/calculadora-limite-mei')return cvMede('clique_calculadora',{local});
 if(/^\/noticias\/(?!editoria\/|feed|politica)[\w-]+/.test(h))cvMede('clique_materia',{local,destino:h.split('/')[2]});
},true);

const fim=d.querySelector('.fontes');
if(b.tipo==='materia'&&fim&&'IntersectionObserver'in w){
 const inicio=Date.now(),minimo=Math.min(45,Math.max(15,(+b.minutos||2)*15))*1000;let visto=false,feito=false;
 const confere=()=>{if(visto&&!feito&&Date.now()-inicio>=minimo){feito=true;cvMede('leitura_concluida',{})}};
 new IntersectionObserver(es=>{if(es.some(x=>x.isIntersecting)){visto=true;confere();setTimeout(confere,Math.max(0,minimo-(Date.now()-inicio))+50)}}).observe(fim);
}
})();
