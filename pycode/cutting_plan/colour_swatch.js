    function cuttingColourSwatch(colour){
      const swatch=document.createElement('span');swatch.className='cp-colour-swatch';
      const entry=CUTTING_COLOUR_IMAGES[colour];
      if(!entry){swatch.classList.add('cp-colour-no-image');swatch.textContent='?';swatch.title='Ehhez a színhez még nincs kép.';return swatch;}
      entry.images.forEach(url=>{
        const part=document.createElement('span');part.className='cp-colour-swatch-part';
        const img=document.createElement('img');img.src=url;img.alt='';img.decoding='async';
        if(entry.crop)img.className='cp-colour-crop';
        img.addEventListener('error',()=>{img.remove();part.textContent='?';part.classList.add('cp-colour-no-image');});
        part.append(img);swatch.append(part);
      });
      return swatch;
    }
