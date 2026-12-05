(()=>{
 const source=crypto.randomUUID();let session=null,limited=false;let stats={rows:0,buttons:0,prices:0};
 const seen=new Set(), fresh=new Map(), buttons=new Map();let initialized=false,busy=false,pending=false,wasLive=false;
 function itemName(row){
 const nodes=row.querySelectorAll('.itemHeader,.item-header,.itemName,.item-name,.itemBoxContent .header,.item-box .header,.itemPopupContainer .header,.item-popup .header,.item-box .item-name,.item-box .itemName,.itemHeader .itemName,.itemHeader .typeLine,.item-name,.itemName,.item-name-text,.itemHeader .name,.itemHeader .typeLine,.item-header .name,.item-header .type-line,.itemName .lc,.itemHeader .lc,.item-header .lc,.itemName .name,.itemName .typeLine,.item-popup .name,.item-popup .typeLine,.item-box .name,.item-box .typeLine,[data-item-name]');
 const names=[...nodes].map(n=>(n.getAttribute('data-item-name')||n.textContent).trim().replace(/\s+/g,' ')).filter(Boolean);return [...new Set(names)].filter(n=>!names.some(other=>other!==n&&other.includes(n))).join(' ').slice(0,160)||([...row.querySelectorAll('div,span')].find(n=>n.children.length===0&&n.textContent.trim()==='Item Level:')?.closest('.item-box')?.querySelector('.header')?.textContent.trim())||'Item name unavailable';
 }
 function scan(){
 limited=/rate limit exceeded/i.test(document.body.innerText);if(limited&&fresh.size){fresh.clear();pending=true;}
 const live=/\/live\/?$/.test(location.pathname);if(live!==wasLive){initialized=false;fresh.clear();pending=true;wasLive=live;}
 const candidates=[...document.querySelectorAll('.resultset button,.resultset a,.resultset [role=button]')].filter(b=>!b.disabled&&/^(go to hideout|travel to hideout)$/i.test(b.textContent.trim()));
 stats={rows:document.querySelectorAll('.resultset > .row,.resultset .result').length,buttons:candidates.length,prices:0};
 const current=new Set();let rank=0;
 for(const b of candidates){
 const row=b.closest('.resultset > .row,.resultset .result')||b.closest('[data-id],.resultset .row');if(!row)continue;
 const id=row.getAttribute('data-id')||(row.querySelector('[data-id]')?.getAttribute('data-id')||row.innerText.replace(/listed\s+(just now|\d+\s+\w+\s+ago)/gi,'').replace(/\s+/g,' ').slice(0,500));if(current.has(id))continue;current.add(id);buttons.set(id,b);const position=rank++;
 const raw=row.querySelector('.price,.listing-price,[data-price],.price-label')?.textContent.trim()||row.innerText;
 const match=raw.match(/(?:Asking Price:\s*)?(\d+(?:\.\d+)?)\s*[×x]?\s*(Divine Orb|Exalted Orb|Chaos Orb|Mirror of Kalandra|Regal Orb|Orb of Alchemy|Orb of Annulment)/i);
 if(match){stats.prices++;if(!limited&&live&&initialized&&!seen.has(id)){fresh.set(id,{id,name:itemName(row),price:Number(match[1]),currency:match[2],time:Date.now(),position});pending=true;}if(fresh.has(id)){const item=fresh.get(id),name=item.name==='Item name unavailable'?itemName(row):item.name;if(item.position!==position){item.position=position;pending=true;}if(name!=='Item name unavailable'&&name!==item.name){item.name=name;pending=true;}}seen.add(id);}
 }
 for(const id of buttons.keys())if(!current.has(id)){buttons.delete(id);fresh.delete(id);}
 initialized=live;
 
 }
 let queued=false;new MutationObserver(()=>{if(!queued){queued=true;queueMicrotask(()=>{queued=false;scan();if(pending)sync()})}}).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['disabled']});
 scan();
 async function sync(){if(busy)return;busy=true;pending=false;try{
 const reply=await chrome.runtime.sendMessage({type:'trade-sync',url:location.href,live:/\/live\/?$/.test(location.pathname),session,source,limited,stats,items:[...fresh.values()].sort((a,b)=>a.position-b.position)});
 if(Number.isInteger(reply?.session)&&reply.session!==session){const previous=session;session=reply.session;if(previous!==null){fresh.clear();}pending=true;return;}
 if(!limited&&reply?.command&&/\/live\/?$/.test(location.pathname)){scan();const b=buttons.get(reply.command);if(b?.isConnected&&!b.disabled)b.click();}
 }catch{}finally{busy=false;if(pending)sync()}}
 setInterval(()=>{scan();sync()},500);sync();
})();