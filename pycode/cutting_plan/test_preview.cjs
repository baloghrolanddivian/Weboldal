// State-transition checks against the actual inline app, without browser automation.
// This small DOM test double checks events and validation; it does not test layout.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

class Node {
  constructor(tag = 'div') {
    this.tagName = tag; this.children = []; this.events = {}; this.attrs = {};
    this.style = {}; this.value = ''; this.hidden = false; this.open = false;
    this.classList = {add() {}, remove() {}};
  }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return (this.text || '') + this.children.map(n => n.textContent).join(''); }
  set innerHTML(value) { this.html = value; this.children = []; this.text = ''; }
  append(...nodes) { this.children.push(...nodes.map(n => typeof n === 'string' ? textNode(n) : n)); }
  replaceChildren(...nodes) { this.children = []; this.text = ''; this.append(...nodes); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  addEventListener(event, fn) { (this.events[event] ||= []).push(fn); }
  dispatch(type) { for (const fn of this.events[type] || []) fn({target: this, preventDefault() {}, stopPropagation() {}}); }
  click() { if (!this.disabled) this.dispatch('click'); }
  showModal() { this.open = true; }
  close() { this.open = false; }
  querySelectorAll(selector) {
    return descendants(this).filter(n => selector === 'input' ? n.tagName === 'input' : selector.startsWith('.') && (n.className || '').split(' ').includes(selector.slice(1)));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  checkValidity() {
    if (this.type !== 'number') return true;
    if (this.value === '') return !this.required;
    const value = Number(this.value);
    return Number.isInteger(value) && value >= Number(this.min) && value <= Number(this.max);
  }
  reportValidity() { return this.checkValidity(); }
}
function textNode(value) { const n = new Node('#text'); n.textContent = value; return n; }
function descendants(node) { return node.children.flatMap(n => [n, ...descendants(n)]); }

const storage = new Map();
function load() {
  const ids = new Map();
  const get = id => { if (!ids.has(id)) ids.set(id, new Node()); return ids.get(id); };
  const context = vm.createContext({
    console, structuredClone, Intl, Date, setTimeout: () => 1, clearTimeout() {},
    window: {scrollTo() {}},
    document: {getElementById: get, createElement: tag => new Node(tag), createTextNode: textNode, querySelectorAll: () => []},
    localStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value)},
  });
  const markup = fs.readFileSync(path.join(__dirname, 'preview.html'), 'utf8').replace(/\r\n/g, '\n');
  for (const [, attrs] of markup.matchAll(/<input\b([^>]+)>/g)) {
    const id = attrs.match(/\bid="([^"]+)"/)?.[1]; if (!id) continue;
    const input = get(id); input.tagName = 'input';
    for (const key of ['type', 'min', 'max', 'step']) { const value = attrs.match(new RegExp(`\\b${key}="([^"]+)"`))?.[1]; if (value !== undefined) input[key] = value; }
    input.required = /\brequired\b/.test(attrs);
  }
  let source = markup.match(/<script>([\s\S]*?)<\/script>/)[1];
  source = source.replace('if(LIVE)startLive();else{persist();render();}', 'globalThis.trial={get state(){return state},switchRole,persist,boardContext,boardLabel,sum,sheetGroups,addToPallet,activeDraft,closePallet,setPalletQuantity,moveTrialPallet,openNumber,storedQuantity};if(LIVE)startLive();else{persist();render();}');
  vm.runInContext(source, context);
  return {context, get, app: context.trial};
}
let {context, get, app} = load();
function controls() { return descendants(get('main')); }
function buttons() { return controls().filter(n => n.tagName === 'button'); }
const openRowForm=()=>controls().find(n=>n.className==='inline-row-form'&&!n.hidden);
const rowField=(form,name)=>form.querySelectorAll('input').find(input=>input.name===name);
function clickText(text) {
  const button = buttons().find(n => n.textContent === text);
  assert.ok(button, `Missing button: ${text}`); button.click();
}
function tapRow(index) {
  const button = controls().filter(n => (n.className || '').split(' ').includes('operator-row'))[index];
  assert.ok(button, 'Missing row'); button.click(); return button;
}
function clickAria(text) {
  const button = controls().find(n => n.attrs['aria-label']?.includes(text));
  assert.ok(button, `Missing accessible button: ${text}`); button.click();
}
function showColour(colour, boards) {
  assert.ok(controls().some(n => (n.className || '').split(' ').includes('ledger-card') && (boards === undefined ? n.attrs['aria-label']?.startsWith(colour + ',') : n.attrs['aria-label'] === `${colour}, ${boards} tábla`)), `Colour missing from the continuous notebook: ${colour}`);
}
function sendColour(colour) { showColour(colour); clickAria(colour + ' kiküldése'); }
function choosePalette(colour) { const option = get('colourOptions').children.find(n => n.attrs['aria-label'] === `${colour} kiválasztása`); assert.ok(option, `Missing colour option: ${colour}`); option.click(); }
const source = require('./preview_sample_199.json');
const html = fs.readFileSync(path.join(__dirname, 'preview.html'), 'utf8');
const embedded = JSON.parse(html.match(/const SAMPLE199 = ([\s\S]*?);\r?\nconst icons/)[1]);
assert.deepEqual(embedded, source, 'Embedded standalone sample must match the read-only export');
assert.equal(app.state.jobs.length, 7);
assert.equal(app.state.jobs.reduce((n, j) => n + app.sum(j, 'boards'), 0), 199);
assert.ok(app.state.jobs.every(j => j.stage === 'plan' && j.name === ''));
assert.equal(app.state.templates.length, 7);
assert.deepEqual(controls().filter(n => n.className === 'ledger-card').map(n => n.attrs['aria-label']), source.plans.map(p => `${p.colour}, ${p.mainRows.reduce((n,r)=>n+Number(r.boards||0),0)} tábla`), 'All colours must be rendered together in source order');
assert.ok(!buttons().some(n => n.textContent === 'Előző lap' || n.textContent === 'Következő lap'));
const dateInput = () => controls().find(n => n.attrs['aria-label'] === 'Füzet napja');
const originalDay = dateInput().value;
get('main').querySelector('.book-days').scrollTop = 420;
clickAria('Következő nap');
assert.equal(controls().filter(n => n.className === 'ledger-card').length, 0);
clickAria('Előző nap');
assert.equal(dateInput().value, originalDay);
assert.equal(get('main').querySelector('.book-days').scrollTop, 420);
dateInput().value = '2026-12-31'; dateInput().dispatch('change'); clickAria('Következő nap');
assert.equal(dateInput().value, '2027-01-01'); clickAria('Előző nap'); assert.equal(dateInput().value, '2026-12-31');
dateInput().value = '2028-02-28'; dateInput().dispatch('change'); clickAria('Következő nap');
assert.equal(dateInput().value, '2028-02-29'); clickAria('Következő nap'); assert.equal(dateInput().value, '2028-03-01');
dateInput().value = originalDay; dateInput().dispatch('change');
assert.equal(controls().filter(n => n.className === 'ledger-card').length, 7);
for (const colour of source.plans.map(p => p.colour)) showColour(colour);
assert.equal(app.state.jobs[0].rows[13].pieces, '', 'Missing offcut quantity must remain unknown');
assert.equal(app.state.jobs[2].rows[0].strip100, true);
// Direct, searchable colour picking creates no empty jobs on cancel or duplicate selection.
clickText('+ Szín'); assert.equal(get('colourPickerDialog').open, true); assert.equal(app.state.jobs.length, 7);
get('colourPickerDialog').close(); assert.equal(app.state.jobs.length, 7);
clickText('+ Szín'); get('colourSearch').value = 'feher'; get('colourSearch').dispatch('input');
assert.equal(get('colourOptions').children.length, 2); choosePalette('Fehér');
assert.equal(app.state.jobs.length, 7); assert.equal(app.state.jobs[0].rows.length, 19);
clickAria('Etna szín módosítása'); choosePalette('Antracit');
assert.equal(app.state.jobs[6].colour, 'Antracit'); assert.equal(app.state.jobs[6].name, '');
clickAria('Antracit szín módosítása'); choosePalette('Etna');

