    function cuttingBlockColourChoices(select,colours){
      const fieldset=document.createElement('fieldset');fieldset.className='cp-colour-choices';
      const legend=document.createElement('legend');legend.textContent='Szín';fieldset.append(legend);
      colours.forEach(colour=>{
        const label=document.createElement('label');label.className='cp-colour-choice';
        const radio=document.createElement('input');radio.type='radio';radio.name='block-colour';radio.value=colour;radio.required=true;
        radio.setAttribute('aria-label',colour);
        const card=document.createElement('span');card.className='cp-colour-choice-card';
        const name=document.createElement('span');name.className='cp-colour-name';name.textContent=colour;
        card.append(cuttingColourSwatch(colour),name);label.append(radio,card);fieldset.append(label);
        radio.addEventListener('change',()=>{if(radio.checked){select.value=colour;select.dispatchEvent(new Event('change',{bubbles:true}));}});
      });
      select.addEventListener('change',()=>fieldset.querySelectorAll('input').forEach(input=>input.checked=input.value===select.value));
      return fieldset;
    }
    function installCuttingColourPicker(){
      colourInput.hidden=true;
      const trigger=document.createElement('button');trigger.type='button';trigger.className='cp-colour-trigger';trigger.setAttribute('aria-haspopup','dialog');
      function update(){
        const name=document.createElement('span');name.textContent=colourInput.value||'Válassz színt';
        const arrow=document.createElement('span');arrow.textContent='⌄';arrow.className='cp-colour-arrow';
        trigger.replaceChildren(cuttingColourSwatch(colourInput.value),name,arrow);trigger.setAttribute('aria-label',`Szín választása: ${colourInput.value}`);
      }
      colourInput.after(trigger);colourInput.addEventListener('change',update);update();
      trigger.addEventListener('click',()=>{
        if(busy)return;
        const dialog=document.createElement('dialog');dialog.className='cp-confirm cp-colour-picker';dialog.setAttribute('aria-labelledby','cuttingColourPickerTitle');
        const heading=document.createElement('h2');heading.id='cuttingColourPickerTitle';heading.textContent='Színválasztás';
        const close=document.createElement('button');close.type='button';close.className='cp-colour-close';close.textContent='×';close.setAttribute('aria-label','Bezárás');close.onclick=()=>dialog.close();
        const search=document.createElement('input');search.type='search';search.className='cp-colour-search';search.placeholder='Szín keresése';search.setAttribute('aria-label','Szín keresése');
        const grid=document.createElement('div');grid.className='cp-colour-grid';const empty=document.createElement('p');empty.textContent='Nincs találat.';empty.hidden=true;
        const cards=[];
        [...colourInput.options].filter(option=>option.value).forEach(option=>{
          const button=document.createElement('button');button.type='button';button.className='cp-colour-tile';button.setAttribute('aria-pressed',String(option.value===colourInput.value));
          const name=document.createElement('span');name.className='cp-colour-name';name.textContent=option.textContent;
          button.append(cuttingColourSwatch(option.value),name);grid.append(button);cards.push({button,name:option.textContent});
          button.addEventListener('click',()=>{colourInput.value=option.value;colourInput.dispatchEvent(new Event('change',{bubbles:true}));dialog.close();});
        });
        const fold=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('hu');
        search.addEventListener('input',()=>{const query=fold(search.value);cards.forEach(item=>item.button.hidden=!fold(item.name).includes(query));empty.hidden=cards.some(item=>!item.button.hidden);});
        dialog.append(heading,close,search,grid,empty);document.body.append(dialog);
        dialog.addEventListener('close',()=>{dialog.remove();trigger.focus();});dialog.showModal();search.focus();
      });
    }
