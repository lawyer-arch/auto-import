(async()=>{const c=await cfg.catch(()=>null);if(c){const m=c.manager;if(m?.name)$('#mgr').textContent=m.name+', '+m.role;
  if(c.reviews.length){$('#rvG').innerHTML=c.reviews.map(r=>`<figure class="car" style="margin:0"><img class="ph" src="${esc(r.image)}" alt="${esc(r.title)}" loading="lazy"><figcaption class="b"><b>${esc(r.title)}</b>${esc(r.text||'')}</figcaption></figure>`).join('');$('#reviews').hidden=false}}
 let cur;const G=$('#frG');async function load(k){cur=k;G.innerHTML='<div class="sk"></div>'.repeat(4);$('#frA').href='/catalog?country='+k;
  try{const [d,m]=await Promise.all([api('/api/lots?per_page=8&country='+k),api('/api/meta?country='+k)]);if(cur!==k)return;G.innerHTML=d.lots.map(card).join('')||'<p>Пока нет машин.</p>';$('#frI').textContent=`В разделе ${num(d.total)} ${plural(d.total,'машина','машины','машин')}`+(m.fresh?`, за сутки добавлено ${num(m.fresh)}`:'');
   const all=Object.values(m.countries).reduce((a,b)=>a+b,0);$('#cnt').textContent=`Сейчас в каталоге ${num(all)} ${plural(all,'машина','машины','машин')} с готовым расчётом.`;return d}
  catch{if(cur===k)G.innerHTML='<p>Каталог временно недоступен. Обновите страницу чуть позже.</p>'}}
 $$('[data-c]').forEach(b=>b.onclick=()=>{$$('[data-c]').forEach(x=>x.setAttribute('aria-pressed',x===b));load(b.dataset.c)});
 $$('[data-from]').forEach(a=>a.onclick=()=>{$('[data-part="Откуда"]').value=a.dataset.from});
 const d=await load('china'),x=d?.lots.find(l=>l.total_rub);if(x){const l=await api('/api/lots/'+encodeURIComponent(x.id)).catch(()=>null);if(l?.calc){$('#exT').textContent=`Пример: ${l.brand} ${l.model}, ${l.year}`;$('#exB').innerHTML=bill(l.calc)}}
})();