// Dispatch only Kasmir, with its real shared-board layout and no generated name.
sendColour('Kasmír');
let processedPalletId = null;
const job = () => processedPalletId ? app.state.jobs.find(j => j.id === processedPalletId) : app.state.jobs.find(j => j.colour === 'Kasmír' && j.origin !== 'pallet');
assert.equal(job().stage, 'cut');
assert.equal(job().name, '');
assert.equal(app.state.jobs.filter(j => j.stage === 'plan').length, 6);
assert.equal(app.sum(job(), 'boards'), 20, 'Shared board rows must not be double-counted');
assert.equal(app.boardLabel(job(), 0), '4 tábla');
assert.equal(app.boardLabel(job(), 1), 'közös 4 tábla');
assert.equal(app.boardLabel(job(), 3), 'közös 16 tábla');
assert.deepEqual(Array.from(app.sheetGroups(job()).values(), group => [group.boards, group.indices.length]), [[4, 2], [16, 4]], 'The brace must join the two real cutting groups');
get('toastUndo').click(); assert.equal(job().stage, 'plan');
sendColour('Kasmír');
clickAria('Kasmír szín módosítása'); choosePalette('Antracit');
assert.equal(app.state.jobs.find(j=>j.colour==='Antracit').stage,'cut');
clickAria('Antracit szín módosítása'); choosePalette('Kasmír');
app.switchRole('cut');
const cutGroups = controls().filter(n => n.className === 'operator-cut-group');
assert.deepEqual(cutGroups.map(group => [group.attrs['aria-label'], group.children.length]),
  [['Egybevágás · 4 tábla', 2], ['Egybevágás · 16 tábla', 4]]);
