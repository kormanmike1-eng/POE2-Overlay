(()=>{
 const source=crypto.randomUUID();let searchPath=location.pathname;
 const seen=new Set(), fresh=new Map(), buttons=new Map();let initialized=false,busy=false,pending=false,wasLive=false,limited=false,session=null;
 function itemName(row){
 const nodes=row.querySelectorAll('.itemHeader,.item-header,.itemName,.item-name,.itemBoxContent .header,.item-box .header,.itemPopupContainer .header,.item-popup .header,.item-box .item-name,.item-box .itemName,.itemHeader .itemName,.itemHeader .typeLine,.item-name,.itemName,.item-name-text,.itemHeader .name,.itemHeader .typeLine,.item-header .name,.item-header .type-line,.itemName .lc,.itemHeader .lc,.item-header .lc,.itemName .name,.itemName .typeLine,.item-popup .name,.item-popup .typeLine,.item-box .name,.item-box .typeLine,[data-item-name]');
 const names=[...nodes].map(n=>(n.getAttribute('data-item-name')||n.textContent).trim().replace(/\s+/g,' ')).filter(Boolean);return [...new Set(names)].filter(n=>!names.some(other=>other!==n&&other.includes(n))).join(' ').slice(0,160)||([...row.querySelectorAll('div,span')].find(n=>n.children.length===0&&n.textContent.trim()==='Item Level:')?.closest('.item-box')?.querySelector('.header')?.textContent.trim())||'Item name unavailable';
 }
 function scan(){
 if(location.pathname!==searchPath){searchPath=location.pathname;seen.clear();fresh.clear();buttons.clear();initialized=false;session=null;pending=true;}
 const blocked=/rate limit exceeded/i.test(document.body.textContent);if(blocked!==limited){limited=blocked;pending=true;if(limited)fresh.clear();}
 const live=/\/live\/?$/.test(location.pathname);if(live!==wasLive){initialized=false;fresh.clear();pending=true;wasLive=live;}
 const candidates=[...document.querySelectorAll('button,a,[role=button]')].filter(b=>!b.disabled&&/^(go to hideout|travel to hideout)$/i.test(b.textContent.trim()));
 const current=new Set();
 for(const b of candidates){
 const row=b.closest('.resultset > .row,.resultset .result')||b.closest('[data-id],.resultset .row');if(!row)continue;
 const id=row.getAttribute('data-id')||(row.querySelector('[data-id]')?.getAttribute('data-id')||row.textContent.replace(/listed\s+(just now|\d+\s+\w+\s+ago)/gi,'').replace(/\s+/g,' ').slice(0,500));if(current.has(id))continue;current.add(id);buttons.set(id,b);
 const raw=row.querySelector('.price,.listing-price,[data-price],.price-label')?.textContent.trim()||row.textContent;
 const match=raw.match(/(?:Asking Price:\s*)?(\d+(?:\.\d+)?)\s*[×x]?\s*(Divine Orb|Exalted Orb|Chaos Orb|Mirror of Kalandra|Regal Orb|Orb of Alchemy|Orb of Annulment)/i);
 if(match){if(!limited&&live&&initialized&&!seen.has(id)){fresh.set(id,{id,name:itemName(row),price:Number(match[1]),currency:match[2],time:Date.now()});pending=true;}if(fresh.has(id)){const item=fresh.get(id),name=itemName(row);if(name!=='Item name unavailable'&&name!==item.name){item.name=name;pending=true;}}seen.add(id);}
 }
 for(const id of buttons.keys())if(!current.has(id)){buttons.delete(id);if(fresh.delete(id))pending=true;}
 initialized=live;
 while(fresh.size>100)fresh.delete(fresh.keys().next().value);
 }
 let queued=false;new MutationObserver(()=>{if(!queued){queued=true;queueMicrotask(()=>{queued=false;scan();if(pending)sync()})}}).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['disabled','class','data-id','data-price','aria-disabled','title']});
 scan();
 async function sync(){if(busy){pending=true;return;}busy=true;pending=false;try{
 const reply=await chrome.runtime.sendMessage({type:'trade-sync',url:location.href,live:/\/live\/?$/.test(location.pathname),limited,session,source,items:[...fresh.values()].reverse().slice(0,100)});
 if(Number.isInteger(reply?.session)&&reply.session!==session){session=reply.session;seen.clear();fresh.clear();buttons.clear();initialized=false;scan();pending=true;return;}
 if(!limited&&reply?.command&&/\/live\/?$/.test(location.pathname)){scan();const b=buttons.get(reply.command);if(b?.isConnected&&!b.disabled)b.click();}
 }catch{}finally{busy=false;if(pending)queueMicrotask(sync)}}
 document.addEventListener('visibilitychange',()=>{scan();sync()});window.addEventListener('focus',()=>{scan();sync()});
 setInterval(()=>{scan();sync()},500);sync();
})();