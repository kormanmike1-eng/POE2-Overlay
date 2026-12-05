chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
 if(!sender.tab || !sender.url?.startsWith('https://www.pathofexile.com/trade2/search/poe2/'))return;
 if(msg.type!=='trade-sync')return;
 fetch('http://127.0.0.1:28743/sync',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...msg,url:msg.url||sender.url})}).then(r=>r.ok?r.json():({error:'Bridge HTTP '+r.status})).then(reply).catch(()=>reply({error:'Local bridge unavailable'}));return true;
});