for (const group of cutGroups) {
  const [firstRow] = group.children;
  const boards = firstRow.children.find(cell => cell.className === 'ledger-group-boards has-brace');
  assert.equal(boards.rowSpan, group.children.length);
  assert.ok(boards.children.some(label => label.textContent === 'Egybevágás'));
}
tapRow(0);
assert.equal(job().rows[0].cut, true);
assert.ok(tapRow(0).className.includes('ledger-done'));
assert.equal(job().rows[0].cut, false);
assert.equal(job().rows[0].actual, 24);
assert.match(job().events.at(-1).text, /jelölés visszavonva/);
tapRow(0);
app.switchRole('plan');
clickAria('Kasmír, 1. sor · Levágva');
assert.equal(openRowForm(),undefined);
clickAria('Kasmír, 2. sor szerkesztése');
const sentRowForm=openRowForm();
assert.equal(sentRowForm.tagName,'form');
assert.ok(descendants(sentRowForm).some(n=>n.textContent==='Sor törlése'&&n.hidden));
const plannedWidth=rowField(sentRowForm,'w').value;
assert.equal(plannedWidth,String(job().rows[1].w));
rowField(sentRowForm,'w').value='825';sentRowForm.dispatch('submit');
app.switchRole('cut');
assert.ok(controls().some(n=>n.attrs['aria-label']?.startsWith('825 × ')));
app.switchRole('plan');
clickAria('Kasmír, 2. sor szerkesztése');
rowField(openRowForm(),'w').value=plannedWidth;openRowForm().dispatch('submit');
app.switchRole('cut');
for (let i = 1; i < 6; i++) tapRow(i);
assert.equal(job().stage, 'cut');
assert.equal(app.state.jobs.filter(j => j.stage === 'wrap').length, 0, 'Cutting alone must not send a pallet');
assert.equal(get('trialPallet').hidden, false);
get('trialPalletCollapse').click(); assert.equal(get('trialPalletBody').hidden, true);
get('trialPalletCollapse').click(); assert.equal(get('trialPalletBody').hidden, false);
for (let i = 0; i < 6; i++) app.addToPallet(job(), i);
assert.equal(app.activeDraft(originalDay).allocations.reduce((n,a)=>n+a.quantity,0), 164);
tapRow(0);
assert.equal(job().rows[0].cut, true);
assert.match(get('toastText').textContent, /vedd le a darabokat a raklapról/);
const pendingInput=descendants(get('trialPalletItems')).find(n=>n.tagName==='input');
pendingInput.value='25';pendingInput.dispatch('input');
assert.equal(get('trialPalletClose').disabled,true,'An invalid visible quantity must block closing');
assert.equal(app.closePallet(originalDay),false);
assert.equal(app.activeDraft(originalDay).allocations[0].quantity,24);
const otherInput=descendants(get('trialPalletItems')).filter(n=>n.tagName==='input')[1];
otherInput.dispatch('input');assert.equal(get('trialPalletClose').disabled,true,'Another unchanged field must not bypass an invalid edit');
pendingInput.value='20';pendingInput.dispatch('input');
assert.equal(get('trialPalletClose').disabled,true,'Uncommitted edits must also block closing');
pendingInput.dispatch('change');assert.equal(app.activeDraft(originalDay).allocations[0].quantity,20);
assert.equal(get('trialPalletClose').disabled,false);
app.addToPallet(job(),0);assert.equal(app.activeDraft(originalDay).allocations[0].quantity,24);
const workingPallet=app.activeDraft(originalDay);assert.equal(app.setPalletQuantity(workingPallet,workingPallet.allocations[5],0),true);assert.equal(workingPallet.allocations.length,5);
tapRow(5);assert.equal(job().rows[5].cut,false);
tapRow(5);app.addToPallet(job(),5);
assert.equal(workingPallet.name,'Raklap');
get('trialPalletClose').click();
assert.equal(job().stage, 'cut_done');
processedPalletId = app.state.pallets[0].taskId;
assert.equal(job().stage, 'wrap'); assert.equal(job().rows.length, 6);

