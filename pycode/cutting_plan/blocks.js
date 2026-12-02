    // Blocks contain named, colour-independent cutting images.
    function blockImages(plan){
      if(Array.isArray(plan.cuttingImages))return structuredClone(plan.cuttingImages);
      return plan.mainRows.length||plan.offcutRows.length?[{...structuredClone(plan),cutting_image_name:'Vágási kép 1'}]:[];
    }
    function configureBlockEditor(){
      document.querySelector('.cp-shell').classList.toggle('cp-block-planning',!!activeBlock);
      editor.dataset.blockMode=String(!!activeBlock);
      document.getElementById('blockSummary').hidden=!activeBlock;
      document.getElementById('blockSummaryRows').replaceChildren();
      document.querySelector('.cp-create').hidden=!!activeBlock;
      document.getElementById('createCuttingImage').hidden=!activeBlock;
      importButton.hidden=!!activeBlock||!legacyPlans.length;
      saveButton.textContent=activeBlock?'Mentés':'Napi terv mentése';
      const create=document.getElementById('addCuttingImage');create.textContent='+ Kép';create.setAttribute('aria-label','Vágási kép létrehozása');create.title='Vágási kép létrehozása';
      document.getElementById('cuttingImageName').placeholder='Új vágási kép';
      document.getElementById('dispatchBlock').textContent='Kiküldés';
      const back=document.getElementById('backToDays');back.textContent=activeBlock?'←':'← Vissza a napokhoz';back.title='Vissza a napokhoz';back.setAttribute('aria-label','Vissza a napokhoz');
      document.getElementById('dispatchBlock').hidden=!activeBlock;
    }
    function updateBlockSummary(){
      if(!activeBlock)return;
      const requirements=activeBlock.plan.requiredQuantities||{},totals=new Map();
      const add=(key,quantity)=>totals.set(key,(totals.get(key)||0)+cleanNumber(quantity));
      for(const image of plans)for(const group of ['mainRows','offcutRows'])for(const row of image[group]){
        if(group==='offcutRows'&&row.strip100){add('strip100',row.pieces);continue;}
        if(!/^\d{1,7}$/.test(String(row.width))||!/^\d{1,7}$/.test(String(row.height))||Number(row.width)<=0||Number(row.height)<=0)continue;
        add(`${Number(row.width)}x${Number(row.height)}`,row.pieces);
      }
      for(const key of Object.keys(requirements))if(!totals.has(key))totals.set(key,0);
      const tbody=document.getElementById('blockSummaryRows');
      const existing=new Map([...tbody.children].map(row=>[row.dataset.sizeKey,row]));
      const entries=[...totals].sort(([a],[b])=>a.localeCompare(b,'hu',{numeric:true}));
      let total=0,required=0,short=0,extra=0;
      for(const [key,quantity] of entries){
        const title=key==='strip100'?'100 mm csík':key.replace('x',' × ');
        let row=existing.get(key);
        if(!row){
          row=document.createElement('tr');row.dataset.sizeKey=key;
          const size=document.createElement('td');size.textContent=title;
          const count=document.createElement('td');count.append(document.createElement('strong'));
          const target=document.createElement('td'),input=document.createElement('input'),difference=document.createElement('small');
          input.type='number';input.min='0';input.max='9999999';input.step='1';input.inputMode='numeric';input.placeholder='Kell';input.value=requirements[key]??'';input.setAttribute('aria-label',`${title} szükséges összdarabszám`);input.title=input.getAttribute('aria-label');
          input.addEventListener('input',()=>{
            input.setAttribute('aria-invalid',String(!input.checkValidity()));
            if(input.checkValidity()){
              const values=activeBlock.plan.requiredQuantities||(activeBlock.plan.requiredQuantities={});
              if(input.value==='')delete values[key];else values[key]=Number(input.value);
            }
            savePlans();
          });
          difference.className='cp-block-difference';target.append(input,difference);row.append(size,count,target);tbody.append(row);
        }
        existing.delete(key);row.querySelector('strong').textContent=`${quantity} db`;
        const target=requirements[key],hasTarget=target!==undefined&&target!=='';
        const delta=hasTarget?Number(target)-quantity:0;
        row.dataset.balance=hasTarget?(delta>0?'short':delta<0?'extra':'met'):'unset';
        const difference=row.querySelector('small');
        difference.textContent=hasTarget?(delta>0?`−${delta} db`:delta<0?`+${-delta} db`:'✓'):'';
        difference.title=hasTarget?(delta>0?`Még ${delta} db kell`:delta<0?`${-delta} db többlet`:'Az igény teljesül'):'Adj meg igényt';
        difference.setAttribute('aria-label',difference.title);
        total+=quantity;if(hasTarget){required+=Number(target);short+=Math.max(0,delta);extra+=Math.max(0,-delta);}
      }
      for(const row of existing.values())row.remove();
      document.getElementById('blockSummaryEmpty').hidden=entries.length>0;
      document.getElementById('blockSummaryTable').hidden=!entries.length;
      document.getElementById('blockSummaryTotal').textContent=entries.length?`Tervezett: ${total} db · Igény: ${required} db · Hiány: ${short} db · Többlet: ${extra} db`:'';
    }
    async function loadBlocks(){
      const data=await request('/apps/szabasterv/blokkok'),cards=document.getElementById('blockCards');cards.replaceChildren();
      data.blocks.forEach(block=>{
        const card=document.createElement('button');card.type='button';card.className='cp-card cp-day-card';
        const images=blockImages(block.plan);
        const title=document.createElement('strong');title.textContent=`Blokk · ${images.length} vágási kép`;
        const info=document.createElement('span');info.textContent=`${images.reduce((n,image)=>n+image.mainRows.reduce((sum,row)=>sum+Number(row.boards||0),0),0)} tábla · Megnyitás →`;
        card.append(title,info);card.addEventListener('click',()=>openBlock(block));cards.append(card);
      });
    }
    function openBlock(block){
      if(busy)return;
      activeBlock=structuredClone(block);activeDay='';revision=block.revision;lockedRows=new Set();plans=blockImages(block.plan);dirty=revision===0;editVersion++;
      configureBlockEditor();render();overview.hidden=true;editor.hidden=false;editor.setAttribute('aria-label','Blokk szabásterv');editor.focus();setBusy(false);
      status('Hozz létre vágási képeket, és add meg hozzájuk a méreteket. A színt kiküldéskor választhatod ki.');
    }
    async function persistBlock(){
      if(busy)return;
      for(const input of document.querySelectorAll('#blockSummaryRows input'))if(!input.reportValidity())return;
      setBusy(true);status('Blokk mentése…');
      try{
        const plan={...structuredClone(activeBlock.plan),mainRows:[],offcutRows:[],cuttingImages:structuredClone(plans)};
        const data=await request('/apps/szabasterv/blokkok',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'Divian-HUB'},body:JSON.stringify({action:'save',plan,revision:activeBlock.revision})});
        activeBlock=data.record;plans=blockImages(activeBlock.plan);revision=activeBlock.revision;dirty=false;render();status('Blokk mentve. A vágási képek színválasztás után kiküldhetők szabászatra.');
      }catch(error){status(error.message,true);}finally{setBusy(false);}
    }
    document.getElementById('newBlock').addEventListener('click',()=>openBlock({revision:0,plan:{id:newId(),colour:'Blokk',material:'Standard bútorlap',boardSize:'2800 × 2070 mm',mainRows:[],offcutRows:[]}}));
    document.getElementById('addCuttingImage').addEventListener('click',()=>{
      if(busy||!activeBlock)return;
      const input=document.getElementById('cuttingImageName'),name=input.value.trim();
      if(!name){input.reportValidity();input.focus();return;}
      if(plans.length>=100){status('Legfeljebb 100 vágási kép menthető egy blokkban.',true);return;}
      plans.push({id:newId(),cutting_image_name:name,colour:'Blokk',material:'Standard bútorlap',boardSize:'2800 × 2070 mm',mainRows:[],offcutRows:[]});
      input.value='';savePlans();render();
      const article=plansRoot.lastElementChild;article.expandColour();article.querySelector('.cp-add-main-row').focus();
    });
    document.getElementById('cuttingImageName').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();document.getElementById('addCuttingImage').click();}});
    document.getElementById('dispatchBlock').addEventListener('click',()=>{
      if(busy||dirty||!activeBlock)return;
      const dialog=document.createElement('dialog');dialog.className='cp-confirm';
      const form=document.createElement('form'),heading=document.createElement('h2');heading.textContent='Blokk kiküldése szabászatra';
      const select=document.createElement('select');select.hidden=true;select.setAttribute('aria-label','Blokk színe');
      const colours={{BLOCK_COLOURS}};
      colours.forEach(colour=>{const option=document.createElement('option');option.value=colour;option.textContent=colour;select.append(option);});
      const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Válassz színt';select.prepend(placeholder);select.value='';
      const colourChoices=cuttingBlockColourChoices(select,colours);
      const dayLabel=document.createElement('label');dayLabel.className='cp-field';dayLabel.textContent='Vágás napja';const date=document.createElement('input');date.type='date';date.required=true;date.value=newDayDate.value;dayLabel.append(date);
      const send=document.createElement('button');send.type='submit';send.className='cp-add-plan';send.textContent='Kiküldés szabászatra';
      const cancel=document.createElement('button');cancel.type='button';cancel.className='cp-add-row';cancel.textContent='Mégse';cancel.onclick=()=>dialog.close();
      const feedback=document.createElement('p');feedback.setAttribute('role','status');
      dialog.classList.add('cp-block-dispatch');dialog.setAttribute('aria-labelledby','blockDispatchTitle');heading.id='blockDispatchTitle';
      const actions=document.createElement('div');actions.className='cp-confirm-actions';actions.append(cancel,send);
      form.append(heading,select,colourChoices,dayLabel,feedback,actions);dialog.append(form);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();
      form.addEventListener('submit',async event=>{
        event.preventDefault();if(busy)return;setBusy(true);send.disabled=cancel.disabled=true;colourChoices.disabled=true;select.disabled=date.disabled=true;
        const preventCancel=event=>event.preventDefault();dialog.addEventListener('cancel',preventCancel);
        try{
          const day=await request(`/apps/szabasterv/napok?day=${encodeURIComponent(date.value)}`);
          await request('/apps/szabasterv/blokkok',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'Divian-HUB'},body:JSON.stringify({action:'dispatch',id:activeBlock.id,block_revision:activeBlock.revision,day:date.value,colour:select.value,revision:day.record.revision})});
          dialog.close();dialog.remove();status(`Blokk kiküldve szabászatra · ${date.value} · ${select.value}. A sablon megmaradt.`);
        }catch(error){feedback.textContent=error.message;}finally{dialog.removeEventListener('cancel',preventCancel);setBusy(false);send.disabled=cancel.disabled=false;colourChoices.disabled=false;select.disabled=date.disabled=false;}
      });
    });
