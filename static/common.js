const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=n=>Math.round(n).toLocaleString('ru-RU'),rub=n=>n?num(n)+' ₽':'Цена по запросу';
const plural=(n,a,b,c)=>{const x=n%100,y=n%10;return x>10&&x<20?c:y===1?a:y>1&&y<5?b:c};
const store={get(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch{return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};
const flag=c=>`<svg class="flag" aria-hidden="true"><use href="#f-${c}"/></svg>`,icon=n=>`<svg class="i" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const isNew=l=>l.added_at&&Date.now()/1e3-l.added_at<86400,litres=c=>(c/1000).toFixed(1).replace('.',',')+' л';
async function api(u,o){const r=await fetch(u,o),d=await r.json().catch(()=>({}));if(!r.ok){const e=new Error(typeof d.detail==='string'?d.detail:'Проверьте заполнение полей');e.status=r.status;throw e}return d}
function toast(t){$('.toast')?.remove();const e=document.createElement('div');e.className='toast';e.role='status';e.textContent=t;document.body.append(e);setTimeout(()=>e.remove(),2800)}
// окно заявки: на главной только телефон, в каталоге ещё имя, вопрос и машина
const TITLES={'Заказ звонка':['Заказать звонок','Оставьте номер, перезвоним в рабочее время.'],'Заказ автомобиля':['Заказать этот автомобиль','Менеджер проверит машину, подтвердит цену и пришлёт фото.'],def:['Подберём машину под ваш бюджет','Перезвоним, покажем реальные варианты и посчитаем цену под ключ.']};
function order(kind,o={}){const d=$('#od'),z=$('form',d).elements;z.kind.value=kind;if(z.lot_id)z.lot_id.value=o.lot||'';if(z.comment)z.comment.value=o.comment||'';if($('#odP')){const t=TITLES[kind]||TITLES.def;$('#odT').textContent=t[0];$('#odP').textContent=t[1];$('#odS').textContent=o.sub||''}$('.msg',d).textContent='';if(!d.open)d.showModal();z.phone.focus()}
document.addEventListener('click',e=>{if(e.target.tagName==='DIALOG')return e.target.close();const b=e.target.closest('[data-order],[data-close]');if(!b)return;if(b.dataset.order===undefined)b.closest('dialog').close();else{e.preventDefault();order(b.dataset.order,b.dataset)}});
document.addEventListener('submit',async e=>{const f=e.target;if(!f.matches('[data-lead]'))return;e.preventDefault();const z=f.elements,m=$('.msg',f),b=$('button:not([type=button])',f),say=(t,c)=>{m.textContent=t;m.className='msg '+c};
 if(z.phone.value.replace(/\D/g,'').length<10){say('Укажите телефон полностью','err');z.phone.focus();return}if(!z.agree.checked){say('Отметьте согласие на обработку данных','err');return}
 b.disabled=true;const parts=$$('[data-part]',f).filter(x=>x.value).map(x=>x.dataset.part+': '+x.value);
 try{await api('/api/orders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:z.name?.value||'',phone:z.phone.value,comment:[...parts,z.comment?.value].filter(Boolean).join('\n'),kind:z.kind?.value||f.dataset.kind||'Заявка',lot_id:z.lot_id?.value||'',page:(location.pathname+location.search).slice(0,300),agree:true,website:z.website.value})});f.reset();say('Спасибо! Заявка принята, мы перезвоним.','good')}
 catch(x){say(x.status?x.message:'Не отправилось. Позвоните нам, пожалуйста.','err')}b.disabled=false});
