document.addEventListener('DOMContentLoaded', () => {
  const container = document.getElementById('postsContainer');
  if (!container) return;
  const search = document.getElementById('marketplaceSearchInput');
  let category = '', subcategory = '', type = '';
  let pending;
  const make = (tag, cls, value) => { const el=document.createElement(tag); if(cls) el.className=cls; el.textContent=value || ''; return el; };
  async function load() {
    pending?.abort(); pending=new AbortController();
    container.replaceChildren(make('p','posts-loading-msg','Loading listings…'));
    const params = new URLSearchParams(); if(search?.value.trim()) params.set('search',search.value.trim()); if(category) params.set('category',category); if(subcategory) params.set('subcategory',subcategory); if(type) params.set('type',type);
    try {
      const response=await fetch(`/api/items/?${params}`,{signal:pending.signal}); if(!response.ok) throw new Error(); const data=await response.json();
      container.replaceChildren();
      if(!data.items.length) { container.append(make('p','posts-empty-msg','No listings found.')); return; }
      data.items.forEach(item => {
        const card=make('article','post-card');
        if(item.image_url) { const wrap=make('div','post-image-wrapper',''); const img=document.createElement('img'); img.src=item.image_url; img.alt=item.title; img.className='post-image-placeholder'; wrap.append(img); card.append(wrap); }
        card.tabIndex=0; card.setAttribute('role','link'); card.setAttribute('aria-label',`Open ${item.title}`); const info=make('div','post-info',''); info.append(make('h3','post-title',item.title),make('p','post-desc',item.description),make('span','post-price',`${item.type_display} · ${item.price ? item.price+' ₸' : 'Price on request'}${item.condition_display ? ' · '+item.condition_display : ''}`));
        card.addEventListener('click',()=>window.location.href=`/items/${item.id}/`); card.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();window.location.href=`/items/${item.id}/`;}}); card.append(info); container.append(card);
      });
    } catch (error) { if(error.name!=='AbortError')container.replaceChildren(make('p','posts-empty-msg','Could not load listings. Please try again.')); }
  }
  document.getElementById('marketplaceSearchBtn')?.addEventListener('click',load);
  search?.addEventListener('keydown',e=>{if(e.key==='Enter')load();});
  document.querySelectorAll('.filter-pill').forEach(btn=>btn.addEventListener('click',()=>{document.querySelectorAll('.filter-pill').forEach(x=>x.classList.remove('active'));btn.classList.add('active');const value=btn.textContent.trim();type=value==='All'?'':value;load();}));
  document.querySelectorAll('.category-item[data-category]').forEach(el=>{const activate=()=>{category=el.dataset.category==='all'?'':el.dataset.category;subcategory=el.dataset.subcategory||'';load();};el.addEventListener('click',activate);el.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&el.tagName!=='A'){e.preventDefault();activate();}});});
  load();
});
