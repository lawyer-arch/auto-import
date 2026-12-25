const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=n=>Math.round(n).toLocaleString('ru-RU'),rub=n=>n?num(n)+' ₽':'Цена по запросу';
const plural=(n,a,b,c)=>{const x=n%100,y=n%10;return x>10&&x<20?c:y===1?a:y>1&&y<5?b:c};
const T={country:{china:'Китай',korea:'Корея',japan:'Япония',usa:'США',uae:'ОАЭ',europe:'Европа'},cur:{china:'¥',korea:'₩',japan:'¥',usa:'$',uae:'AED',europe:'€'},
 fuel:{petrol:'бензин',diesel:'дизель',hybrid:'гибрид',erev:'последовательный гибрид',electric:'электро',gas:'газ'},transmission:{at:'автомат',mt:'механика',cvt:'вариатор',dct:'робот',single:'редуктор'},
 drive:{fwd:'передний',rwd:'задний',awd:'полный'},body:{suv:'кроссовер',sedan:'седан',wagon:'универсал',minivan:'минивэн',hatchback:'хэтчбек',coupe:'купе',pickup:'пикап'},
 options:{sunroof:'Люк или панорама',seat_vent:'Вентиляция сидений',seat_heat_rear:'Подогрев задних сидений',wheel_heat:'Подогрев руля',acc:'Адаптивный круиз',hud:'Проекция на стекло',cam360:'Камера 360°',bsm:'Контроль слепых зон',tailgate:'Электропривод багажника',soft_close:'Доводчики дверей',massage:'Массаж сидений',air_susp:'Адаптивная подвеска'}};
