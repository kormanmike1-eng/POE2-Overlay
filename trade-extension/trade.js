(() => {
 const host=document.createElement('div'); host.style.cssText='position:fixed;right:12px;top:110px;z-index:2147483647'; document.body.append(host);
 const root=host.attachShadow({mode:'open'});
 const style=document.createElement('style'); style.textContent=':host{font:13px Arial;color:white} section{background:#202020;border:1px solid #777;border-radius:6px;padding:8px;width:270px} button{background:#383838;color:white;border:1px solid #777;border-radius:4px;padding:5px;cursor:pointer} .row{display:flex;justify-content:space-between;align-items:center;gap:6px;margin:5px 0} small{color:#bbb}';root.append(style);
 const panel=document.createElement('section');root.append(panel);
 const heading=document.createElement('div');heading.className='row';heading.textContent='Yogiz POE2 Overlay | Live Trade';panel.append(heading);
 const toggle=document.createElement('button');toggle.textContent='Hide';heading.append(toggle);
 const body=document.createElement('div');panel.append(body);
 const status=document.createElement('small');body.append(status);
 const rows=document.createElement('div');body.append(rows);
 toggle.onclick=()=>{body.hidden=!body.hidden;toggle.textContent=body.hidden?'Show':'Hide'};
 let last='';
 function refresh(){
  const candidates=[...document.querySelectorAll('button,a,[role=button]')].filter(b=>!b.disabled && /^(go to hideout|travel to hideout)$/i.test(b.textContent.trim()));
  const found=[];
  for(const button of candidates){
   const listing=button.closest('[data-id],.resultset > .row,.resultset .result,.resultset .row');
   if(!listing || found.some(x=>x.listing===listing))continue;
   const price=listing.querySelector('.price,.listing-price,[data-price],.price-label');
   const value=price?.textContent.trim() || listing.innerText.match(/(?:~price|~b\/o|price:)\s*[^\n]+/i)?.[0] || 'Price unavailable';
   found.push({listing,button,value});if(found.length===5)break;
  }
  const signature=found.map(x=>(x.listing.getAttribute('data-id')||x.listing.innerText)+'|'+x.value).join('\n');
  status.textContent=found.length?'Showing first '+found.length+' visible results. Enable official Live Search and newest sorting.':'Waiting for visible trade results. Enable official Live Search on this page.';
  if(signature===last)return;last=signature;rows.replaceChildren();
  for(const x of found){const row=document.createElement('div');row.className='row';const p=document.createElement('span');p.textContent=x.value;const b=document.createElement('button');b.textContent='Go to Hideout';b.onclick=()=>{if(x.button.isConnected&&!x.button.disabled)x.button.click();else{last='';refresh()}};row.append(p,b);rows.append(row)}
 }
 let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;refresh()})}}).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['disabled']});refresh();
})();