// Keypad reject limits, whole-pallet wrapping and automatic transfer.
app.switchRole('wrap');
clickText('Darabszám módosítása'); get('operatorEditList').children[0].click();
const key = value => get('keypad').children.find(n => n.textContent === value).click();
key('9'); key('9'); get('numberSave').click();
assert.equal(get('numberDialog').open, true);
assert.equal(get('numberError').hidden, false);
assert.equal(job().rows[0].reject, 0);
key('Törlés'); for(const digit of String(job().rows[0].actual-1))key(digit); get('numberSave').click();
assert.equal(job().rows[0].reject, 1);
assert.equal(job().rows[0].wrap, false);
clickText('✓ Teljes raklap fóliázva');
assert.equal(job().stage, 'store');
assert.ok(job().rows.every(r => r.wrap));
assert.equal(job().rows.reduce((n, r) => n + r.actual - r.reject, 0), 163);
app.switchRole('store');
app.openNumber(job(),0);key('9');key('9');get('numberSave').click();assert.equal(get('numberError').hidden,false);
key('Törlés');key('2');get('numberSave').click();assert.equal(job().rows[0].storedActual,2);
app.openNumber(job(),0);key('3');get('numberSave').click();assert.equal(job().rows[0].storedActual,3);
clickText('✓ Teljes raklap elpakolva');
assert.equal(job().stage, 'done');
get('toastUndo').click(); assert.equal(job().stage, 'store');
assert.ok(job().rows.every(r => !r.stored));
clickText('✓ Teljes raklap elpakolva');
assert.equal(job().stage, 'done');

