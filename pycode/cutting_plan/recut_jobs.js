(() => {
  const node = (tag, text, cls) => {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (cls) element.className = cls;
    return element;
  };
  const button = (text, action, cls = 'button') => {
    const element = node('button', text, cls);
    element.type = 'button';
    if (action) element.addEventListener('click', action);
    return element;
  };
  const statusLine = () => {
    const element = node('p', '', 'recut-job-status');
    element.setAttribute('role', 'status');
    return element;
  };
  const field = (label, input) => {
    const wrapper = node('label', label, 'row-field');
    wrapper.append(input);
    return wrapper;
  };
  const number = (value, min, max) => {
    const input = node('input');
    input.type = 'number';
    input.inputMode = 'numeric';
    input.step = '1';
    input.required = true;
    input.min = String(min);
    input.max = String(max);
    input.value = value == null ? '' : String(value);
    return input;
  };
  const amount = (quantity, caption) => {
    const element = node('span', '', 'recut-job-amount');
    element.append(node('strong', quantity + ' db'), node('small', caption));
    return element;
  };
  const details = row => [row.size, row.colour, row.edge === '-' ? '' : row.edge].filter(Boolean).join(' · ');
  const cutSize = row => row.size
    ? row.size.trim().replace(/\s*mm$/i, '').replace(/\s*[x×]\s*/gi, ' × ') + ' mm'
    : row.name;
  const workshopShades = {'Canyon tölgy':'Canyon', 'Sonoma tölgy':'Sonoma', 'Antracit kr.':'Antracit'};
  const partInfo = (title, detail) => {
    const element = node('span', '', 'recut-job-part');
    element.append(node('strong', title), node('small', detail));
    return element;
  };
  const total = lines => lines.reduce((sum, line) => sum + line.quantity, 0);
  const grouped = (items, keyOf) => {
    const groups = new Map();
    for (const item of items) {
      const key = keyOf(item);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(item);
    }
    return groups;
  };
  const materialId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, '0')).join('');
  const usableSize = row => row.dimensions?.every(value => value > 0) && row.colour.trim();

  let panel, load;
  window.cuttingRecutJobs = (makeSwatch, icon) => {
    if (panel) {
      load();
      return panel;
    }
    panel = node('section', '', 'recut-panel recut-jobs recut-workshop-view');
    const endpoint = window.CUTTING_LIVE.recut.queue;
    const focus = new URLSearchParams(location.search);
    const focused = row => row.operation === focus.get('operation') && row.production === focus.get('production')
      && focus.getAll('key').includes(row.key);
    let data, byMaterial, byNeed, loading = false, completing = false, focusHandled = false;
    const status = statusLine();
    const output = node('div');
    const history = node('div');
    const workList = node('div');
    const filters = node('div', '', 'activity-stages recut-work-filters');
    filters.setAttribute('role', 'group');
    filters.setAttribute('aria-label', 'Kisszabász területei');
    const workAreas = [
      ['', 'Összes'], ['korpusz_osszekeszites', 'Korpusz'], ['cnc_furas', 'CNC fúró'],
      ['front_osszekeszites', 'Frontozó'],
    ];
    let activeArea = '';
    let colourGroups = new Map();
    const recentCompletions = new Set();
    const areaButtons = new Map(workAreas.map(([operation, label]) => [operation, button(label, () => {
      activeArea = operation;
      for (const [area, control] of areaButtons) control.setAttribute('aria-pressed', String(area === activeArea));
      if (data) renderWorkList();
    })]));
    for (const [area, control] of areaButtons) control.setAttribute('aria-pressed', String(area === activeArea));
    filters.append(...areaButtons.values());
    output.append(node('h2', 'Kisszabász feladatai'), filters, workList);
    const dialog = node('dialog', '', 'dialog recut-job-dialog');
    dialog.setAttribute('aria-labelledby', 'recut-job-title');
    const views = node('div', '', 'activity-stages recut-job-views');
    views.setAttribute('role', 'group');
    views.setAttribute('aria-label', 'Visszavágási nézet');
    const workshop = button('Kisszabász feladatai', () => { selectView(output); load(); });
    const past = button('Vágási előzmények', () => { selectView(history); load(); });
    const refresh = button('Frissítés', () => load(true));
    function selectView(active) {
      for (const [view, control] of [[output, workshop], [history, past]]) {
        view.hidden = view !== active;
        control.setAttribute('aria-pressed', String(view === active));
      }
    }
    selectView(output);
    views.append(workshop, past, refresh);
    panel.append(views, status, output, history, dialog);

    async function request(url, options) {
      const response = await fetch(url, {cache:'no-store', ...options});
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'A művelet nem sikerült.');
      return result;
    }

    function show(result, refreshed = false) {
      data = result;
      byMaterial = new Map(data.materials.map(material => [material.id, material]));
      byNeed = new Map(data.needs.map(row => [row.id, []]));
      for (const assignment of data.assignments) {
        byNeed.get(assignment.need).push(assignment);
      }
      const completed = data.completed || [];
      const savedJobs = [...(data.pending || []), ...completed];
      const locked = new Set(savedJobs.flatMap(job => job.members));
      const parts = grouped(data.needs, row => row.part_key);

      const previousCards = [...colourGroups.values()].flat();
      const previousOrder = new Map(previousCards.map((row, index) => [row.dataset.workKey, index]));
      if (refreshed) {
        recentCompletions.clear();
      } else {
        const openTasks = new Set(previousCards.filter(row => row.dataset.state !== 'complete').map(row => row.dataset.workKey));
        for (const job of completed) {
          if (job.members.some(id => openTasks.has(id))) recentCompletions.add(job.id);
        }
      }
      const cards = [];
      for (const entries of parts.values()) {
        if (entries.some(row => locked.has(row.id))) continue;
        const requested = entries.reduce((sum, row) => sum + row.requested, 0);
        if (!requested) continue;
        const [part] = entries;
        const assignments = entries.flatMap(row => byNeed.get(row.id));
        const sources = [...grouped(assignments, item => item.material)]
          .map(([ident, matches]) => ({...byMaterial.get(ident), quantity:total(matches)}));
        const card = workCard(part.id, part, requested, sources, 'active', entries.map(row => row.operation));
        const change = workIcon('edit', 'Módosítás', () => edit(entries, true));
        change.dataset.workNeed = part.id;
        workButtons(card).append(change, workIcon('check', 'Készre jelentés', () => {
          finish({need:part.id, requested, versions:Object.fromEntries(entries.map(row => [row.id, row.version])),
            source_quantities:Object.fromEntries(sources.map(source => [source.id, source.source_quantity]))}, card);
        }));
        cards.push(card);
      }
      for (const job of data.pending || []) {
        const card = workCard(job.members[0], job, job.quantity, job.sources, 'pending');
        workButtons(card).append(workIcon('check', 'Könyvelés folytatása', () => finish({completion:job.id}, card)));
        cards.push(card);
      }
      for (const job of completed) {
        if (recentCompletions.has(job.id)) cards.push(completedCard(job));
      }
      cards.sort((left, right) => (previousOrder.get(left.dataset.workKey) ?? previousOrder.size) -
        (previousOrder.get(right.dataset.workKey) ?? previousOrder.size));
      colourGroups = grouped(cards, card => card.dataset.colour);
      renderWorkList();
      history.replaceChildren(node('h2', 'Vágási előzmények'), ...completed.map(completedCard));
      if (!completed.length) history.append(node('p', 'Még nincs elkészült vágás.', 'recut-job-empty'));
    }

    function renderWorkList() {
      const groups = [...colourGroups.values()].map(rows => activeArea
        ? rows.filter(row => row.dataset.operations.split(' ').includes(activeArea)) : rows);
      const blocks = [];
      for (const rows of groups) {
        if (!rows.length) continue;
        if (rows.length === 1) {
          blocks.push(rows[0]);
        } else {
          const block = node('div', '', 'recut-job-group recut-work-colour-group');
          block.append(...rows);
          blocks.push(block);
        }
      }
      if (!blocks.length) blocks.push(node('p', 'Nincs visszavágási feladat.', 'recut-job-empty'));
      workList.replaceChildren(...blocks);
    }

    function workIcon(name, label, action) {
      const element = action ? button('', action, 'recut-work-icon') : node('span', '', 'recut-work-icon');
      if (!action) element.setAttribute('role', 'img');
      if (name === 'check') element.classList.add('recut-work-done');
      element.innerHTML = icon(name);
      element.setAttribute('aria-label', label);
      element.title = label;
      return element;
    }

    function workButtons(card) {
      return card.querySelector('.recut-work-actions');
    }

    function completedCard(job) {
      const card = workCard(job.members[0], job, job.quantity, job.sources, 'complete');
      workButtons(card).append(workIcon('check', 'Elkészült'));
      return card;
    }

    function workCard(id, part, requested, materials, state, operations = part.operations || []) {
      const card = node('section', '', 'recut-job-group recut-work-card recut-work-task');
      card.dataset.workKey = id;
      card.dataset.colour = (part.colour || '').trim().normalize().toLocaleLowerCase('hu');
      card.dataset.operations = operations.join(' ');
      card.dataset.state = state;
      const colour = node('h3', '', 'recut-work-colour');
      if (part.colour) {
        const sample = makeSwatch(workshopShades[part.colour] || part.colour);
        if (sample) {
          sample.setAttribute('aria-hidden', 'true');
          colour.append(sample);
        }
        colour.append(node('span', part.colour));
      }
      const sizeKey = source => source.length + '×' + source.width;
      const bySize = grouped(materials, sizeKey);
      const sources = node('ul', '', 'recut-work-sources');
      sources.setAttribute('aria-label', 'Alapanyag és kivágandó méret');
      function cutLine(label, quantity, sourceCount, sourceCode) {
        const line = node('li');
        const arrow = node('span', '→', 'recut-cut-arrow');
        arrow.setAttribute('aria-hidden', 'true');
        const source = node('span', '', 'recut-cut-metric');
        source.append(node('span', label));
        if (sourceCount != null) source.append(node('strong', sourceCount + ' db', 'recut-cut-amount'));
        if (sourceCode) source.append(node('small', sourceCode));
        const target = node('span', '', 'recut-cut-metric recut-cut-target');
        target.append(node('strong', cutSize(part).replace(/ mm$/, '').replaceAll(' × ', '×')),
          node('strong', quantity + ' db', 'recut-cut-amount'));
        line.append(source, arrow, target);
        sources.append(line);
      }
      for (const source of materials) {
        const size = sizeKey(source);
        const similar = new Set(bySize.get(size).map(item => item.part_number)).size > 1;
        cutLine(source.length ? size : source.label, source.quantity, source.source_quantity, similar ? source.part_number : '');
      }
      const own = requested - total(materials);
      if (own > 0) cutLine('Saját raktárból', own);
      card.append(colour, sources, node('div', '', 'recut-work-actions'));
      return card;
    }

    function chooseReceipt(parts) {
      return new Promise(resolve => {
        const title = node('h2', 'Melyik cikkszám készült el?');
        title.id = 'recut-job-title';
        const form = node('form', '', 'recut-job-editor');
        const select = node('select');
        select.required = true;
        select.append(new Option('Válassz cikkszámot', ''));
        for (const part of parts) {
          select.append(new Option([part.part_number, part.description].filter(Boolean).join(' · '), part.part_number));
        }
        const actions = node('footer', '', 'recut-job-actions recut-job-footer');
        const confirm = node('button', 'Készre jelentés', 'button primary');
        confirm.type = 'submit';
        actions.append(button('Mégse', () => dialog.close()), confirm);
        form.append(title, field('Kész alkatrész cikkszáma', select), actions);
        let picked;
        form.addEventListener('submit', event => { event.preventDefault(); picked = select.value; dialog.close(); });
        dialog.addEventListener('close', () => resolve(picked), {once:true});
        dialog.replaceChildren(form);
        dialog.showModal();
      });
    }

    async function finish(payload, card) {
      if (completing || dialog.open) return;
      completing = true;
      output.inert = true;
      const previousState = card.dataset.state;
      card.dataset.state = 'pending';
      card.setAttribute('aria-busy', 'true');
      status.dataset.error = 'false';
      status.textContent = '';
      try {
        if (payload.need) {
          const options = await request(endpoint + '?' + new URLSearchParams({gotove:payload.need}));
          if (!options.parts.length) throw new Error('A kész alkatrész cikkszáma nem található a Félkész katalógusban.');
          payload.part_number = options.parts.length === 1 ? options.parts[0].part_number : await chooseReceipt(options.parts);
          if (!payload.part_number) return;
        }
        const result = await request(endpoint, {
          method:'POST', headers:{'Content-Type':'application/json', 'X-Requested-With':'Divian-HUB'},
          body:JSON.stringify({action:'complete', ...payload}),
        });
        show(result);
      } catch (problem) {
        try {
          show(await request(endpoint));
        } catch (_) {
          // Keep the original error visible if the queue also fails to load.
        }
        status.dataset.error = 'true';
        status.textContent = problem.message;
      } finally {
        card.dataset.state = previousState;
        card.removeAttribute('aria-busy');
        completing = false;
        output.inert = false;
      }
    }

    function edit(entries, inWorkshop = false) {
      const [first] = entries;
      const knownSpecs = entries.filter(usableSize);
      const row = {...first, quantity:total(entries), requested:entries.reduce((sum, item) => sum + item.requested, 0),
        colour:knownSpecs[0]?.colour || first.colour,
        dimensions:knownSpecs.length ? [0,1].map(axis => Math.max(...knownSpecs.map(item => item.dimensions[axis]))) : null};
      const versions = Object.fromEntries(entries.map(item => [item.id, item.version]));
      const assignments = entries.flatMap(item => byNeed.get(item.id));
      const draft = [...grouped(assignments, item => item.material)].map(([id, parts]) => {
        const source = byMaterial.get(id);
        return {id, quantity:total(parts), source, sourceCount:source.source_quantity};
      });
      const header = node('header', '', 'dialog-header');
      const title = node('h2', inWorkshop ? cutSize(row) : row.name);
      title.id = 'recut-job-title';
      const heading = node('div');
      const departments = [...new Set(entries.map(item => item.department))].join(', ');
      const context = entries.length === 1 ? ['Gyártás ' + row.production, row.reference] : [];
      const subtitle = inWorkshop ? row.colour : [row.part_number, details(row), departments, ...context].filter(Boolean).join(' · ');
      heading.append(title, node('small', subtitle));
      const close = button('×', () => dialog.close(), 'close');
      close.setAttribute('aria-label', 'Bezárás');
      header.append(heading, close);
      const body = node('div');
      dialog.replaceChildren(header, body);
      let lookup, saving = false;
      const cleanup = () => {
        lookup?.abort();
        dialog.oncancel = null;
      };
      dialog.addEventListener('close', cleanup, {once:true});
      dialog.oncancel = event => {
        if (saving) event.preventDefault();
        else if (lookup) {
          event.preventDefault();
          showDraft();
        }
      };

      const form = node('form', '', 'recut-job-editor');
      const count = number(row.requested, 0, row.quantity);
      const figures = node('div', '', 'recut-job-figures');
      if (!inWorkshop) figures.append(partInfo(row.quantity + ' db', 'Pirossal jelölve'));
      figures.append(field(inWorkshop ? 'Kivágandó (db)' : 'Visszavágandó (db)', count));
      const materials = node('section', '', 'recut-source-block');
      const materialsTitle = node('div', '', 'recut-job-actions');
      const add = button('Alapanyag hozzáadása', showPicker, 'button secondary');
      materialsTitle.append(node('h3', 'Biztosított alapanyag'), add);
      const paired = node('div', '', 'recut-source-list');
      const balance = node('p', '', 'recut-job-balance');
      materials.append(materialsTitle, paired, balance);
      const error = statusLine();
      const actions = node('footer', '', 'recut-job-actions recut-job-footer');
      const save = node('button', 'Igény mentése', 'button primary');
      save.type = 'submit';
      const cancel = button('Mégse', () => dialog.close());
      actions.append(cancel, save);
      form.append(figures, materials, error, actions);

      function updateBalance() {
        const remaining = count.valueAsNumber - total(draft);
        const over = remaining < 0;
        count.setCustomValidity(over ? 'Csökkentsd a párosított darabszámot is.' : '');
        add.disabled = !usableSize(row) || !count.validity.valid || remaining <= 0;
        if (!usableSize(row)) add.title = 'A készletkereséshez a tétel színe és mérete is szükséges.';
        balance.dataset.error = String(over);
        if (over) balance.textContent = 'A párosítás ' + (-remaining) + ' db-bal több a visszavágandó mennyiségnél.';
        else if (remaining > 0) balance.textContent = remaining + ' db a kisszabász saját raktárából.';
        else if (remaining === 0) balance.textContent = draft.length ? 'Minden darabhoz van alapanyag.' : 'Ehhez a tételhez nincs visszavágási feladat.';
        else balance.textContent = '';
      }

      function showDraft() {
        lookup?.abort();
        lookup = null;
        paired.replaceChildren();
        for (const entry of draft) {
          const line = node('div', '', 'recut-source-line');
          const quantity = number(entry.quantity, 1, row.quantity);
          const source = entry.source;
          const name = source.length ? source.length + ' × ' + source.width + ' mm' : source.label;
          const picked = number(entry.sourceCount, 1, 9999999);
          picked.required = entry.fresh || source.source_quantity != null;
          picked.readOnly = Boolean(source.workshop_locked);
          picked.addEventListener('input', () => { entry.sourceCount = picked.value === '' ? null : picked.valueAsNumber; });
          const quantityField = field('Kivágandó (db)', quantity);
          quantity.addEventListener('input', () => {
            entry.quantity = quantity.valueAsNumber || 0;
            updateBalance();
          });
          const remove = button('Eltávolítás', () => {
            draft.splice(draft.indexOf(entry), 1);
            showDraft();
            (add.disabled ? count : add).focus();
          });
          remove.setAttribute('aria-label', name + ' eltávolítása');
          const fields = node('div', '', 'recut-source-counts');
          fields.append(field('Raktárról vitt (db)', picked), quantityField);
          line.append(partInfo(name, source.part_number), fields, remove);
          paired.append(line);
        }
        updateBalance();
        body.replaceChildren(form);
      }

      function showPicker() {
        const [minLength, minWidth] = row.dimensions;
        const picker = node('div', '', 'recut-material-picker');
        const pickerTitle = node('h3', 'Alapanyag választása');
        const searchForm = node('form', '', 'recut-material-filter');
        const length = number(minLength, minLength, 9999);
        const width = number(minWidth, minWidth, 9999);
        const search = node('button', 'Keresés a készletben', 'button primary');
        search.type = 'submit';
        searchForm.append(field('Min. hosszúság (mm)', length), field('Min. szélesség (mm)', width), search);
        const results = node('div', '', 'recut-source-list');
        const info = statusLine();
        const back = button('Vissza az igényhez', () => { showDraft(); add.focus(); });
        picker.append(pickerTitle, searchForm, info, results, back);
        body.replaceChildren(picker);
        length.focus();

        function choose(source, shared) {
          draft.push({id:shared ? source.id : materialId(), quantity:count.valueAsNumber - total(draft),
            source, fresh:!shared, sourceCount:shared ? source.source_quantity : 1});
          showDraft();
          paired.lastElementChild.querySelector('input').focus();
        }

        function resultGroup(title, sources, shared) {
          if (!sources.length) return;
          const group = node('section', '', 'recut-picker-results');
          group.append(node('h4', title));
          for (const source of sources) {
            const option = button('', () => choose(source, shared), 'recut-job-row');
            option.append(partInfo(source.length + ' × ' + source.width + ' mm',
              [source.part_number, source.description].filter(Boolean).join(' · ')));
            if (!shared) option.append(amount(source.available, 'Raktáron'));
            else if (source.source_quantity != null) option.append(amount(source.source_quantity, 'Raktárról vitt'));
            option.append(node('span', '›', 'recut-job-arrow'));
            option.lastChild.setAttribute('aria-hidden', 'true');
            group.append(option);
          }
          results.append(group);
        }

        async function find() {
          lookup?.abort();
          const controller = new AbortController();
          lookup = controller;
          search.disabled = true;
          results.replaceChildren();
          info.dataset.error = 'false';
          info.textContent = 'Félkész készlet ellenőrzése…';
          try {
            const query = new URLSearchParams({anyag:row.id, hossz:length.value, szelesseg:width.value});
            const result = await request(endpoint + '?' + query, {signal:controller.signal});
            if (controller.signal.aborted) return;
            const shared = result.shared.filter(source => !draft.some(entry => entry.id === source.id));
            resultGroup('Már párosított alapanyag', shared, true);
            resultGroup('Félkész raktár', result.stock, false);
            info.textContent = results.children.length ? '' : 'Ebben a színben és méretben nincs elérhető alapanyag.';
          } catch (problem) {
            if (controller.signal.aborted) return;
            info.dataset.error = 'true';
            info.textContent = problem.message;
          } finally {
            if (!controller.signal.aborted) search.disabled = false;
          }
        }
        searchForm.addEventListener('submit', event => { event.preventDefault(); find(); });
        searchForm.addEventListener('input', () => {
          lookup?.abort();
          results.replaceChildren();
          info.textContent = '';
          search.disabled = false;
        });
        find();
      }

      count.addEventListener('input', updateBalance);
      form.addEventListener('submit', async event => {
        event.preventDefault();
        saving = close.disabled = cancel.disabled = save.disabled = true;
        form.inert = true;
        try {
          const result = await request(endpoint, {
            method:'POST', headers:{'Content-Type':'application/json', 'X-Requested-With':'Divian-HUB'},
            body:JSON.stringify({need:row.id, versions, requested:count.valueAsNumber,
              assignments:draft.map(entry => ({
                id:entry.id, quantity:entry.quantity,
                part_number:entry.fresh ? entry.source.part_number : undefined,
                source_quantity:entry.sourceCount !== entry.source.source_quantity && entry.sourceCount != null
                  ? entry.sourceCount : undefined,
                previous_source_quantity:entry.source.source_quantity ?? null,
              }))})
          });
          dialog.close();
          status.dataset.error = 'false';
          status.textContent = 'Visszavágási igény mentve.';
          show(result);
          const currentRow = output.querySelector('[data-work-need="' + row.id + '"]');
          currentRow?.focus();
        } catch (problem) {
          error.dataset.error = 'true';
          error.textContent = problem.message;
        } finally {
          form.inert = false;
          saving = close.disabled = cancel.disabled = save.disabled = false;
        }
      });
      showDraft();
      dialog.showModal();
      count.focus();
    }

    load = async (refreshed = false) => {
      if (loading || completing || dialog.open) return;
      loading = refresh.disabled = true;
      try {
        const previous = data;
        const query = new URLSearchParams();
        for (const name of ['operation', 'production', 'key']) for (const value of focus.getAll(name)) query.append(name, value);
        if (!data) status.textContent = 'Igények betöltése…';
        const result = await request(endpoint + '?' + query);
        if (dialog.open || completing || data !== previous) return;
        if (!data || status.dataset.error === 'true') status.textContent = '';
        if (refreshed || JSON.stringify(result) !== JSON.stringify(previous)) show(result, refreshed);
        if (!focusHandled) {
          focusHandled = true;
          const match = data.needs.find(focused);
          if (match) {
            const entries = data.needs.filter(row => row.part_key === match.part_key);
            const booked = [...(data.pending || []), ...(data.completed || [])];
            if (!booked.some(job => job.members.some(id => entries.some(row => row.id === id)))) edit(entries);
          }
        }
      } catch (problem) {
        status.dataset.error = 'true';
        status.textContent = problem.message;
      } finally {
        loading = refresh.disabled = false;
      }
    };
    const refreshVisible = () => {
      if (panel.isConnected && !panel.closest('[hidden]') && !document.hidden) load();
    };
    setInterval(refreshVisible, 5000);
    document.addEventListener('visibilitychange', refreshVisible);
    load();
    return panel;
  };
})();