const store={get(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch{return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};
async function api(u,o){const r=await fetch(u,o),d=await r.json().catch(()=>({}));if(!r.ok){const e=new Error(typeof d.detail==='string'?d.detail:'Проверьте заполнение полей');e.status=r.status;throw e}return d}
function toast(t){$('.toast')?.remove();const e=document.createElement('div');e.className='toast';e.role='status';e.textContent=t;document.body.append(e);setTimeout(()=>e.remove(),2800)}
const cfg=api('/api/config');cfg.catch(()=>{});
let fav=store.get('fav',[]),cmp=store.get('cmp',[]),CFG=null;
// цена с доставкой: город выбирается в каталоге
function delivery(total){const c=store.get('city',''),x=CFG?.cities.find(a=>a[0]===c);return x&&x[1]&&total?{city:c,ship:x[1],ins:Math.round(total*CFG.insurance_pct/100)}:null}
const specs=l=>[l.mileage_km!=null&&num(l.mileage_km)+' км',l.engine_cc&&(l.engine_cc/1000).toFixed(1).replace('.',',')+' л',l.power_hp&&l.power_hp+' л.с.',T.fuel[l.fuel]].filter(Boolean).join(', ');
const isNew=l=>l.added_at&&Date.now()/1e3-l.added_at<86400;
function origin(l){const c=' '+T.cur[l.country];if(l.kind==='sold')return'продана за '+num(l.sold_price||0)+c;if(l.kind==='auction')return l.price?'старт '+num(l.price)+c:'старт не объявлен';return l.price?'в стране покупки '+num(l.price)+c:''}
function card(l){const d=delivery(l.total_rub),t=[];if(l.active===0)t.push(['','снята с продажи']);else if(isNew(l))t.push(['g','новое']);if(l.no_accident&&l.kind!=='sold')t.push(['g','без ДТП']);if(l.prev_price>l.price)t.push(['o','цена снижена']);if(l.grade)t.push(['','оценка '+l.grade]);if(l.sanctioned)t.push(['o','санкционный']);
 return `<article class="car"><div class="ph">${l.image?`<img src="${esc(l.image)}" alt="${esc(l.brand+' '+l.model)}" loading="lazy" referrerpolicy="no-referrer">`:''}</div><div class="tags">${t.slice(0,3).map(x=>`<span class="tag ${x[0]}">${esc(x[1])}</span>`).join('')}</div><div class="b"><h3><a href="/cars/${encodeURIComponent(l.id)}">${esc(l.brand)} ${esc(l.model)}, ${l.year}</a></h3><div class="sm mute">${esc(specs(l))}</div>${l.auction_date?`<div class="sm">${l.kind==='sold'?'Торги прошли':'Торги'} ${l.auction_date.split('-').reverse().join('.')}</div>`:''}<div class="pr">${l.kind==='auction'&&l.total_rub?'от ':''}${rub(d?l.total_rub+d.ship+d.ins:l.total_rub)}</div><div class="sm mute">${d?'с доставкой: '+esc(d.city):'под ключ, Владивосток'}<br>${esc(origin(l))}</div>
 <div class="acts"><button class="chip" data-fav="${esc(l.id)}" aria-pressed="${fav.includes(l.id)}">Избранное</button><button class="chip" data-cmp="${esc(l.id)}" aria-pressed="${cmp.includes(l.id)}">Сравнить</button></div></div></article>`}
const bill=(c,d)=>`${c.lines.map(x=>`<tr><td>${esc(x.label)}</td><td>${num(x.rub)} ₽</td></tr>`).join('')}<tr class="sum"><td>Итого во Владивостоке</td><td>${num(c.total)} ₽</td></tr>${d?`<tr><td>Автовоз: ${esc(d.city)}, ориентир</td><td>${num(d.ship)} ₽</td></tr><tr><td>Страховка перевозки</td><td>${num(d.ins)} ₽</td></tr><tr class="sum"><td>Итого с доставкой</td><td>${num(c.total+d.ship+d.ins)} ₽</td></tr>`:''}`;
function order(kind,lot='',sub='',comment=''){const d=$('#od'),f=$('form',d);$('#odT').textContent=kind;$('#odS').textContent=sub||'Оставьте номер, и мы перезвоним в рабочее время.';const z=f.elements;z.kind.value=kind;z.lot_id.value=lot;z.comment.value=comment;$('.msg',f).textContent='';if(!d.open)d.showModal();z.phone.focus()}
document.addEventListener('click',e=>{const t=e.target,b=t.closest('[data-fav],[data-cmp],[data-order],[data-close]');
 if(t.tagName==='DIALOG')t.close();if(!b)return;
 if(b.matches('[data-close]'))b.closest('dialog').close();
 else if(b.dataset.order!==undefined)order(b.dataset.order,b.dataset.lot,b.dataset.sub);
 else{const isF=b.dataset.fav!==undefined,id=isF?b.dataset.fav:b.dataset.cmp;let a=isF?fav:cmp;
  if(a.includes(id))a=a.filter(x=>x!==id);else if(!isF&&a.length>=3){toast('Сравнить можно до 3 машин');return}else a=[...a,id];
  if(isF)store.set('fav',fav=a);else store.set('cmp',cmp=a);
  $$(isF?'[data-fav]':'[data-cmp]').forEach(x=>{if((isF?x.dataset.fav:x.dataset.cmp)===id)x.setAttribute('aria-pressed',a.includes(id))});document.dispatchEvent(new Event('marks'))}});
document.addEventListener('submit',async e=>{const f=e.target,z=f.elements;if(!f.matches('[data-lead]'))return;e.preventDefault();const m=$('.msg',f),b=$('button:not([type=button])',f),say=(t,c)=>{m.textContent=t;m.className='msg '+c};
 if(z.phone.value.replace(/\D/g,'').length<10){say('Укажите телефон полностью','err');z.phone.focus();return}if(!z.agree.checked){say('Отметьте согласие на обработку данных','err');return}
 b.disabled=true;const parts=$$('[data-part]',f).filter(x=>x.value).map(x=>x.dataset.part+': '+x.value);
 try{await api('/api/orders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:z.name.value,phone:z.phone.value,comment:[...parts,z.comment?.value].filter(Boolean).join('\n'),kind:z.kind?.value||f.dataset.kind||'Заявка',lot_id:z.lot_id?.value||'',page:location.pathname+location.search.slice(0,200),agree:true,website:z.website.value})});f.reset();say('Заявка принята, мы перезвоним.','ok')}
 catch(x){say(x.status?x.message:'Не отправилось. Позвоните нам, пожалуйста.','err')}b.disabled=false});
$('.burger').onclick=e=>{const o=$('#nav').classList.toggle('open');e.target.setAttribute('aria-expanded',o)};
$$('#nav a').forEach(a=>{if(a.pathname!=='/'&&a.pathname+a.search===location.pathname+location.search)a.setAttribute('aria-current','page')});
cfg.then(c=>{CFG=c;const n={max:'MAX',telegram:'Telegram',whatsapp:'WhatsApp',vk:'ВКонтакте'},s=Object.entries(c.social).filter(x=>x[1]);if(s.length)$('#soc').innerHTML='<h3>Мы на связи</h3><div class="row">'+s.map(([k,u])=>`<a href="${esc(u)}" target="_blank" rel="noopener"><img class="qr" src="/qr/${k}.svg" alt="">${n[k]||esc(k)}</a>`).join('')+'</div>'}).catch(()=>{});