// Notebook validates incomplete new rows but permits actual blank board continuations.
app.switchRole('plan');
assert.equal(controls().filter(n=>(n.className||'').split(' ').includes('ledger-card')).length,7,'Physical pallet tasks must not duplicate notebook colours');
showColour('Fehér');
const draft = app.state.jobs.find(j => j.colour === 'Fehér');
assert.equal(draft.rows[10].boards, '');
assert.equal(app.boardLabel(draft, 10), 'közös 4 tábla');
clickAria('Fehér, 1. sor szerkesztése');
const draftRowForm=openRowForm();
assert.equal(draftRowForm.tagName,'form');
rowField(draftRowForm,'pieces').value='290';clickText('Mégse');
assert.equal(openRowForm(),undefined);
assert.notEqual(draft.rows[0].actual,290);
clickAria('Fehér, 1. sor szerkesztése');
rowField(draftRowForm,'pieces').value='290';draftRowForm.dispatch('submit');
assert.equal(draft.rows[0].actual, 290);
clickAria('Fehér új sor');
const inlineForm=openRowForm();
assert.ok(inlineForm);assert.equal(rowField(inlineForm,'pieces').value,'');
inlineForm.dispatch('submit');assert.equal(draft.rows.length,19);
for(const [name,value] of [['w','600'],['h','300'],['boards','1'],['pieces','8']]){
  rowField(inlineForm,name).value=value;
}
get('history').click();
assert.equal(get('main').hidden,true);
assert.equal(get('activityHistory').hidden,false);
get('history').click();
assert.equal(get('main').hidden,false);
assert.equal(get('activityHistory').hidden,true);
assert.ok(controls().includes(inlineForm));
inlineForm.dispatch('submit');assert.equal(draft.rows.length,20);
assert.equal(draft.rows.at(-1).pieces,8);
clickAria('Fehér beállításai'); get('saveLedgerBlock').click(); assert.equal(app.state.templates.length, 8);
sendColour('Fehér'); assert.equal(draft.stage, 'cut');
assert.equal(draft.name, '', 'Dispatch must keep an optional name empty');
assert.equal(app.state.jobs.filter(j => j.stage === 'plan').length, 5);
get('toastUndo').click(); assert.equal(draft.stage, 'plan');
sendColour('Fehér'); assert.equal(draft.stage, 'cut');

// A missing actual quantity opens the keypad rather than inventing zero pieces.
app.switchRole('cut'); clickAria('963 × 330 mm');
assert.equal(draft.rows[13].cut, false);
assert.equal(draft.rows[13].actual, '');
get('numberSave').click(); assert.equal(get('numberDialog').open, true);
assert.equal(get('numberError').hidden, false);
key('2'); get('numberSave').click();
assert.equal(draft.rows[13].actual, 2);
assert.equal(draft.rows[13].cut, false);
clickAria('963 × 330 mm'); assert.equal(draft.rows[13].cut, true);

// Blocks preserve strip100 and do not assign names; duplicate pending colours merge.
app.switchRole('plan'); clickText('Blokkok');
const block = controls().find(n => n.className === 'template-card' && n.textContent.startsWith('San Remo'));
descendants(block).find(n => n.tagName === 'button').click();
assert.equal(get('colourPickerDialog').open, true); choosePalette('Fehér');
const copied = app.state.jobs.at(-1);
assert.equal(copied.name, '');
assert.equal(copied.rows[0].strip100, true);
assert.equal(copied.colour, 'Fehér');
showColour('Fehér', 15);
const copiedCard = controls().find(n => n.className === 'ledger-card' && n.attrs['aria-label'] === 'Fehér, 15 tábla');
descendants(copiedCard).find(n => n.className === 'ledger-colour').click(); choosePalette('San Remo');
assert.equal(app.state.jobs.filter(j => j.stage === 'plan' && j.colour === 'San Remo').length, 2);
assert.equal(copied.cutName,'Vágási kép 1');
assert.equal(copied.colour,'San Remo');

