"""HTML page for the 2D rack and door-front planner."""

from __future__ import annotations

from .routes import RACK_PLANNER_API_ROUTE, RACK_PLANNER_IMPORT_ROUTE


def render_rack_planner() -> bytes:
    """Render the complete interactive rack planner page."""
    page = r'''<!doctype html>
<html lang="hu">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Front polctérképező · Divian-HUB</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--ink:#17211b;--muted:#6e7a72;--line:#d8dfd9;--paper:#f3f5f1;--white:#fff;--lime:#d9ff3f;--danger:#b64737;--shadow:0 18px 50px rgba(25,38,29,.08)}
    *{box-sizing:border-box}[hidden]{display:none!important} body{margin:0;background:var(--paper);color:var(--ink);font-family:Manrope,sans-serif;min-width:320px}
    button,input,select{font:inherit} button{cursor:pointer}.rp-shell{max-width:1800px;margin:auto;padding:0 28px 32px}
    .rp-nav{height:76px;display:flex;align-items:center;gap:20px;border-bottom:1px solid #cfd7d0}.rp-brand{display:flex;align-items:center;gap:11px;color:inherit;text-decoration:none}.rp-brand i{width:29px;height:29px;border-radius:50%;background:var(--lime);border:7px solid var(--ink)}.rp-brand strong{display:block;font:700 17px Space Grotesk}.rp-brand small{display:block;font-size:8px;letter-spacing:.17em;text-transform:uppercase;color:var(--muted)}
    .rp-nav>a:last-child{margin-left:auto;color:#58645d;text-decoration:none;font-size:12px;font-weight:800}.rp-titlebar{display:flex;align-items:end;justify-content:space-between;gap:30px;padding:30px 0 22px}.rp-eyebrow{font-size:10px;letter-spacing:.16em;text-transform:uppercase;font-weight:800;color:#748078}.rp-titlebar h1{font:700 clamp(30px,4vw,55px)/.95 Space Grotesk;margin:8px 0 0;letter-spacing:-.045em}.rp-titlebar h1 em{font-style:normal;color:#829b09}.rp-summary{display:flex;border:1px solid var(--line);background:#fff}.rp-summary span{display:flex;flex-direction:column;padding:11px 17px;border-right:1px solid var(--line);font-size:9px;color:var(--muted)}.rp-summary span:last-child{border:0}.rp-summary b{font:700 20px Space Grotesk;color:var(--ink);margin-bottom:2px}
    .rp-layout{display:grid;grid-template-columns:260px minmax(320px,.88fr) minmax(390px,1.12fr);min-height:calc(100vh - 165px);background:#fff;border:1px solid var(--line);box-shadow:var(--shadow)}
    .rp-pane{min-width:0;border-right:1px solid var(--line);display:flex;flex-direction:column}.rp-pane:last-child{border:0}.rp-pane-head{min-height:76px;padding:18px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;gap:10px;flex-shrink:0}.rp-pane-head span{font-size:9px;text-transform:uppercase;letter-spacing:.15em;color:#7b867f;font-weight:800}.rp-pane-head h2{font:700 19px Space Grotesk;margin:4px 0 0}.rp-count{background:#edf1ec;padding:6px 9px;font-size:10px;font-weight:800}.rp-visual-tools{display:flex;align-items:center;gap:7px}.rp-snap-toggle{border:1px solid #cbd4cc;background:#fff;color:#5d6961;padding:6px 9px;font-size:9px;font-weight:800;white-space:nowrap}.rp-snap-toggle[aria-pressed="true"]{background:var(--ink);border-color:var(--ink);color:#fff}.rp-snap-toggle[aria-pressed="true"]::before{content:"●";color:var(--lime);margin-right:5px}.rp-snap-toggle[aria-pressed="false"]::before{content:"○";margin-right:5px}.rp-snap-gap-wrap{display:flex;align-items:center;border:1px solid #cbd4cc;background:#fff}.rp-snap-gap{width:57px;border:0;background:transparent;color:var(--ink);padding:5px 3px 5px 7px;font-size:9px;font-weight:800}.rp-snap-gap-wrap small{padding-right:7px;font-size:8px;font-weight:800;color:#68736c}.rp-snap-gap-wrap:has(.rp-snap-gap:disabled){opacity:.45}
    .rp-tree{padding:14px;overflow:auto;flex:1}.rp-empty{padding:24px 15px;text-align:center;color:#78847c;font-size:12px;line-height:1.6}.rp-rack{position:relative;border:1px solid var(--line);margin-bottom:10px;background:#fafbf9}.rp-rack.drag-before::before,.rp-rack.drag-after::after{content:"";position:absolute;left:-1px;right:-1px;height:4px;background:var(--lime);z-index:4}.rp-rack.drag-before::before{top:-7px}.rp-rack.drag-after::after{bottom:-7px}.rp-rack-head{display:flex;align-items:center;gap:8px;padding:11px}.rp-rack-head [data-rack]{border:0;background:none;text-align:left;font-weight:800;flex:1;color:var(--ink);padding:0}.rp-drag-handle{color:#859088;cursor:grab;font-size:15px;line-height:1;padding:3px;user-select:none}.rp-drag-handle:active{cursor:grabbing}.rp-rack-head small{color:var(--muted);font-size:9px}.rp-icon{border:0;background:transparent;color:#79847d;padding:4px;font-size:15px}.rp-icon:hover{color:var(--danger)}.rp-shelves{padding:0 8px 8px}.rp-shelf{width:100%;border:0;border-left:3px solid transparent;background:transparent;display:flex;align-items:center;gap:8px;text-align:left;padding:9px 8px;color:#566159}.rp-shelf:hover{background:#f0f3ef}.rp-shelf.active{border-left-color:#8ca50d;background:#edf4d5;color:var(--ink);font-weight:800}.rp-shelf b{font-size:11px;flex:1}.rp-shelf small{font-size:9px}.rp-add{padding:13px;border-top:1px solid var(--line);background:#f8faf7;flex-shrink:0}.rp-add form{display:flex;gap:6px}.rp-add input{width:100%;min-width:0;border:1px solid #ccd5ce;padding:9px 10px;background:#fff;font-size:11px}.rp-add button,.rp-btn{border:0;background:var(--ink);color:#fff;padding:9px 12px;font-size:10px;font-weight:800}.rp-add-shelf{margin-top:7px}.rp-add-shelf[hidden]{display:none}
    .rp-form-wrap{padding:20px;overflow:auto}.rp-selection{background:#18221c;color:white;padding:15px 17px;margin-bottom:18px;border-top:4px solid var(--lime)}.rp-selection small{display:block;color:#a8b3ab;font-size:9px;margin-bottom:5px}.rp-selection strong{font:600 17px Space Grotesk}.rp-form{display:grid;grid-template-columns:1fr 1fr;gap:13px}.rp-form label{display:flex;flex-direction:column;gap:6px;font-size:9px;text-transform:uppercase;letter-spacing:.07em;font-weight:800;color:#6d7971}.rp-form label.full{grid-column:1/-1}.rp-form input,.rp-form select{width:100%;border:1px solid #ccd5ce;padding:10px 11px;background:#fafbf9;color:var(--ink);font-size:12px}.rp-form input:focus,.rp-form select:focus{outline:2px solid #bed523;outline-offset:1px}.rp-form-actions{grid-column:1/-1;display:flex;gap:8px;margin-top:4px}.rp-form-actions .rp-btn{padding:12px 16px}.rp-btn.secondary{background:#e9eddf;color:#26321f}.rp-btn.danger{background:#f6e6e3;color:#9d3a2d;margin-left:auto}.rp-btn:disabled,.rp-form :disabled{opacity:.48;cursor:not-allowed}
    .rp-catalog{border:1px solid #d9e1d3;background:#f6f9ed;margin-bottom:20px}.rp-catalog-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 14px;border-bottom:1px solid #dce4d5}.rp-catalog-head strong{display:block;font:700 13px Space Grotesk}.rp-catalog-head small{display:block;margin-top:3px;color:#718077;font-size:8px}.rp-import-form{display:flex;align-items:center;gap:6px}.rp-file{position:absolute;inline-size:1px;block-size:1px;opacity:0}.rp-file-label{background:#e3ebcb;color:#27321f;padding:8px 10px;font-size:9px;font-weight:800;cursor:pointer}.rp-catalog-grid{display:grid;grid-template-columns:1fr 1fr;padding:13px;gap:10px}.rp-catalog-grid label{display:flex;flex-direction:column;gap:5px;font-size:8px;text-transform:uppercase;letter-spacing:.07em;font-weight:800;color:#6d7971}.rp-catalog-grid label.full{grid-column:1/-1}.rp-catalog-grid select{width:100%;min-width:0;border:1px solid #cbd5c5;padding:9px;background:#fff;color:var(--ink);font-size:10px}.rp-match-note{grid-column:1/-1;font-size:8px;color:#77847b}.rp-form{display:grid;grid-template-columns:1fr 1fr;gap:13px}.rp-form label{display:flex;flex-direction:column;gap:6px;font-size:9px;text-transform:uppercase;letter-spacing:.07em;font-weight:800;color:#6d7971}.rp-form label.full{grid-column:1/-1}.rp-form input,.rp-form select{width:100%;border:1px solid #ccd5ce;padding:10px 11px;background:#fafbf9;color:var(--ink);font-size:12px}.rp-form input:focus,.rp-form select:focus{outline:2px solid #bed523;outline-offset:1px}.rp-form-actions{grid-column:1/-1;display:flex;gap:8px;margin-top:4px}.rp-form-actions .rp-btn{padding:12px 16px}.rp-btn.secondary{background:#e9eddf;color:#26321f}.rp-btn.danger{background:#f6e6e3;color:#9d3a2d;margin-left:auto}.rp-btn:disabled,.rp-form :disabled{opacity:.48;cursor:not-allowed}
    .rp-bulk{border:1px solid #cfd8bf;background:#fbfcf7;margin-bottom:12px}.rp-bulk-head{padding:10px 12px;border-bottom:1px solid #dfe5d7}.rp-bulk-head strong{display:block;font:700 13px Space Grotesk}.rp-bulk-head small{display:block;margin-top:3px;color:#718077;font-size:8px}.rp-bulk-controls{display:grid;grid-template-columns:1.4fr .55fr .55fr auto;gap:7px;align-items:end;padding:10px 12px}.rp-bulk-controls label{display:flex;flex-direction:column;gap:4px;font-size:8px;text-transform:uppercase;font-weight:800;color:#6d7971}.rp-bulk-controls input,.rp-bulk-controls select{width:100%;min-width:0;border:1px solid #cbd5c5;padding:8px;background:#fff;font-size:10px}.rp-bulk-order{display:grid;grid-template-columns:1fr 1fr;gap:3px 8px;padding:0 12px 10px;max-height:132px;overflow:auto}.rp-bulk-order span{font-size:8px;color:#4f5b53;padding:3px 4px;border-left:3px solid transparent}.rp-bulk-order span.selected{background:#edf4d5;border-left-color:#94aa18;color:#1d281f;font-weight:800}.rp-bulk-order span.missing{color:#a2aaa4;text-decoration:line-through}.rp-bulk-note{padding:0 12px 10px;font-size:8px;color:#68756c}.rp-bulk-note.error{color:#a23d31;font-weight:800}
    .rp-front-list{margin-top:25px;border-top:1px solid var(--line)}.rp-front-list-head{display:flex;align-items:center;justify-content:space-between;padding:18px 0 10px}.rp-front-list-head h3{font:700 15px Space Grotesk;margin:0}.rp-front-row{display:grid;grid-template-columns:12px 1fr auto;gap:10px;align-items:center;padding:11px 3px;border-top:1px solid #e7ebe8}.rp-front-row:hover{background:#fafbf9}.rp-swatch{width:12px;height:34px;border:1px solid rgba(0,0,0,.14)}.rp-front-row button{border:0;background:none;text-align:left;padding:0;color:var(--ink)}.rp-front-row strong{display:block;font-size:11px}.rp-front-row small{color:#79847d;font-size:9px}.rp-front-row>small{font-weight:800;color:#59645d}
    .rp-visual{background:#edf0ec}.rp-visual .rp-pane-head{background:#fff}.rp-workspace{flex:1;min-height:600px;padding:25px;display:flex;align-items:center;justify-content:center;overflow:auto;position:relative}.rp-stage-wrap{display:flex;align-items:stretch;gap:14px}.rp-ruler-y{display:flex;flex-direction:column;justify-content:space-between;text-align:right;font-size:8px;color:#77837b;padding-top:17px}.rp-stage-column{display:flex;flex-direction:column;align-items:stretch;gap:8px}.rp-ruler-x{display:flex;justify-content:space-between;font-size:8px;color:#77837b}.rp-stage{position:relative;width:min(44vw,760px);aspect-ratio:2700/1050;background-color:#f8f5ed;border:8px solid #29332c;box-shadow:0 16px 35px rgba(24,34,28,.18),inset 0 0 0 1px #b8afa0;background-image:linear-gradient(rgba(60,72,63,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(60,72,63,.07) 1px,transparent 1px);background-size:calc(100% / 18) calc(100% / 7);touch-action:none;overflow:hidden}.rp-stage::before{content:"2700 × 1050 mm · FEKTETVE";position:absolute;inset:50% auto auto 50%;transform:translate(-50%,-50%);font:700 11px Space Grotesk;letter-spacing:.13em;color:rgba(44,55,47,.16);white-space:nowrap}.rp-front{position:absolute;border:1px solid rgba(0,0,0,.48);box-shadow:0 3px 8px rgba(0,0,0,.18);display:flex;align-items:center;justify-content:center;cursor:grab;user-select:none;overflow:hidden;min-width:2px;min-height:2px}.rp-front:active{cursor:grabbing}.rp-front.selected{outline:3px solid var(--lime);outline-offset:2px;z-index:3}.rp-front.collision{box-shadow:inset 0 0 0 3px #d64a37,0 3px 8px rgba(0,0,0,.18)}.rp-front-label{background:rgba(255,255,255,.82);padding:4px 5px;max-width:92%;text-align:center;font-size:8px;font-weight:800;line-height:1.25;color:#17211b;pointer-events:none}.rp-stage-empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:30px;font-size:11px;line-height:1.6;color:#7a847d}.rp-visual-note{padding:12px 18px;background:#fff;border-top:1px solid var(--line);font-size:9px;color:#728078;display:flex;justify-content:space-between;gap:16px}.rp-toast{position:fixed;right:24px;bottom:24px;background:#18221c;color:white;padding:13px 17px;font-size:11px;font-weight:700;box-shadow:var(--shadow);z-index:20;transform:translateY(20px);opacity:0;pointer-events:none;transition:.2s}.rp-toast.show{transform:none;opacity:1}.rp-toast.error{background:#a53c2f}
    @media(max-width:1150px){.rp-layout{grid-template-columns:230px 1fr}.rp-visual{grid-column:1/-1;border-top:1px solid var(--line)}.rp-stage{width:min(82vw,760px)}}
    @media(max-width:720px){.rp-shell{padding:0 10px 20px}.rp-titlebar{align-items:flex-start;flex-direction:column}.rp-layout{display:block}.rp-pane{border-right:0;border-bottom:1px solid var(--line)}.rp-tree{max-height:360px}.rp-workspace{min-height:430px;padding:18px 8px}.rp-stage{width:min(78vw,560px)}.rp-summary{width:100%}.rp-summary span{flex:1}.rp-form{grid-template-columns:1fr}.rp-form label.full,.rp-form-actions{grid-column:1}}
    .rp-workspace{overflow-x:hidden;overflow-y:auto}.rp-stage-wrap{width:100%;max-width:800px}.rp-stage-column{flex:1;min-width:0}.rp-stage{width:100%}
    @media(min-width:1151px){html,body{height:100%;overflow:hidden}.rp-shell{height:100vh;display:flex;flex-direction:column;padding-bottom:14px}.rp-nav{height:56px;min-height:56px}.rp-titlebar{padding:12px 0}.rp-titlebar h1{font-size:36px}.rp-layout{flex:1;height:auto;min-height:0}.rp-pane,.rp-tree,.rp-form-wrap,.rp-workspace{min-height:0}.rp-pane-head{min-height:60px;padding:12px 16px}.rp-form-wrap{padding:12px}.rp-selection{padding:9px 12px;margin-bottom:9px}.rp-selection strong{font-size:14px}.rp-catalog{margin-bottom:9px}.rp-catalog-head{padding:7px 10px}.rp-catalog-grid{grid-template-columns:.7fr .8fr 1.5fr;padding:7px 9px;gap:6px}.rp-catalog-grid label.full{grid-column:auto}.rp-catalog-grid select{padding:6px 7px}.rp-match-note{grid-column:1/-1}.rp-form{gap:7px 10px}.rp-form label{gap:3px}.rp-form input,.rp-form select{padding:7px 9px}.rp-form-actions{margin-top:0}.rp-form-actions .rp-btn{padding:9px 11px}.rp-front-list{margin-top:8px}.rp-front-list-head{padding:9px 0 6px}.rp-front-row{padding:7px 3px}}
  </style>
</head>
<body>
  <div class="rp-shell">
    <header class="rp-nav"><a class="rp-brand" href="/"><i></i><span><strong>Divian-HUB</strong><small>Frontlogisztika</small></span></a><a href="/#modules">Modulok</a></header>
    <section class="rp-titlebar"><div><div class="rp-eyebrow">Raktári elrendezés · 2D</div><h1>Front <em>polctérképező</em></h1></div><div class="rp-summary"><span><b id="rackTotal">0</b>állvány</span><span><b id="shelfTotal">0</b>polc</span><span><b id="frontTotal">0</b>front</span></div></section>
    <main class="rp-layout" id="rackPlanner">
      <aside class="rp-pane">
        <header class="rp-pane-head"><div><span>01 · Helyek</span><h2>Állványok és polcok</h2></div><b class="rp-count" id="treeCount">0</b></header>
        <div class="rp-tree" id="rackTree"></div>
        <div class="rp-add">
          <form id="rackForm"><input id="rackName" maxlength="80" placeholder="Új állvány neve" aria-label="Új állvány neve" required><button type="submit">+ Állvány</button></form>
          <form id="shelfForm" class="rp-add-shelf" hidden><input id="shelfName" maxlength="80" placeholder="Új polc neve" aria-label="Új polc neve" required><button type="submit">+ Polc</button></form>
        </div>
      </aside>
      <section class="rp-pane">
        <header class="rp-pane-head"><div><span>02 · Frontadatok</span><h2>Front felvétele</h2></div><b class="rp-count" id="formMode">Új</b></header>
        <div class="rp-form-wrap">
          <div class="rp-selection"><small>Kiválasztott polc</small><strong id="selectionName">Válassz polcot bal oldalt</strong></div>
          <section class="rp-catalog">
            <div class="rp-catalog-head"><div><strong>Raktárkészlet-katalógus</strong><small id="catalogStatus">Még nincs importált Excel</small></div><form class="rp-import-form" id="catalogImportForm"><input class="rp-file" id="catalogFile" name="catalog_file" type="file" accept=".xlsx" required><label class="rp-file-label" for="catalogFile">Excel kiválasztása</label><button class="rp-btn" type="submit">Import</button></form></div>
            <div class="rp-catalog-grid">
              <label>Méret<select id="catalogSize"><option value="">Minden méret</option></select></label>
              <label>Szín<select id="catalogColor"><option value="">Minden szín</option></select></label>
              <label class="full">Illeszkedő tétel<select id="catalogItem" disabled><option value="">Válassz előbb attribútumot</option></select></label>
              <div class="rp-match-note" id="catalogMatchNote">Az attribútumok leszűkítik a cikktörzset.</div>
            </div>
          </section>
          <section class="rp-bulk">
            <div class="rp-bulk-head"><strong>Gyors polcfeltöltés színsorrendből</strong><small>Válassz méretet, majd add meg a fix sorrend első és utolsó sorszámát.</small></div>
            <form id="bulkFillForm" class="rp-bulk-controls">
              <label>Méret<select id="bulkSize" required><option value="">Válassz méretet</option></select></label>
              <label>Ettől<input id="bulkFrom" type="number" min="1" max="18" value="1" required></label>
              <label>Eddig<input id="bulkTo" type="number" min="1" max="18" value="7" required></label>
              <button class="rp-btn" id="bulkFillButton" type="submit" disabled>Polcra tesz</button>
            </form>
            <div class="rp-bulk-order" id="bulkColorOrder"></div>
            <div class="rp-bulk-note" id="bulkFillNote">A sorrend 18 rögzített színváltozatból áll.</div>
          </section>
          <form class="rp-form" id="frontForm">
            <input type="hidden" id="frontId">
            <input type="hidden" id="frontRotation" value="0">
            <label>Cikkszám<input id="frontSku" maxlength="100" placeholder="Automatikusan kitölthető"></label>
            <label>Megnevezés<input id="frontName" maxlength="180" placeholder="Pl. Fóliás front Antónia"></label>
            <label>Szélesség (mm)<input id="frontWidth" type="number" min="1" max="2700" value="293" required></label>
            <label>Magasság (mm)<input id="frontHeight" type="number" min="1" max="1050" value="597" required></label>
            <label>Pozíció X (mm)<input id="frontX" type="number" min="0" max="2700" value="0" required></label>
            <label>Pozíció Y (mm)<input id="frontY" type="number" min="0" max="1050" value="0" required></label>
            <label class="full">Szín<select id="frontColor"><option>Matt fehér</option><option>Matt grafit</option><option>Matt szürke</option><option>Matt bézs</option><option>Matt cappuccino</option><option>Matt provance</option></select></label>
            <label>Biztonsági készlet (db)<input id="safetyStock" type="number" min="0" max="100000" value="0" required></label>
            <label>Tárolható mennyiség (db)<input id="storageCapacity" type="number" min="0" max="100000" value="0" required></label>
            <div class="rp-form-actions"><button class="rp-btn secondary" id="rotateFront" type="button" disabled>↻ Forgatás · 0°</button><button class="rp-btn" id="saveFront" type="submit" disabled>Front mentése</button><button class="rp-btn secondary" id="cancelEdit" type="button" hidden>Mégse</button><button class="rp-btn danger" id="deleteFront" type="button" title="Kijelölt front törlése (Delete)" hidden>Törlés</button></div>
          </form>
          <div class="rp-front-list"><div class="rp-front-list-head"><h3>A polcon lévő frontok</h3><span class="rp-count" id="frontCount">0 db</span></div><div id="frontList"></div></div>
        </div>
      </section>
      <section class="rp-pane rp-visual">
        <header class="rp-pane-head"><div><span>03 · Arányhelyes nézet</span><h2 id="visualTitle">Polcnézet</h2></div><div class="rp-visual-tools"><button class="rp-snap-toggle" id="snapToggle" type="button" aria-pressed="true">Snap · BE</button><label class="rp-snap-gap-wrap" title="A frontok közötti snap távolság"><input class="rp-snap-gap" id="snapGap" type="number" min="0" max="1000" step="1" value="20" aria-label="Snap hézag milliméterben"><small>mm</small></label><b class="rp-count">1050 × 2700 mm · fektetve</b></div></header>
        <div class="rp-workspace" id="visualWorkspace"><div class="rp-stage-wrap"><div class="rp-ruler-y"><span>0</span><span>525</span><span>1050 mm</span></div><div class="rp-stage-column"><div class="rp-ruler-x"><span>0</span><span>900</span><span>1800</span><span>2700 mm</span></div><div class="rp-stage" id="shelfStage"><div class="rp-stage-empty" id="stageEmpty">Válassz ki egy polcot, majd vegyél fel frontokat.</div></div></div></div></div>
        <footer class="rp-visual-note"><span>A frontokat fogd meg és húzd a kívánt helyre. Törlés: Delete.</span><span id="positionReadout">x: — · y: —</span></footer>
      </section>
    </main>
  </div>
  <div class="rp-toast" id="toast" role="status"></div>
  <script>
  (() => {
    const API = '__API__';
    const IMPORT_API = '__IMPORT_API__';
    const COLORS = {'Matt fehér':'#ecebe6','Matt grafit':'#45494b','Matt szürke':'#929798','Matt bézs':'#c8b9a2','Matt cappuccino':'#a88c72','Matt provance':'#93a794','Dune Beige':'#c7b79f','Pure White':'#f3f2ec','Cedar Green':'#708678','Mist Grey':'#a5aaa7','Palo Santo Beige':'#b9a78e','Mf. Antracit':'#3e4345','Artizán tölgy':'#a77843','Mf. Krém':'#e4d6b8','Mf. Latte':'#b89473','Mf. Fehér':'#ecebe5','Wotan tölgy':'#8e6037','Rusztikus fehér':'#ddd8c8','Sonoma':'#b48756','Beige':'#c8b79e','Matt Antracit':'#373c3e'};
    const COLOR_ORDER = [
      ['Antónia','Mf. Antracit'],['Antónia','Artizán tölgy fóliás'],['Antónia','Mf. beige'],['Antónia','Mf. capuccino'],['Antónia','SM.fehér fóliás'],['Antónia','Mf. fehér'],['Antónia','SM.grafit fóliás'],['Antónia','SM.kasmír fóliás'],['Antónia','SM.provance fóliás'],
      ['Laura','SM.beige fóliás'],['Laura','SM.fehér fóliás'],['Laura','SM.grafit fóliás'],['Laura','SM.kasmír fóliás'],['Laura','SM.provance fóliás'],
      ['Zille','SM.beige fóliás'],['Zille','Rusztikus fehér fóliás'],['Zille','Sonoma tölgy fóliás'],['Zille','Wotan tölgy fóliás']
    ];
    const $ = id => document.getElementById(id);
    const normalizeSnapGap = value => Math.max(0,Math.min(1000,Math.round(Number(value)||0)));
    const savedSnapGap = localStorage.getItem('rackPlannerSnapGap');
    const fallbackSnapGap = savedSnapGap===null ? 20 : normalizeSnapGap(savedSnapGap);
    let state = {racks:[]}, catalog = {source_name:'',imported_at:'',items:[]}, selectedRackId = '', selectedShelfId = '', selectedFrontId = '', draggedRackId = '', snapEnabled = localStorage.getItem('rackPlannerSnap') !== 'off', snapGap = fallbackSnapGap;
    const esc = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
    const currentRack = () => state.racks.find(r => r.id === selectedRackId) || null;
    const allShelves = () => state.racks.flatMap(r => r.shelves || []);
    const currentShelf = () => allShelves().find(s => s.id === selectedShelfId) || null;
    const shelfSnapGap = shelf => shelf && shelf.snap_gap_mm !== undefined && shelf.snap_gap_mm !== null ? normalizeSnapGap(shelf.snap_gap_mm) : null;
    const syncSnapGap = () => {const value=shelfSnapGap(currentShelf());snapGap=value===null?fallbackSnapGap:value};
    const currentFront = () => (currentShelf()?.fronts || []).find(f => f.id === selectedFrontId) || null;
    const rotationOf = front => Number(front?.rotation||0)===90?90:0;
    const placedWidth = front => rotationOf(front)===90?Number(front.height_mm):Number(front.width_mm);
    const placedHeight = front => rotationOf(front)===90?Number(front.width_mm):Number(front.height_mm);
    const familyOf = front => {const sku=`_${String(front?.sku||'').toUpperCase().replace(/^_+|_+$/g,'')}_`,name=String(front?.name||'').toLocaleLowerCase('hu');if(name.includes('antónia')||sku.includes('_ANT_'))return'Antónia';if(name.includes('laura')||sku.includes('_LU_'))return'Laura';if(name.includes('zille')||sku.includes('_ZI_'))return'Zille';return front?.family||''};

    function toast(message, error=false){const el=$('toast');el.textContent=message;el.className='rp-toast show'+(error?' error':'');clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.className='rp-toast',2600)}
    async function api(payload=null){
      const options = payload ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)} : {};
      const response = await fetch(API, options); const data = await response.json();
      if(!response.ok || !data.ok) throw new Error(data.error || 'A mentés nem sikerült.');
      if(data.state)state=data.state;if(data.catalog)catalog=data.catalog;normalizeSelection();render();return data;
    }
    function normalizeSelection(){
      if(selectedRackId && !currentRack()) selectedRackId='';
      if(selectedShelfId && !currentShelf()) selectedShelfId='';
      if(selectedFrontId && !currentFront()) selectedFrontId='';
      if(!selectedRackId && state.racks.length) selectedRackId=state.racks[0].id;
      const rack=currentRack(); if(!selectedShelfId && rack?.shelves?.length) selectedShelfId=rack.shelves[0].id;
      syncSnapGap();
    }
    async function act(payload, message){try{await api(payload);if(message)toast(message)}catch(error){toast(error.message,true)}}

    function colorFor(name){
      if(COLORS[name])return COLORS[name];const value=String(name||'').toLocaleLowerCase('hu');
      const palette=[[['antracit','graphite','grafit'],'#414648'],[['pure white','fehér','white'],'#eeede7'],[['cedar','green','zöld','provance'],'#74897a'],[['mist','grey','gray','szürke'],'#a2a8a5'],[['beige','bézs','dune','palo santo'],'#c5b49b'],[['krém','cream'],'#e4d6b8'],[['latte','cappuccino'],'#b38f70'],[['tölgy','oak','wotan','sonoma','artizán'],'#a17243']];
      return palette.find(([words])=>words.some(word=>value.includes(word)))?.[1]||'#9aa0a0'
    }
    function optionList(values,emptyLabel){return `<option value="">${emptyLabel}</option>`+values.map(value=>`<option value="${esc(value)}">${esc(value)}</option>`).join('')}
    function renderColorOptions(){
      const current=$('frontColor').value;const values=[...new Set([...Object.keys(COLORS),...(catalog.items||[]).map(item=>item.color),current].filter(Boolean))].sort((a,b)=>a.localeCompare(b,'hu'));
      $('frontColor').innerHTML=values.map(value=>`<option value="${esc(value)}">${esc(value)}</option>`).join('');if(values.includes(current))$('frontColor').value=current;
    }
    function applyCatalogItem(item,showMessage=true){
      if(!item)return;$('frontSku').value=item.sku;$('frontName').value=item.description;$('frontWidth').value=item.width_mm;$('frontHeight').value=item.height_mm;renderColorOptions();$('frontColor').value=item.color;$('safetyStock').value=item.safety_stock;$('storageCapacity').value=item.storage_capacity;if(selectedFrontId)renderStage(previewFrontFromForm());if(showMessage)toast('A tétel adatai kitöltve.');
    }
    function renderCatalogFilters(){
      const items=catalog.items||[],sizeEl=$('catalogSize'),colorEl=$('catalogColor'),itemEl=$('catalogItem');let size=sizeEl.value,color=colorEl.value,itemId=itemEl.value;
      let sizes=[...new Set(items.filter(item=>!color||item.color===color).map(item=>item.size))].sort((a,b)=>parseInt(a)-parseInt(b)||a.localeCompare(b,'hu'));if(size&&!sizes.includes(size))size='';
      let colors=[...new Set(items.filter(item=>!size||item.size===size).map(item=>item.color))].sort((a,b)=>a.localeCompare(b,'hu'));if(color&&!colors.includes(color))color='';
      sizeEl.innerHTML=optionList(sizes,'Minden méret');sizeEl.value=size;colorEl.innerHTML=optionList(colors,'Minden szín');colorEl.value=color;
      const matches=items.filter(item=>(!size||item.size===size)&&(!color||item.color===color));const active=!!(size||color);itemEl.disabled=!active;itemEl.innerHTML=`<option value="">${active?'Válassz a találatok közül':'Válassz előbb attribútumot'}</option>`+(active?matches.map(item=>`<option value="${esc(item.id)}">${esc(item.sku)} — ${esc(item.description)}</option>`).join(''):'');if(matches.some(item=>item.id===itemId))itemEl.value=itemId;
      const autoSelect=!!(size&&color)&&matches.length===1;$('catalogStatus').textContent=items.length?`${items.length} tétel · ${catalog.source_name}`:'Még nincs importált Excel';$('catalogMatchNote').textContent=active?`${matches.length} illeszkedő tétel${autoSelect?' · automatikusan kiválasztva':''}`:'Az attribútumok leszűkítik a cikktörzset.';renderColorOptions();if(autoSelect){itemEl.value=matches[0].id;applyCatalogItem(matches[0],false)}
    }
    function standardCatalogItem(size,family,color){return (catalog.items||[]).find(item=>item.size===size&&familyOf(item)===family&&item.color===color&&String(item.description||'').startsWith('Fóliás fr.'))||null}
    function bulkRange(){const start=Math.max(1,Math.min(COLOR_ORDER.length,Math.round(Number($('bulkFrom').value)||1))),end=Math.max(1,Math.min(COLOR_ORDER.length,Math.round(Number($('bulkTo').value)||1)));return{start,end}}
    function renderBulkFiller(){
      const sizeEl=$('bulkSize'),previous=sizeEl.value,sizes=[...new Set((catalog.items||[]).filter(item=>String(item.description||'').startsWith('Fóliás fr.')&&COLOR_ORDER.some(([family,color])=>familyOf(item)===family&&item.color===color)).map(item=>item.size))].sort((a,b)=>parseInt(a)-parseInt(b)||a.localeCompare(b,'hu'));
      sizeEl.innerHTML=optionList(sizes,'Válassz méretet');if(sizes.includes(previous))sizeEl.value=previous;const size=sizeEl.value,{start,end}=bulkRange();$('bulkFrom').value=start;$('bulkTo').value=end;
      const slots=COLOR_ORDER.map(([family,color])=>({family,color,item:standardCatalogItem(size,family,color)}));$('bulkColorOrder').innerHTML=slots.map((slot,index)=>`<span class="${index+1>=start&&index+1<=end?'selected ':''}${size&&!slot.item?'missing':''}" title="${size&&!slot.item?'Ehhez a mérethez nincs cikktétel':''}">${index+1}. ${esc(slot.family)} · ${esc(slot.color)}</span>`).join('');
      const selected=start<=end?slots.slice(start-1,end):[],missing=selected.filter(slot=>!slot.item),width=selected.reduce((sum,slot)=>sum+Number(slot.item?.width_mm||0),0)+Math.max(0,selected.length-1)*snapGap,existing=currentShelf()?.fronts||[],used=existing.length?Math.max(...existing.map(front=>Number(front.x_mm||0)+placedWidth(front)))+snapGap:0,fits=!!size&&start<=end&&!missing.length&&used+width<=2700;
      $('bulkFillButton').disabled=!selectedShelfId||!fits;const note=$('bulkFillNote');note.className='rp-bulk-note'+(size&&(!fits||missing.length)?' error':'');note.textContent=!size?'Válassz méretet.':start>end?'Az első sorszám nem lehet nagyobb az utolsónál.':missing.length?`A tartományból ${missing.map(slot=>`${slot.family} · ${slot.color}`).join(', ')} nem található ebben a méretben.`:!fits?`A ${selected.length} front nem fér el: ${used+width} / 2700 mm.`:`${selected.length} front · ${width} mm · elfér a polcon (${used+width} / 2700 mm).`;
    }

    function renderTree(){
      $('rackTree').innerHTML = state.racks.length ? state.racks.map(rack => `<article class="rp-rack" data-rack-card="${rack.id}"><div class="rp-rack-head"><span class="rp-drag-handle" draggable="true" data-drag-rack="${rack.id}" title="Állvány áthelyezése">⋮⋮</span><button type="button" data-rack="${rack.id}">${esc(rack.name)}<small> · ${(rack.shelves||[]).length} polc</small></button><button class="rp-icon" type="button" data-rename-rack="${rack.id}" title="Átnevezés">✎</button><button class="rp-icon" type="button" data-delete-rack="${rack.id}" title="Törlés">×</button></div><div class="rp-shelves">${(rack.shelves||[]).map(shelf=>`<button class="rp-shelf ${shelf.id===selectedShelfId?'active':''}" type="button" data-shelf="${shelf.id}" data-rack-parent="${rack.id}"><b>${esc(shelf.name)}</b><small>${(shelf.fronts||[]).length} db · snap ${shelfSnapGap(shelf)===null?'—':shelfSnapGap(shelf)+' mm'}</small><span class="rp-icon" data-rename-shelf="${shelf.id}" title="Átnevezés">✎</span><span class="rp-icon" data-delete-shelf="${shelf.id}" title="Törlés">×</span></button>`).join('')}</div></article>`).join('') : '<div class="rp-empty"><strong>Még nincs állvány.</strong><br>Adj nevet az első állványnak az alsó mezőben.</div>';
      $('shelfForm').hidden=!currentRack(); $('treeCount').textContent=allShelves().length;
    }
    function rectsOverlap(a,b){return a.id!==b.id && a.x_mm < b.x_mm+placedWidth(b) && a.x_mm+placedWidth(a) > b.x_mm && a.y_mm < b.y_mm+placedHeight(b) && a.y_mm+placedHeight(a) > b.y_mm}
    function rangesTouch(startA,sizeA,startB,sizeB,tolerance=12){return startA<startB+sizeB+tolerance&&startA+sizeA>startB-tolerance}
    function snapPosition(front,x,y,fronts){
      if(!snapEnabled)return{x,y};const threshold=24,width=placedWidth(front),height=placedHeight(front);let bestX={value:x,distance:threshold+1},bestY={value:y,distance:threshold+1};
      (fronts||[]).filter(other=>other.id!==front.id).forEach(other=>{const otherWidth=placedWidth(other),otherHeight=placedHeight(other);
        if(rangesTouch(y,height,other.y_mm,otherHeight)){[other.x_mm-width-snapGap,other.x_mm+otherWidth+snapGap].forEach(value=>{const distance=Math.abs(x-value);if(distance<bestX.distance)bestX={value,distance}})}
        if(rangesTouch(x,width,other.x_mm,otherWidth)){[other.y_mm-height-snapGap,other.y_mm+otherHeight+snapGap].forEach(value=>{const distance=Math.abs(y-value);if(distance<bestY.distance)bestY={value,distance}})}
      });
      return{x:Math.max(0,Math.min(2700-width,bestX.distance<=threshold?bestX.value:x)),y:Math.max(0,Math.min(1050-height,bestY.distance<=threshold?bestY.value:y))}
    }
    function previewFrontFromForm(){
      const original=currentFront();if(!original)return null;const draft={...original,sku:$('frontSku').value,name:$('frontName').value,width_mm:Math.max(1,Number($('frontWidth').value)||original.width_mm),height_mm:Math.max(1,Number($('frontHeight').value)||original.height_mm),rotation:Number($('frontRotation').value)===90?90:0,color:$('frontColor').value,color_hex:colorFor($('frontColor').value),x_mm:Math.max(0,Number($('frontX').value)||0),y_mm:Math.max(0,Number($('frontY').value)||0)};draft.family=familyOf(draft);draft.x_mm=Math.min(draft.x_mm,Math.max(0,2700-placedWidth(draft)));draft.y_mm=Math.min(draft.y_mm,Math.max(0,1050-placedHeight(draft)));return draft
    }
    function renderStage(previewFront=null){
      const shelf=currentShelf(), stage=$('shelfStage'); stage.querySelectorAll('.rp-front').forEach(el=>el.remove());
      $('stageEmpty').hidden=!!shelf; $('visualTitle').textContent=shelf?shelf.name:'Polcnézet';
      if(!shelf){$('positionReadout').textContent='x: — · y: —';return}
      const fronts=(shelf.fronts||[]).map(front=>previewFront&&front.id===previewFront.id?previewFront:front); $('stageEmpty').hidden=fronts.length>0; if(!fronts.length)$('stageEmpty').textContent='Ez a polc még üres. Vegyél fel egy frontot a középső űrlapon.';
      fronts.forEach(front=>{const el=document.createElement('div');const collision=fronts.some(other=>rectsOverlap(front,other)),rotation=rotationOf(front),family=familyOf(front);el.className='rp-front'+(front.id===selectedFrontId?' selected':'')+(collision?' collision':'');el.dataset.frontId=front.id;el.style.left=(front.x_mm/2700*100)+'%';el.style.top=(front.y_mm/1050*100)+'%';el.style.width=(placedWidth(front)/2700*100)+'%';el.style.height=(placedHeight(front)/1050*100)+'%';el.style.backgroundColor=front.color_hex||colorFor(front.color);el.title=`${front.name}\n${family?family+' · ':''}${front.width_mm} × ${front.height_mm} mm · ${rotation}°\nx: ${front.x_mm}, y: ${front.y_mm}`;el.innerHTML=`<span class="rp-front-label">${esc(front.width_mm)} × ${esc(front.height_mm)}${family?`<br>${esc(family)}`:''}<br>${rotation?rotation+'° · ':''}${esc(front.color)}</span>`;stage.appendChild(el)});
    }
    function renderForm(){
      const shelf=currentShelf(), front=currentFront(); $('selectionName').textContent=shelf?`${currentRack()?.name || ''} / ${shelf.name}`:'Válassz polcot bal oldalt';$('saveFront').disabled=!shelf;$('rotateFront').disabled=!shelf;$('frontCount').textContent=`${shelf?.fronts?.length||0} db`;
      $('formMode').textContent=front?'Szerkesztés':'Új';$('cancelEdit').hidden=!front;$('deleteFront').hidden=!front;
      $('frontList').innerHTML=shelf?.fronts?.length?shelf.fronts.map(f=>`<div class="rp-front-row"><i class="rp-swatch" style="background:${esc(f.color_hex||colorFor(f.color))}"></i><button type="button" data-edit-front="${f.id}"><strong>${esc(f.sku||f.name)}</strong><small>${esc(f.sku?f.name:'')} ${f.width_mm} × ${f.height_mm} mm · ${rotationOf(f)}° · ${esc(f.color)}</small></button><small>${f.safety_stock} / ${f.storage_capacity} db</small></div>`).join(''):'<div class="rp-empty">Nincs még front ezen a polcon.</div>';
      if(front){$('frontId').value=front.id;$('frontSku').value=front.sku||'';$('frontName').value=front.name;$('frontWidth').value=front.width_mm;$('frontHeight').value=front.height_mm;$('frontX').value=front.x_mm;$('frontY').value=front.y_mm;$('frontRotation').value=rotationOf(front);$('rotateFront').textContent=`↻ Forgatás · ${rotationOf(front)}°`;$('frontColor').value=front.color;$('safetyStock').value=front.safety_stock;$('storageCapacity').value=front.storage_capacity;$('positionReadout').textContent=`x: ${front.x_mm} mm · y: ${front.y_mm} mm · ${rotationOf(front)}°`}
      else{$('frontId').value='';$('positionReadout').textContent='x: — · y: —'}
    }
    function render(){
      renderTree();renderCatalogFilters();renderForm();renderStage();renderBulkFiller();$('rackTotal').textContent=state.racks.length;$('shelfTotal').textContent=allShelves().length;$('frontTotal').textContent=allShelves().reduce((n,s)=>n+(s.fronts||[]).length,0);$('snapToggle').setAttribute('aria-pressed',String(snapEnabled));$('snapToggle').textContent=`Snap · ${snapEnabled?'BE':'KI'}`;$('snapGap').value=shelfSnapGap(currentShelf())===null?'':String(snapGap);$('snapGap').placeholder='—';$('snapGap').disabled=!snapEnabled||!selectedShelfId;
    }
    function clearFrontForm(){selectedFrontId='';$('frontForm').reset();$('frontSku').value='';$('frontWidth').value=293;$('frontHeight').value=597;$('frontX').value=0;$('frontY').value=0;$('frontRotation').value=0;$('rotateFront').textContent='↻ Forgatás · 0°';$('safetyStock').value=0;$('storageCapacity').value=0;$('catalogItem').value='';renderForm();renderStage()}
    function deleteSelectedFront(){if(!selectedFrontId||!selectedShelfId)return;const frontId=selectedFrontId,shelfId=selectedShelfId;act({action:'delete_front',shelf_id:shelfId,front_id:frontId},'Front törölve.').then(clearFrontForm)}

    $('rackForm').addEventListener('submit',async e=>{e.preventDefault();const name=$('rackName').value.trim();if(!name)return;await act({action:'create_rack',name},'Állvány létrehozva.');$('rackName').value=''});
    $('shelfForm').addEventListener('submit',async e=>{e.preventDefault();const name=$('shelfName').value.trim();if(!name||!selectedRackId)return;await act({action:'create_shelf',rack_id:selectedRackId,name},'Polc létrehozva.');$('shelfName').value=''});
    $('rackTree').addEventListener('click',e=>{
      const shelfButton=e.target.closest('[data-shelf]');
      if(e.target.closest('[data-delete-shelf]')){e.stopPropagation();const id=e.target.closest('[data-delete-shelf]').dataset.deleteShelf;if(confirm('Törlöd a polcot és a rajta lévő frontokat?'))act({action:'delete_shelf',shelf_id:id},'Polc törölve.');return}
      if(e.target.closest('[data-rename-shelf]')){e.stopPropagation();const id=e.target.closest('[data-rename-shelf]').dataset.renameShelf;const shelf=allShelves().find(s=>s.id===id);const name=prompt('Polc új neve:',shelf?.name||'');if(name)act({action:'rename_shelf',shelf_id:id,name},'Polc átnevezve.');return}
      if(e.target.closest('[data-delete-rack]')){const id=e.target.closest('[data-delete-rack]').dataset.deleteRack;if(confirm('Törlöd az állványt, minden polcával és frontjával együtt?'))act({action:'delete_rack',rack_id:id},'Állvány törölve.');return}
      if(e.target.closest('[data-rename-rack]')){const id=e.target.closest('[data-rename-rack]').dataset.renameRack;const rack=state.racks.find(r=>r.id===id);const name=prompt('Állvány új neve:',rack?.name||'');if(name)act({action:'rename_rack',rack_id:id,name},'Állvány átnevezve.');return}
      if(shelfButton){selectedRackId=shelfButton.dataset.rackParent;selectedShelfId=shelfButton.dataset.shelf;syncSnapGap();clearFrontForm();render();return}
      const rackButton=e.target.closest('[data-rack]');if(rackButton){selectedRackId=rackButton.dataset.rack;selectedShelfId=currentRack()?.shelves?.[0]?.id||'';syncSnapGap();clearFrontForm();render()}
    });
    function clearRackDropMarkers(){$('rackTree').querySelectorAll('.drag-before,.drag-after').forEach(card=>card.classList.remove('drag-before','drag-after'))}
    $('rackTree').addEventListener('dragstart',event=>{const handle=event.target.closest('[data-drag-rack]');if(!handle)return;draggedRackId=handle.dataset.dragRack;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',draggedRackId)});
    $('rackTree').addEventListener('dragover',event=>{const card=event.target.closest('[data-rack-card]');if(!card||card.dataset.rackCard===draggedRackId)return;event.preventDefault();clearRackDropMarkers();const rect=card.getBoundingClientRect();card.classList.add(event.clientY<rect.top+rect.height/2?'drag-before':'drag-after')});
    $('rackTree').addEventListener('drop',event=>{const card=event.target.closest('[data-rack-card]');if(!card||!draggedRackId||card.dataset.rackCard===draggedRackId)return;event.preventDefault();const placement=card.classList.contains('drag-after')?'after':'before',rackId=draggedRackId;clearRackDropMarkers();draggedRackId='';act({action:'reorder_rack',rack_id:rackId,target_rack_id:card.dataset.rackCard,placement},'Állványsorrend mentve.')});
    $('rackTree').addEventListener('dragend',()=>{draggedRackId='';clearRackDropMarkers()});
    $('frontForm').addEventListener('submit',async e=>{e.preventDefault();if(!selectedShelfId)return;const payload={action:selectedFrontId?'update_front':'create_front',auto_place:!selectedFrontId,snap_gap_mm:snapGap,shelf_id:selectedShelfId,front_id:selectedFrontId,catalog_item_id:$('catalogItem').value,sku:$('frontSku').value,name:$('frontName').value,width_mm:$('frontWidth').value,height_mm:$('frontHeight').value,x_mm:$('frontX').value,y_mm:$('frontY').value,rotation:$('frontRotation').value,color:$('frontColor').value,color_hex:colorFor($('frontColor').value),safety_stock:$('safetyStock').value,storage_capacity:$('storageCapacity').value};await act(payload,selectedFrontId?'Front frissítve.':'Front felvéve.');clearFrontForm()});
    $('bulkFillForm').addEventListener('submit',async event=>{event.preventDefault();if(!selectedShelfId)return;const size=$('bulkSize').value,{start,end}=bulkRange(),slots=COLOR_ORDER.slice(start-1,end).map(([family,color])=>standardCatalogItem(size,family,color));if(!size||start>end||slots.some(item=>!item)){renderBulkFiller();return}const fronts=slots.map(item=>({catalog_item_id:item.id,sku:item.sku,name:item.description,width_mm:item.width_mm,height_mm:item.height_mm,x_mm:0,y_mm:0,rotation:0,color:item.color,color_hex:colorFor(item.color),safety_stock:item.safety_stock,storage_capacity:item.storage_capacity}));await act({action:'create_front_range',shelf_id:selectedShelfId,snap_gap_mm:snapGap,fronts},`${start}–${end}. színváltozat a polcra került.`)});
    $('bulkSize').addEventListener('change',renderBulkFiller);$('bulkFrom').addEventListener('input',renderBulkFiller);$('bulkTo').addEventListener('input',renderBulkFiller);
    $('frontForm').addEventListener('input',()=>{if(selectedFrontId)renderStage(previewFrontFromForm())});
    $('frontForm').addEventListener('change',()=>{if(selectedFrontId)renderStage(previewFrontFromForm())});
    $('catalogSize').addEventListener('change',()=>{$('catalogItem').value='';renderCatalogFilters()});
    $('catalogColor').addEventListener('change',()=>{$('catalogItem').value='';renderCatalogFilters()});
    $('catalogItem').addEventListener('change',()=>{const item=(catalog.items||[]).find(candidate=>candidate.id===$('catalogItem').value);applyCatalogItem(item)});
    $('catalogFile').addEventListener('change',()=>{const file=$('catalogFile').files[0];if(file)$('catalogStatus').textContent=file.name});
    $('catalogImportForm').addEventListener('submit',async e=>{e.preventDefault();const file=$('catalogFile').files[0];if(!file)return;const body=new FormData();body.append('catalog_file',file);try{const response=await fetch(IMPORT_API,{method:'POST',body});const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||'Az importálás nem sikerült.');catalog=data.catalog;if(data.state)state=data.state;normalizeSelection();render();toast(`${catalog.items.length} cikktétel importálva.`)}catch(error){toast(error.message,true)}});
    $('frontList').addEventListener('click',e=>{const button=e.target.closest('[data-edit-front]');if(!button)return;selectedFrontId=button.dataset.editFront;renderForm();renderStage()});
    $('cancelEdit').addEventListener('click',clearFrontForm);
    $('snapToggle').addEventListener('click',()=>{snapEnabled=!snapEnabled;localStorage.setItem('rackPlannerSnap',snapEnabled?'on':'off');render();toast(`Snap mód ${snapEnabled?'bekapcsolva':'kikapcsolva'}.`)});
    $('snapGap').addEventListener('change',async event=>{snapGap=normalizeSnapGap(event.target.value);event.target.value=String(snapGap);localStorage.setItem('rackPlannerSnapGap',String(snapGap));if(selectedShelfId)await act({action:'update_shelf_snap_gap',shelf_id:selectedShelfId,snap_gap_mm:snapGap},`Polc snap hézaga: ${snapGap} mm.`);else{renderBulkFiller();toast(`Snap hézag: ${snapGap} mm.`)}});
    $('rotateFront').addEventListener('click',async()=>{if(selectedFrontId){await act({action:'rotate_front',shelf_id:selectedShelfId,front_id:selectedFrontId},'Front 90°-kal elforgatva.')}else{const rotation=Number($('frontRotation').value)===90?0:90;$('frontRotation').value=rotation;$('rotateFront').textContent=`↻ Forgatás · ${rotation}°`}});
    $('deleteFront').addEventListener('click',deleteSelectedFront);
    document.addEventListener('keydown',event=>{const target=event.target;if(event.key!=='Delete'||event.repeat||!selectedFrontId||target instanceof HTMLInputElement||target instanceof HTMLSelectElement||target instanceof HTMLTextAreaElement||target?.isContentEditable)return;event.preventDefault();deleteSelectedFront()});
    $('visualWorkspace').addEventListener('pointerdown',event=>{if(selectedFrontId&&!event.target.closest('.rp-front'))clearFrontForm()});
    $('shelfStage').addEventListener('pointerdown',e=>{
      const el=e.target.closest('.rp-front');if(!el||!currentShelf())return;e.preventDefault();selectedFrontId=el.dataset.frontId;renderForm();renderStage();const active=$('shelfStage').querySelector(`[data-front-id="${selectedFrontId}"]`);active.setPointerCapture(e.pointerId);const front=currentFront(),stage=$('shelfStage'),rect=stage.getBoundingClientRect(),startX=e.clientX,startY=e.clientY,originX=front.x_mm,originY=front.y_mm;
      const move=event=>{const rawX=Math.round(Math.max(0,Math.min(2700-placedWidth(front),originX+(event.clientX-startX)/rect.width*2700))),rawY=Math.round(Math.max(0,Math.min(1050-placedHeight(front),originY+(event.clientY-startY)/rect.height*1050))),snapped=snapPosition(front,rawX,rawY,currentShelf()?.fronts||[]),x=snapped.x,y=snapped.y;front.x_mm=x;front.y_mm=y;active.style.left=(x/2700*100)+'%';active.style.top=(y/1050*100)+'%';$('frontX').value=x;$('frontY').value=y;$('positionReadout').textContent=`x: ${x} mm · y: ${y} mm · ${rotationOf(front)}°${snapEnabled?` · SNAP ${snapGap} mm`:''}`};
      const up=async event=>{active.removeEventListener('pointermove',move);active.removeEventListener('pointerup',up);active.removeEventListener('pointercancel',up);try{await api({action:'move_front',shelf_id:selectedShelfId,front_id:selectedFrontId,x_mm:front.x_mm,y_mm:front.y_mm});toast('Pozíció mentve.')}catch(error){toast(error.message,true)}};active.addEventListener('pointermove',move);active.addEventListener('pointerup',up);active.addEventListener('pointercancel',up);
    });
    api().catch(error=>toast(error.message,true));
  })();
  </script>
</body>
</html>'''
    return page.replace("__API__", RACK_PLANNER_API_ROUTE).replace("__IMPORT_API__", RACK_PLANNER_IMPORT_ROUTE).encode("utf-8")
