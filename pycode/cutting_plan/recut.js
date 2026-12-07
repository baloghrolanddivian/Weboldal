(() => {
  let panel, refreshMarkedParts;
  window.cuttingRecutPanel = () => {
    if (panel) {
      if (!panel.isConnected) refreshMarkedParts();
      return panel;
    }
    panel = document.createElement('section');
    panel.className = 'recut-panel';
    panel.innerHTML = `
      <div class="recut-selection" data-marked-selection hidden>
        <strong></strong><button type="button" class="button" data-clear-marked>Kijelölés törlése</button>
      </div>
      <form class="recut-search">
        <label class="row-field">Szín<select name="colour" required><option value="">Válassz színt</option></select></label>
        <label class="row-field">Szélesség (mm)<input name="width" type="number" min="1" max="4000" step="1" inputmode="numeric" required></label>
        <label class="row-field">Magasság (mm)<input name="height" type="number" min="1" max="4000" step="1" inputmode="numeric" required></label>
        <button type="submit" class="button">Alkatrész keresése</button>
      </form>
      <form class="recut-results" hidden>
        <fieldset class="recut-stock"><legend>Alkatrészszámok</legend><div data-parts></div></fieldset>
        <div class="recut-booking">
          <label class="row-field">Darabszám (levonáshoz negatív)<input name="quantity" type="number" min="-9999999" max="9999999" step="1" value="1" inputmode="text" required></label>
          <button type="submit" class="button primary" disabled>Bekönyvelés</button>
          <button type="button" class="button" data-new-search hidden>Új keresés</button>
        </div>
      </form>
      <dialog class="dialog" aria-labelledby="recut-confirm-title" aria-describedby="recut-confirm-quantity" data-confirm-booking>
        <form method="dialog" class="recut-job-editor">
          <h2 id="recut-confirm-title">Biztosan könyveled?</h2>
          <p id="recut-confirm-quantity"></p>
          <div class="recut-job-actions">
            <button type="submit" class="button" value="cancel" autofocus>Mégse</button>
            <button type="submit" class="button primary" value="confirm">Igen, könyvelem</button>
          </div>
        </form>
      </dialog>
      <p role="status" aria-live="polite"></p>
      <button type="button" class="button" data-retry-colours hidden>Színek újratöltése</button>
      <section class="recut-marked" aria-labelledby="recut-marked-title">
        <header><h2 id="recut-marked-title">Pirossal jelölt alkatrészek</h2><button class="button" type="button" data-marked-refresh>Frissítés</button></header>
        <p data-marked-status role="status" hidden></p>
        <div class="recut-marked-groups">
          <section aria-labelledby="recut-marked-korpusz"><h3 id="recut-marked-korpusz">Korpusz</h3><ul data-marked="korpusz"></ul></section>
          <section aria-labelledby="recut-marked-front"><h3 id="recut-marked-front">Front</h3><ul data-marked="front"></ul></section>
        </div>
      </section>`;
    const config = window.CUTTING_LIVE.recut;
    const search = panel.querySelector('.recut-search');
    const results = panel.querySelector('.recut-results');
    const parts = panel.querySelector('[data-parts]');
    const quantity = results.elements.quantity;
    const submit = results.querySelector('[type=submit]');
    const newSearch = results.querySelector('[data-new-search]');
    const confirmation = panel.querySelector('[data-confirm-booking]');
    const status = panel.querySelector('[role=status]');
    const colour = search.elements.colour;
    const retryColours = panel.querySelector('[data-retry-colours]');
    const number = new Intl.NumberFormat('hu-HU');
    const markedRefresh = panel.querySelector('[data-marked-refresh]');
    const markedStatus = panel.querySelector('[data-marked-status]');
    const markedLists = panel.querySelectorAll('[data-marked]');
    const markedSelection = panel.querySelector('[data-marked-selection]');
    const clearMarked = panel.querySelector('[data-clear-marked]');
    const catalogNames = {korpusz:'Korpusz', front:'Front'};
    let group = 'korpusz', marked = null, catalogColours = {};
    let activeSearch, criteria, selected, booking, busy = false, coloursReady = false;

    refreshMarkedParts = async () => {
      if (markedRefresh.disabled) return;
      markedRefresh.disabled = true;
      if (!markedLists[0].children.length) {
        markedStatus.hidden = false;
        markedStatus.textContent = 'Pirossal jelölt alkatrészek betöltése…';
      }
      try {
        const response = await fetch(config.marked, {cache:'no-store'});
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error();
        for (const list of markedLists) {
          const source = list.dataset.marked;
          const rows = data[source];
          const signature = JSON.stringify(rows);
          if (signature === list.dataset.signature) continue;
          list.replaceChildren();
          list.dataset.signature = signature;
          if (!rows.length) {
            const empty = document.createElement('li');
            empty.textContent = 'Nincs pirossal jelölt alkatrész.';
            list.append(empty);
          }
          for (const part of rows) {
            const item = document.createElement('li');
            const button = document.createElement('button');
            button.type = 'button';
            button.dataset.markedChoice = markedKey(source, part);
            const copy = document.createElement('span');
            const name = document.createElement('strong');
            const detail = document.createElement('small');
            const quantity = document.createElement('strong');
            name.textContent = part.name;
            detail.textContent = [part.colour, part.size, part.edge === '-' ? '' : part.edge].filter(Boolean).join(' · ');
            copy.append(name);
            if (detail.textContent) copy.append(detail);
            quantity.textContent = `${number.format(part.quantity)} db`;
            button.append(copy, quantity);
            button.addEventListener('click', () => selectMarked(source, part));
            item.append(button);
            list.append(item);
          }
        }
        controls();
        markedStatus.hidden = true;
      } catch (_) {
        markedStatus.hidden = false;
        markedStatus.textContent = 'A pirossal jelölt alkatrészek frissítése nem sikerült.';
      } finally {
        markedRefresh.disabled = false;
      }
    };

    function message(text, error = false) {
      status.textContent = text;
      status.dataset.error = String(error);
    }

    function controls() {
      for (const control of search.elements) control.disabled = !coloursReady || busy || Boolean(booking);
      for (const button of panel.querySelectorAll('[data-marked-choice]')) {
        button.disabled = !coloursReady || busy || Boolean(booking);
        button.setAttribute('aria-pressed', String(button.dataset.markedChoice === marked?.key));
      }
      clearMarked.disabled = busy || Boolean(booking);
      for (const control of parts.querySelectorAll('input')) control.disabled = busy || Boolean(booking);
      quantity.disabled = busy || Boolean(booking) || !selected;
      submit.disabled = busy || (!booking && !selected);
      submit.textContent = booking && !busy ? 'Eredmény ellenőrzése' : 'Bekönyvelés';
      newSearch.hidden = busy || !booking;
    }

    function markedKey(source, part) {
      return JSON.stringify([source, part.name, part.colour, part.size, part.edge]);
    }

    function showMarkedSelection() {
      markedSelection.hidden = !marked && group === 'korpusz';
      markedSelection.querySelector('strong').textContent = marked
        ? `${catalogNames[group]} · ${marked.name}` : `${catalogNames[group]} cikkszámlista`;
    }

    function fillColours(wanted='') {
      colour.replaceChildren(new Option('Válassz színt', ''));
      const names = catalogColours[group] || [];
      for (const name of names) colour.add(new Option(name, name));
      if (!wanted) return;
      const fold = value => value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '');
      const key = fold(wanted);
      const name = names.find(option => fold(option) === key);
      if (!name) colour.add(new Option(wanted, wanted));
      colour.value = name || wanted;
    }

    function selectMarked(source, part) {
      if (!coloursReady || busy || booking) return;
      group = source;
      marked = {...part, key:markedKey(source, part)};
      resetSearch();
      showMarkedSelection();
      fillColours(part.colour);
      const size = part.size.match(/^([0-9]{1,4})\s*[x×]\s*([0-9]{1,4})(?![0-9])/i);
      search.elements.width.value = size?.[1] || '';
      search.elements.height.value = size?.[2] || '';
      if (search.checkValidity()) search.requestSubmit();
      else {
        message('A kereséshez egészítsd ki a kiválasztott tétel színét és méretét.');
        search.reportValidity();
      }
      search.scrollIntoView({block:'nearest'});
    }

    async function loadColours() {
      retryColours.hidden = true;
      controls();
      message('Színek betöltése…');
      try {
        const response = await fetch(config.colours, {cache:'no-store'});
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || 'A színlista nem tölthető be.');
        catalogColours = {korpusz:data.colours, front:data.front_colours || []};
        fillColours();
        coloursReady = true;
        message('');
      } catch (error) {
        message(error.message, true);
        retryColours.hidden = false;
      } finally {
        controls();
      }
    }

    function resetSearch() {
      activeSearch?.abort();
      activeSearch = null;
      criteria = null;
      selected = null;
      results.hidden = true;
      parts.replaceChildren();
      quantity.value = '1';
      quantity.setCustomValidity('');
      controls();
    }

    function addPart(part) {
      const label = document.createElement('label');
      label.className = 'recut-choice';
      const choice = document.createElement('input');
      choice.type = 'radio';
      choice.name = 'part';
      const copy = document.createElement('span');
      const code = document.createElement('strong');
      const description = document.createElement('small');
      const available = document.createElement('strong');
      code.textContent = part.part_number;
      description.textContent = [part.colour, part.description].filter(Boolean).join(' · ');
      copy.append(code, description);
      const showAvailable = () => {
        available.textContent = part.available === null ? 'Nincs készletadat' : `${number.format(part.available)} db`;
      };
      showAvailable();
      choice.addEventListener('change', () => {
        selected = {...part, part, showAvailable};
        controls();
        message('');
      });
      label.append(choice, copy, available);
      parts.append(label);
    }

    search.addEventListener('input', () => {
      marked = null;
      showMarkedSelection();
      resetSearch();
      message('');
    });
    clearMarked.addEventListener('click', () => {
      marked = null;
      group = 'korpusz';
      search.reset();
      fillColours();
      showMarkedSelection();
      resetSearch();
      message('');
      colour.focus();
    });
    newSearch.addEventListener('click', () => {
      booking = null;
      resetSearch();
      message('');
      search.elements.colour.focus();
    });
    search.addEventListener('submit', async event => {
      event.preventDefault();
      if (!coloursReady || busy || booking) return;
      const query = {...Object.fromEntries(new FormData(search)), mode:'receipt', group};
      const picked = marked;
      resetSearch();
      const request = new AbortController();
      activeSearch = request;
      message('Alkatrészek keresése…');
      try {
        const response = await fetch(config.search + '?' + new URLSearchParams(query), {cache:'no-store', signal:request.signal});
        const data = await response.json();
        if (activeSearch !== request) return;
        if (!response.ok || !data.ok) throw new Error(data.error || 'A keresés sikertelen.');
        criteria = query;
        data.parts.forEach(addPart);
        results.hidden = data.parts.length === 0;
        message(data.parts.length ? 'Válassz alkatrészszámot a találatok közül.' : 'Ehhez a színhez és mérethez nincs találat a Félkész raktárban.');
        if (picked && data.parts.length) {
          const firstChoice = parts.querySelector('input');
          if (data.parts.length === 1) firstChoice.click();
          (quantity.disabled ? firstChoice : quantity).focus({preventScroll:true});
          results.scrollIntoView({block:'nearest'});
        }
      } catch (error) {
        if (activeSearch === request) message(error.message, true);
      } finally {
        if (activeSearch === request) activeSearch = null;
      }
    });

    quantity.addEventListener('input', () => quantity.setCustomValidity(''));
    results.addEventListener('submit', async event => {
      event.preventDefault();
      if (busy || !selected) return;
      const count = quantity.valueAsNumber;
      if (!booking && count === 0) {
        quantity.setCustomValidity('A darabszám nem lehet nulla.');
        quantity.reportValidity();
        return;
      }
      if (!booking && Math.abs(count) > 10) {
        const signedCount = (count > 0 ? '+' : '') + number.format(count);
        confirmation.querySelector('p').textContent = `${selected.part_number} készletváltozása az éles Insightban ${signedCount} db.`;
        busy = true;
        try {
          const confirmed = await new Promise(resolve => {
            const listeners = new AbortController();
            const finish = (event, accepted) => {
              event.preventDefault();
              listeners.abort();
              confirmation.close();
              resolve(accepted);
            };
            confirmation.addEventListener('submit', event => finish(event, event.submitter?.value === 'confirm'), {signal:listeners.signal});
            confirmation.addEventListener('cancel', event => finish(event, false), {signal:listeners.signal});
            confirmation.showModal();
          });
          if (!confirmed) return;
        } finally {
          busy = false;
        }
      }
      const requestId = () => {
        if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
        const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6] & 15) | 64;
        bytes[8] = (bytes[8] & 63) | 128;
        return Array.from(bytes, (byte, index) => ([4, 6, 8, 10].includes(index) ? '-' : '') + byte.toString(16).padStart(2, '0')).join('');
      };
      booking ||= {...criteria, part_number:selected.part_number, quantity:count, request_id:requestId(),
        marked_id:count > 0 ? marked?.id || '' : ''};
      busy = true;
      controls();
      message('Könyvelés ellenőrzése az éles Insightban…');
      try {
        const response = await fetch(config.book, {
          method:'POST', headers:{'Content-Type':'application/json','X-Requested-With':'Divian-HUB'},
          body:JSON.stringify(booking)
        });
        const data = await response.json();
        if (!response.ok || !data.ok) {
          if (!data.uncertain) booking = null;
          message(data.error || 'A könyvelés sikertelen.', true);
          return;
        }
        if (selected.available !== null) selected.available += data.quantity;
        selected.part.available = selected.available;
        selected.showAvailable();
        booking = null;
        quantity.value = '1';
        let progress = '';
        if (data.marked_remaining > 0) progress = ` Még ${number.format(data.marked_remaining)} db hiányzik a kijelölt tételből.`;
        else if (data.production_changed) progress = ' A teljesített sor zöldre váltott az összekészítőben.';
        message(`${data.part_number} · ${number.format(data.quantity)} db bekönyvelve a Félkész raktárban.${progress}`);
        if (data.marked_remaining !== undefined) {
          if (data.production_changed && data.marked_remaining === 0) {
            marked = null;
            showMarkedSelection();
            resetSearch();
          }
          refreshMarkedParts();
        }
      } catch (_) {
        message('A könyvelés eredménye nem érkezett meg. Az Eredmény ellenőrzése gomb ugyanazt a kérést ellenőrzi.', true);
      } finally {
        busy = false;
        controls();
      }
    });
    retryColours.addEventListener('click', loadColours);
    markedRefresh.addEventListener('click', refreshMarkedParts);
    setInterval(() => {
      if (panel.isConnected && !panel.closest('[hidden]') && !document.hidden) refreshMarkedParts();
    }, 15000);
    refreshMarkedParts();
    loadColours();
    return panel;
  };
})();