// Reload retains all changes and storage errors are visible.
({context, get, app} = load());
assert.equal(app.state.jobs.find(j => j.colour === 'Kasmír' && j.origin !== 'pallet').stage, 'cut_done');
assert.equal(app.state.jobs.find(j => j.id === processedPalletId).stage, 'done');
assert.equal(app.state.jobs.find(j => j.id === 'VT-001').rows[0].pieces, 290);
assert.equal(app.state.templates.length, 8);
// Split and mixed pallets preserve quantities and the existing 144-piece capacity.
const cutRow = (w,h,actual) => ({w,h,boards:0,pieces:actual,actual,cut:true,wrap:false,reject:0,stored:false,group:'main'});
const splitSource={id:'TEST-A',colour:'Fehér',day:originalDay,stage:'cut',name:'',rows:[cutRow(724,505,288)],events:[]};
const mixedSource={id:'TEST-B',colour:'Kasmír',day:originalDay,stage:'cut',name:'',rows:[cutRow(824,570,24)],events:[]};
app.state.jobs.push(splitSource,mixedSource);app.switchRole('cut');
app.addToPallet(splitSource,0);let pallet=app.activeDraft(originalDay);assert.equal(pallet.allocations[0].quantity,144);
app.openNumber(splitSource,0);key('1');get('numberSave').click();assert.equal(get('numberError').hidden,false);assert.equal(splitSource.rows[0].actual,288);
key('Törlés');key('2');key('8');key('9');get('numberSave').click();assert.equal(splitSource.rows[0].actual,289);assert.equal(splitSource.rows[0].cut,true);
app.openNumber(splitSource,0);key('2');key('8');key('8');get('numberSave').click();
app.addToPallet(mixedSource,0);assert.equal(pallet.allocations.reduce((n,a)=>n+a.quantity,0),168);
assert.equal(app.setPalletQuantity(pallet,pallet.allocations[0],145),false);
assert.equal(app.setPalletQuantity(pallet,pallet.allocations[0],100),true);app.addToPallet(splitSource,0);assert.equal(pallet.allocations[0].quantity,144);
app.closePallet(originalDay);assert.equal(splitSource.stage,'cut');assert.equal(mixedSource.stage,'cut_done');
assert.equal(app.state.jobs.find(j=>j.id===pallet.taskId).colour,'Vegyes raklap');
const mixedPalletTask=app.state.jobs.find(j=>j.id===pallet.taskId);
app.addToPallet(splitSource,0);pallet=app.activeDraft(originalDay);assert.equal(pallet.allocations[0].quantity,144);app.closePallet(originalDay);assert.equal(splitSource.stage,'cut_done');
const secondSplitTask=app.state.jobs.find(j=>j.id===pallet.taskId);
const ledgerStatus=colour=>{
  const card=controls().find(n=>n.attrs['aria-label']===colour+', 0 tábla');
  return descendants(card).find(n=>n.tagName==='tr'&&n.attrs['data-ledger-status']).attrs['data-ledger-status'];
};
app.switchRole('plan');
assert.equal(ledgerStatus('Fehér'),'cut');
mixedPalletTask.rows.forEach(row=>row.stored=true);
app.switchRole('plan');
assert.equal(ledgerStatus('Fehér'),'cut');
assert.equal(ledgerStatus('Kasmír'),'stored');
const bookDayButton=day=>buttons().find(n=>n.id==='book-toggle-'+day);
const dayProgress=button=>descendants(button).filter(n=>n.className==='cut-day-progress');
const bookProgress=day=>dayProgress(bookDayButton(day));
const progressCount=(day,status)=>Number.parseInt(bookProgress(day).find(n=>n.attrs['data-ledger-status']===status)?.textContent||'0',10);
bookDayButton(originalDay).click();
assert.equal(bookDayButton(originalDay).attrs['aria-expanded'],'false');
assert.equal(bookDayButton(originalDay).attrs['data-ledger-status'],undefined);
const cutBefore=progressCount(originalDay,'cut'),storedBefore=progressCount(originalDay,'stored');
assert.ok(cutBefore>0&&storedBefore>0);
secondSplitTask.rows[0].stored=true;
app.switchRole('plan');
assert.equal(bookDayButton(originalDay).attrs['aria-expanded'],'false');
assert.equal(progressCount(originalDay,'cut'),cutBefore-1);
assert.equal(progressCount(originalDay,'stored'),storedBefore+1);
bookDayButton(originalDay).click();
assert.equal(ledgerStatus('Fehér'),'stored');
app.moveTrialPallet(-100,100000);assert.equal(get('trialPallet').style.left,'8px');assert.ok(parseFloat(get('trialPallet').style.top)<=360);
// Daily groups retain every cut and open only the selected day's work.
const olderDay='2026-01-12',newerDay='2026-01-13';
const namedCut=(id,day,colour)=>({id,day,colour,stage:'cut',name:'',rows:[cutRow(600,400,12)],events:[]});
app.state.jobs.splice(0,app.state.jobs.length,namedCut('older',olderDay,'Artizán tölgy'),namedCut('newer-1',newerDay,'Bianco'),namedCut('newer-2',newerDay,'Kasmír'));
app.switchRole('cut');
const dayButton=day=>buttons().find(n=>n.id==='cut-toggle-'+day);
const paperHead=()=>controls().find(n=>n.className==='operator-paper-head');
assert.equal(dayButton(newerDay).attrs['aria-expanded'],'true');
assert.equal(dayButton(olderDay).attrs['aria-expanded'],'false');
assert.equal(dayButton(olderDay).attrs['data-ledger-status'],'cut');
assert.deepEqual(dayProgress(dayButton(olderDay)).map(n=>n.textContent),['1 sor levágva']);
assert.match(paperHead().children[0].style.backgroundImage,/bianco\.webp/);
const kasmir=app.state.jobs.find(j=>j.id==='newer-2');
kasmir.rows[0].boards=3;
kasmir.rows.push({...cutRow(200,100,2),group:'offcut',boards:2});
Object.assign(kasmir,{blockId:'block',blockName:'Polcok',cutName:'Felső polc'});
app.state.jobs.push({...namedCut('newer-3',newerDay,'Kasmír'),blockId:'block',blockName:'Polcok',cutName:'Alsó polc'});
app.switchRole('cut');
const cutHeads=controls().filter(n=>n.className==='operator-paper-head').map(n=>n.textContent);
assert.equal(cutHeads.length,3);
assert.match(cutHeads[1],/Kasmír.*Polcok · Felső polc.*3 tábla/);
assert.match(cutHeads[2],/Kasmír.*Polcok · Alsó polc/);
kasmir.rows[1].cut=false;
dayButton(olderDay).click();
assert.equal(dayButton(newerDay).attrs['aria-expanded'],'false');
assert.equal(dayButton(newerDay).attrs['data-ledger-status'],undefined);
assert.deepEqual(dayProgress(dayButton(newerDay)).map(n=>n.textContent),['3 sor levágva']);
assert.match(paperHead().children[0].style.backgroundImage,/artizan-tolgy\.webp/);
kasmir.rows[1].cut=true;
dayButton(olderDay).click();
assert.equal(dayButton(olderDay).attrs['aria-expanded'],'false');
assert.equal(dayButton(newerDay).attrs['data-ledger-status'],'cut');
assert.deepEqual(dayProgress(dayButton(newerDay)).map(n=>n.textContent),['4 sor levágva']);
assert.equal(paperHead(),undefined);
assert.equal(get('trialPallet').hidden,true);

