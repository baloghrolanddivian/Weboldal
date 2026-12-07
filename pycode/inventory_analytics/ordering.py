"""Ordering workspace for ERP inventory: grouped drafts and portable email HTML."""

import html
import json
import re
from pathlib import Path

SUPPLIER_EMAILS = {
    "Reményi": "szegedbolt@remenyi.hu",
}


def render_ordering(rows: list[dict], upload_route: str, dataset: str) -> str:
    signature_document = (Path(__file__).parent / "assets" / "balogh-roland-signature.html").read_text(encoding="utf-8")
    signature_body = re.search(r"<body\b([^>]*)>(.*?)</body\s*>", signature_document, re.I | re.S)
    signature = '<div data-order-signature="balogh-roland"' + signature_body[1] + '>' + signature_body[2] + '</div>'
    signature_json = json.dumps(signature).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    candidates = [row for row in rows if row.get("needs_order")]
    payload = json.dumps([
        {**{key: row[key] for key in ("sku", "name", "organization", "available", "policy_monthly_average", "suggested_order")},
         "unit": row.get("unit", "")}
        for row in candidates
    ], ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return '''
<style>
.erp-data-panel.order-panel table{min-width:0;width:100%}
.order-panel #order-table td small{max-width:none;white-space:normal;overflow:visible}
.order-panel #order-table td:first-child{white-space:normal;width:45%}
.order-panel #order-table td.order-supplier{white-space:normal;overflow-wrap:anywhere}
.order-panel label.item{display:flex;gap:12px;align-items:center;cursor:pointer}
.order-panel input[type=checkbox]{width:18px;height:18px;accent-color:#708d17;flex-shrink:0}
.order-controls,.order-actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:16px 27px;border-top:1px solid #e0e6e1}
.order-panel button,.order-panel summary{cursor:pointer}
.order-panel button{padding:11px 15px;background:#18221c;color:#fff;border:0;font:700 12px Manrope}
.order-panel button.secondary{background:#edf1ec;color:#17211b;border:1px solid #cdd5cf}
.order-panel button:disabled{opacity:.45;cursor:default}
.order-panel input,.order-panel select{padding:10px;border:1px solid #cdd5cf;background:#f8faf7;color:#17211b}
.order-panel h3{margin:0;font-size:18px}.order-panel .muted{color:#66736b;font-size:12px}
.order-panel .order-empty{padding:24px 27px;color:#66736b}
.order-panel details{padding:18px 27px;border-top:1px solid #e0e6e1}
.order-panel details form{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:15px}
.order-group{margin:18px 27px;border:1px solid #d8e0d9}
.order-group h3{padding:16px;background:#eef5da}
.order-group .order-line{display:grid;grid-template-columns:1fr 160px auto;gap:15px;align-items:center;padding:12px 16px;border-top:1px solid #e0e6e1;font-size:12px}
.order-line small{display:block;color:#66736b}.order-line input{width:100%}
.order-editor{padding:24px;background:white;border:1px solid #cdd5cf;line-height:1.6;min-height:220px;font:14px Arial,sans-serif;color:#222}
.order-editor table{min-width:0!important;border-collapse:collapse!important}
.order-editor th{position:static;text-transform:none;letter-spacing:normal}
.order-editor [data-order-signature] table{width:auto;min-width:0;border-collapse:collapse;border-spacing:0}
.order-editor [data-order-signature] table[width="100%"]{width:100%}
.order-editor [data-order-signature] td{padding:0;border:0;white-space:normal;font-size:inherit}
.order-editor [data-order-signature] tr:hover td{background:transparent}
.order-email{padding:20px 27px;border-top:1px solid #e0e6e1}
.order-email textarea{width:100%;min-height:180px;font:12px monospace;padding:12px}
.order-email .order-actions{padding:15px 0;border:0}
.order-addresses{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0}
.order-addresses label{display:flex;flex-direction:column;gap:6px;font-size:12px}
.order-addresses input{width:100%;min-width:0}
@media(max-width:700px){.order-addresses{grid-template-columns:1fr}}
.order-panel [hidden]{display:none!important}
#order-feedback{padding:0 27px 14px;font-size:13px}
@media(max-width:700px){.order-group{margin:15px}.order-group .order-line{grid-template-columns:1fr 100px}.order-line button{grid-column:1/-1}.order-controls>*{max-width:100%}.order-email{padding:15px}}
</style>
<section class="erp-panel erp-data-panel order-panel" id="ordering">
 <div class="erp-section-head"><div><span>RENDELÉSRE JAVASOLT TÉTELEK</span><h2>A leghamarabb kifogyó tételek elöl</h2></div>
 <div class="erp-tools"><input id="order-search" type="search" aria-label="Cikkszám vagy megnevezés" placeholder="Cikkszám vagy megnevezés…"><select id="order-organization" aria-label="Szervezet"></select></div></div>
 <details><summary>Szervezetek hozzárendelése táblázatból</summary>
 <p class="muted">XLSX / XLSM, Cikkszám (vagy Alkatr.-szám) és Szervezet oszloppal. A kitöltött hozzárendeléseket frissítjük; az üres Szervezet mezőket kihagyjuk, a korábbi hozzárendelések megmaradnak.</p>
 <form method="post" action="__UPLOAD__" enctype="multipart/form-data"><input type="file" name="organization_file" accept=".xlsx,.xlsm" aria-label="Szervezeti táblázat" required><button type="submit">Hozzárendelések mentése</button></form></details>
 <div class="order-controls"><button id="order-select" class="secondary" type="button">Látható tételek kijelölése</button><button id="order-clear" class="secondary" type="button">Kijelölések törlése</button><span id="order-count" class="muted"></span></div>
 <div class="erp-table-wrap"><table id="order-table"><thead><tr><th>Cikkszám / Megnevezés</th><th>Beszállító</th><th>Elérhető</th><th>Havi átlagfogyás</th></tr></thead><tbody></tbody></table></div>
 <p id="order-empty" class="order-empty" hidden>Nincs a szűrésnek megfelelő, rendelést igénylő tétel.</p>
 <div class="order-controls"><h3>Rendelési kosár</h3><span class="muted">Szervezetenként, szerkeszthető mennyiségekkel</span></div>
 <div id="order-basket"></div>
 <div class="order-actions"><button id="order-approve" type="button" disabled>Jóváhagyás és emailek elkészítése</button></div>
 <p id="order-feedback" role="status" aria-live="polite"></p>
 <div id="order-emails"></div>
</section>
<script type="application/json" id="order-data">__DATA__</script>
<script>
(() => {
 const items=JSON.parse(document.getElementById('order-data').textContent);
 const $=id=>document.getElementById(id), esc=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const number=value=>new Intl.NumberFormat('hu-HU',{maximumFractionDigits:3}).format(value);
 const key='inventory-order-draft-__DATASET__', selected=new Map();
 const addressKey='inventory-order-addresses-__DATASET__';let addresses={};
 const supplierEmails=__SUPPLIER_EMAILS__;
 const signature=__SIGNATURE__;
 const orderSubject=()=>{
   const date=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Budapest',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
   return `Divian-Mega Kft. rendelés ${date.year}.${date.month}.${date.day}`;
 };
 try{addresses=JSON.parse(localStorage.getItem(addressKey)||'{}')||{};}catch(e){}
 const feedback=text=>{$('order-feedback').textContent=text;};
 const defaultQuantity=item=>String(Math.max(0,Math.ceil(item.policy_monthly_average*6-item.available)));
 try {const saved=JSON.parse(localStorage.getItem(key)||'{}');items.forEach(item=>{if(Object.hasOwn(saved,item.sku)){
   const previousDefault=String(Math.ceil(item.suggested_order*1000)/1000);
   selected.set(item.sku,String(saved[item.sku])===previousDefault?defaultQuantity(item):String(saved[item.sku]));
 }});} catch(e) {}
 function persist(){try{localStorage.setItem(key,JSON.stringify(Object.fromEntries(selected)));}catch(e){}}
 const groups=[...new Set(items.map(i=>i.organization))].sort((a,b)=>a.localeCompare(b,'hu'));
 $('order-organization').innerHTML='<option value="all">Minden szervezet</option>'+groups.map((g,i)=>`<option value="${i}">${esc(g||'Nincs hozzárendelt szervezet')}</option>`).join('');
 const domRows=items.map((item,index)=>{
   const row=document.createElement('tr');
   row.innerHTML=`<td><label class="item"><input type="checkbox" aria-label="${esc(item.sku)} kijelölése"><span><strong>${esc(item.sku)}</strong><small>${esc(item.name)}</small></span></label></td><td class="order-supplier">${esc(item.organization||'Nincs hozzárendelve')}</td><td>${number(item.available)}</td><td>${number(item.policy_monthly_average)}</td>`;
   const checkbox=row.querySelector('input');checkbox.checked=selected.has(item.sku);
   checkbox.addEventListener('change',()=>{if(checkbox.checked) selected.set(item.sku,defaultQuantity(item));else selected.delete(item.sku);update();});
   $('order-table').tBodies[0].append(row);return {row,item,checkbox};
 });
 function filter(){
   const query=$('order-search').value.trim().toLocaleLowerCase('hu'), group=$('order-organization').value;
   let visible=0;domRows.forEach(({row,item})=>{row.hidden=!(item.sku+' '+item.name).toLocaleLowerCase('hu').includes(query)||(group!=='all'&&item.organization!==groups[Number(group)]);if(!row.hidden)visible++;});
   $('order-empty').hidden=visible>0;$('order-count').textContent=`${visible} tétel · ${selected.size} kijelölve`;
 }
 function invalidate(){ $('order-emails').replaceChildren(); feedback(''); }
 function update(){
   persist();invalidate();domRows.forEach(({item,checkbox})=>checkbox.checked=selected.has(item.sku));filter();
   const basket=$('order-basket');basket.replaceChildren();
   const chosen=items.filter(item=>selected.has(item.sku));
   groups.forEach(group=>{
     const members=chosen.filter(i=>i.organization===group);if(!members.length)return;
     const box=document.createElement('section');box.className='order-group';
     box.innerHTML=`<h3>${esc(group||'Nincs hozzárendelt szervezet')}</h3>`;
     if(!group){const warning=document.createElement('p');warning.className='order-empty';warning.textContent='Az email elkészítéséhez előbb rendelj szervezetet ezekhez a cikkekhez.';box.append(warning);}
     members.forEach(item=>{
       const line=document.createElement('div');line.className='order-line';
       line.innerHTML=`<div><strong>${esc(item.name)}</strong><small>${esc(item.sku)}</small></div><label>Mennyiség<input type="number" min="0.001" step="any" required aria-label="${esc(item.sku)} rendelési mennyiség"></label><button type="button" class="secondary">Eltávolítás</button>`;
       const input=line.querySelector('input');input.value=selected.get(item.sku);
       input.addEventListener('input',()=>{selected.set(item.sku,input.value);persist();invalidate();});
       line.querySelector('button').addEventListener('click',()=>{selected.delete(item.sku);update();});box.append(line);
     });basket.append(box);
   });
   if(!chosen.length) basket.innerHTML='<p class="order-empty">Jelöld ki a rendelni kívánt tételeket a listában.</p>';
   $('order-approve').disabled=!chosen.length;
 }
 $('order-search').addEventListener('input',filter);$('order-organization').addEventListener('change',filter);
 $('order-select').addEventListener('click',()=>{domRows.filter(r=>!r.row.hidden).forEach(({item})=>{if(!selected.has(item.sku))selected.set(item.sku,defaultQuantity(item));});update();});
 $('order-clear').addEventListener('click',()=>{selected.clear();update();});
 function emailHTML(members){
   return '<div style="font-family:Arial,sans-serif;font-size:14px;color:#222;line-height:1.6"><p>Szia!</p><p>Ezúton szeretnék rendelést leadni az alábbi termék(ek)re:</p>'+
    '<div style="width:100%;max-width:650px;margin:0;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#242424;background-color:#ffffff;border:1px solid #d8dce1;border-radius:8px;overflow:hidden;">'+
    '<div style="display:flex;width:100%;box-sizing:border-box;background-color:#394552;color:#ffffff;font-weight:bold;">'+
    '<div style="width:78%;box-sizing:border-box;padding:12px 16px;">Megnevezés</div>'+
    '<div style="width:22%;box-sizing:border-box;padding:12px 16px;border-left:1px solid #59636e;">Leírás</div></div>'+
    members.map(item=>{
      const unit=item.unit&&item.unit.toUpperCase()!=='ME'?' '+item.unit.toLowerCase():'';
      return '<div style="display:flex;width:100%;box-sizing:border-box;background-color:#ffffff;border-bottom:1px solid #e3e6e8;">'+
       '<div style="width:78%;box-sizing:border-box;padding:12px 16px;">'+esc(item.name)+'</div>'+
       '<div style="width:22%;box-sizing:border-box;padding:12px 16px;border-left:1px solid #e3e6e8;font-weight:bold;white-space:nowrap;">'+esc(number(Number(selected.get(item.sku)))+unit)+'</div></div>';
    }).join('')+
    '</div><p>Köszönöm előre is!</p></div>'+signature;
 }
 async function copyEmail(editor,codeOnly){
   try {
     if(codeOnly){await navigator.clipboard.writeText(editor.innerHTML);}
     else if(navigator.clipboard&&window.ClipboardItem){
       await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([editor.innerHTML],{type:'text/html'}),'text/plain':new Blob([editor.innerText],{type:'text/plain'})})]);
     } else {throw new Error('fallback');}
     feedback(codeOnly?'HTML-kód másolva. Thunderbirdben: Beszúrás → HTML.':'Formázott email másolva. Beilleszthető a Thunderbird HTML-levélszerkesztőjébe.');
   } catch(e) {
     if(codeOnly){feedback('A másolás nem érhető el. Nyisd le a HTML-kódot, majd Ctrl+A és Ctrl+C.');return;}
     const selection=window.getSelection(),range=document.createRange();range.selectNodeContents(editor);selection.removeAllRanges();selection.addRange(range);
     let copied=false;try{copied=document.execCommand('copy');}catch(error){}
     feedback(copied?'Formázott email másolva.':'A levél kijelölve. Másold a Ctrl+C billentyűkkel.');
   }
 }
 $('order-approve').addEventListener('click',()=>{
   const chosen=items.filter(item=>selected.has(item.sku));
   for(const item of chosen){const qty=Number(selected.get(item.sku));if(!Number.isFinite(qty)||qty<=0){feedback('Adj meg minden kiválasztott tételnél nullánál nagyobb mennyiséget.');return;}}
   if(chosen.some(item=>!item.organization)){feedback('Van szervezet nélküli tétel a kosárban. Töltsd fel a hozzárendelést, vagy távolítsd el ezeket a tételeket.');return;}
   $('order-emails').replaceChildren();
   groups.forEach(group=>{
     const members=chosen.filter(item=>item.organization===group);if(!members.length)return;
     const section=document.createElement('section');section.className='order-email';
     section.innerHTML=`<h3>${esc(group)}</h3><div class="order-addresses"><label>Címzett<input class="order-recipient" type="email" required autocomplete="email" placeholder="rendeles@beszallito.hu"></label><label>Tárgy<input class="order-subject" type="text" required maxlength="200"></label></div><p class="muted">A levél szövege és táblázata közvetlenül szerkeszthető.</p><div class="order-editor" contenteditable="true" role="textbox" aria-multiline="true" aria-label="${esc(group)} rendelési email"></div><div class="order-actions"><button type="button" class="order-open">Megnyitás Thunderbirdben</button><button type="button">Formázott email másolása</button><button type="button" class="secondary">HTML-kód másolása</button></div><details><summary>HTML-kód megtekintése</summary><textarea readonly aria-label="Email HTML-kód"></textarea></details>`;
     const recipient=section.querySelector('.order-recipient'),subject=section.querySelector('.order-subject');
     const address=Object.hasOwn(addresses,group)?addresses[group]:{};
     recipient.value=address.recipient||supplierEmails[group]||'';subject.value=orderSubject();subject.readOnly=true;
     const saveAddress=()=>{Object.defineProperty(addresses,group,{value:{recipient:recipient.value},writable:true,enumerable:true,configurable:true});try{localStorage.setItem(addressKey,JSON.stringify(addresses));}catch(e){}};
     recipient.addEventListener('input',saveAddress);
     const editor=section.querySelector('.order-editor'),source=section.querySelector('textarea');editor.innerHTML=emailHTML(members);source.value=editor.innerHTML;
     editor.addEventListener('input',()=>source.value=editor.innerHTML);
     editor.addEventListener('paste',event=>{event.preventDefault();const text=event.clipboardData.getData('text/plain');document.execCommand('insertText',false,text);source.value=editor.innerHTML;});
     source.addEventListener('focus',()=>source.select());
     const buttons=section.querySelectorAll('button');buttons[1].onclick=()=>copyEmail(editor,false);buttons[2].onclick=()=>copyEmail(editor,true);
     buttons[0].onclick=async()=>{
       subject.value=orderSubject();
       if(!recipient.reportValidity()||!subject.reportValidity())return;
       buttons[0].disabled=true;saveAddress();
       try{
         const response=await fetch('__MAIL_ROUTE__',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8','X-Requested-With':'Divian-HUB'},body:new URLSearchParams({recipient:recipient.value,subject:subject.value,html:editor.innerHTML})});
         if(response.headers.get('Content-Type')?.includes('application/json')){
           const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'A megnyitás nem sikerült.');
           feedback('A Thunderbird levélszerkesztőjének megnyitása elindult.');
         }else{
           if(!response.ok)throw new Error('A levél elkészítése nem sikerült.');
           if(!response.headers.get('Content-Type')?.includes('message/rfc822'))throw new Error('Frissítsd az oldalt, és jelentkezz be újra a levél megnyitásához.');
           const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');link.href=url;link.download='rendeles.eml';link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
           feedback('A levél letöltve. Nyisd meg a rendeles.eml fájlt a saját Thunderbirdödben: a címzett, tárgy és formázott szöveg ki lesz töltve.');
         }
       }catch(error){feedback(error.message);}finally{buttons[0].disabled=false;}
     };
     $('order-emails').append(section);
   });feedback('A rendelési emailek elkészültek. Szerkesztheted és másolhatod őket.');
 });
 update();
})();
</script>
'''.replace('__SIGNATURE__', signature_json).replace('__SUPPLIER_EMAILS__', json.dumps(SUPPLIER_EMAILS)).replace('__MAIL_ROUTE__', upload_route.rsplit('/', 1)[0] + '/email-megnyitas').replace('__UPLOAD__', html.escape(upload_route, quote=True)).replace('__DATASET__', dataset).replace('__DATA__', payload)
