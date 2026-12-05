(()=>{
 const seen=new Set(), fresh=new Map(), buttons=new Map();let initialized=false,busy=false,pending=false;
 function scan(){
 const candidates=[...document.querySelectorAll('button,a,[role=button]')].filter(b=>!b.disabled&&/^(go to hideout|travel to hideout)$/i.test(b.textContent.trim()));
 const current=new Set();
 for(const b of candidates){
 const row=b.closest('[data-id],.resultset > .row,.resultset .result,.resultset .row');if(!row)continue;
 const id=row.getAttribute('data-id')||row.innerText.replace(/\s+/g,' ').slice(0,500);if(current.has(id))continue;current.add(id);buttons.set(id,b);
 const raw=row.querySelector('.price,.listing-price,[data-price],.price-label')?.textContent.trim()||row.innerText;
 const match=raw.match(/(?:Asking Price:\s*)?(\d+(?:\.\d+)?)\s*[×x]?\s*(Divine Orb|Exalted Orb|Chaos Orb|Mirror of Kalandra|Regal Orb|Orb of Alchemy|Orb of Annulment)/i);
 if(match){if(initialized&&!seen.has(id)){fresh.set(id,{id,name:(row.querySelector('.item-name,.itemName,.item-name-text,.itemHeader .name,.itemHeader .typeLine,.item-header .name,.item-header .type-line')?.textContent.trim()||'Unknown item').slice(0,160),price:Number(match[1]),currency:match[2],time:Date.now()});pending=true;}seen.add(id);}
 }
 for(const id of buttons.keys())if(!current.has(id)){buttons.delete(id);fresh.delete(id);}
 if(current.size)initialized=true;
 while(fresh.size>100)fresh.delete(fresh.keys().next().value);
 }
 let queued=false;new MutationObserver(()=>{if(!queued){queued=true;queueMicrotask(()=>{queued=false;scan();if(pending)sync()})}}).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['disabled']});
 scan();
 async function sync(){if(busy)return;busy=true;pending=false;try{
 const reply=await chrome.runtime.sendMessage({type:'trade-sync',url:location.href,items:[...fresh.values()].reverse().slice(0,100)});
 if(reply?.command){scan();const b=buttons.get(reply.command);if(b?.isConnected&&!b.disabled)b.click();}
 }catch{}finally{busy=false;if(pending)sync()}}
 setInterval(()=>{scan();sync()},500);sync();
})();