// The notebook uses the same date groups, including planning work not yet dispatched.
const planned=namedCut('planned',olderDay,'Sonoma');
planned.stage='plan';planned.rows[0].cut=false;
app.state.jobs.push(planned);
app.switchRole('plan');
const bookDayButtons = () => buttons().filter(n => n.id?.startsWith('book-toggle-'));
assert.deepEqual(bookDayButtons().slice(-2).map(n=>n.id), ['book-toggle-'+newerDay,'book-toggle-'+olderDay]);
assert.equal(bookDayButton(newerDay).attrs['data-ledger-status'],'cut');
assert.deepEqual(bookProgress(newerDay).map(n=>n.textContent),['4 sor levágva']);
assert.equal(bookDayButton(olderDay).attrs['data-ledger-status'],undefined);
assert.deepEqual(bookProgress(olderDay).map(n=>n.textContent),['1 sor levágva']);
bookDayButtons().at(-1).click();
assert.equal(dateInput().value, olderDay);
assert.equal(bookDayButtons().at(-1).attrs['aria-expanded'], 'true');
showColour('Sonoma');
bookDayButtons().find(n=>n.id==='book-toggle-'+newerDay).click();
assert.equal(bookDayButtons().at(-1).attrs['aria-expanded'], 'false');
showColour('Bianco');
showColour('Kasmír',3);

