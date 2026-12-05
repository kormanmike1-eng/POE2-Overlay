chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
 if(!sender.tab || !sender.url?.startsWith('https://www.pathofexile.com/trade2/search/poe2/'))return;
 if(msg.type!=='trade-sync')return;
 fetch('http://127.0.0.1:28743/sync',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...msg,url:sender.url})}).then(r=>r.json()).then(reply).catch(()=>reply({}));return true;
});