// Each pallet queue shows two days of work together and completes pallets independently.
const opaque='fc916f37849542d5953df9f73c6c7ff2';
const firstPallet={id:'test-wrap',origin:'pallet',pallet:opaque,name:'Raklap 7',colour:'Bianco',stage:'wrap',day:newerDay,rows:[cutRow(600,400,12)],events:[]};
const secondPallet={...firstPallet,id:'test-wrap-2',pallet:'pallet-8',name:'Raklap 8',day:olderDay,colour:'Vegyes raklap',rows:[
  {...cutRow(300,400,5),sourceColour:'Bianco'},
  {...cutRow(100,400,7),sourceColour:'Bianco',group:'offcut',reject:1},
  {...cutRow(500,400,4),sourceColour:'Kasmír'}
],events:[]};
app.state.jobs.push(firstPallet,secondPallet);
const palletCards=()=>controls().filter(n=>n.className==='operator-paper');
app.switchRole('wrap');
assert.equal(palletCards().length,2);
assert.match(palletCards()[0].textContent,/január 13/);
assert.match(palletCards()[1].textContent,/január 12/);
assert.doesNotMatch(get('main').textContent,/Raklap \d+/);
assert.ok(!get('main').textContent.includes(opaque));
const palletColours=card=>card.querySelector('.pallet-summary').children.map(n=>n.textContent);
assert.deepEqual(palletColours(palletCards()[1]),['Bianco11 db','Kasmír4 db']);
assert.doesNotMatch(palletCards()[1].textContent,/Normál|Leeső|Méret|300 × 400/i);
descendants(palletCards()[1]).find(n=>n.textContent==='✓ Teljes raklap fóliázva').click();
assert.equal(firstPallet.stage,'wrap');
assert.equal(secondPallet.stage,'store');
assert.equal(palletCards().length,1);
clickText('✓ Teljes raklap fóliázva');
app.switchRole('store');
assert.equal(palletCards().length,2);
assert.deepEqual(palletColours(palletCards()[1]),['Bianco11 db','Kasmír4 db']);
descendants(palletCards()[1]).find(n=>n.textContent==='Darabszám módosítása').click();
get('operatorEditList').children.find(n=>n.textContent==='Kasmír · 4 db').click();
key('3');get('numberSave').click();
assert.deepEqual(palletColours(palletCards()[1]),['Bianco11 db','Kasmír3 db']);
descendants(palletCards()[1]).find(n=>n.textContent==='✓ Teljes raklap elpakolva').click();
assert.equal(firstPallet.stage,'store');
assert.equal(secondPallet.stage,'done');
assert.match(palletCards()[0].textContent,/január 13/);

get('history').click();
app.switchRole('cut');
assert.equal(get('activityHistory').hidden,false);
assert.equal(get('main').hidden,true);
assert.equal(get('trialPallet').hidden,true);
get('history').click();
assert.equal(get('activityHistory').hidden,true);
assert.equal(get('main').hidden,false);

context.localStorage.setItem = () => { throw new Error('Storage unavailable'); };
app.persist(); assert.ok(get('saved').textContent.includes('nem elérhető'));
console.log('PASS: 199-board source, colour search/cancel/change/merge, day navigation, separate cutting/pallet allocation, removal, closing, mixed/split pallets, capacity limits, panel collapse/position, wrapping/rejects/putaway, persistence.');
