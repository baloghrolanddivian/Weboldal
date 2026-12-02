"""Persistent block templates and provenance through the production workflow."""
import copy
import tempfile
import unittest
from pathlib import Path

from . import store, pallet_store
from .history_store import list_history
from .pallet_print import render_page
from . import test_days as daily

sample_plan = daily.sample_plan


class BlockTests(unittest.TestCase):
    def test_only_the_three_block_colours_can_be_dispatched(self):
        with tempfile.TemporaryDirectory() as root:
            block = store.save_block(root, sample_plan()[0], 0)
            for colour in ('Antracit', 'Fehér', '', None, [], 'Canyon '):
                with self.subTest(colour=colour), self.assertRaises(ValueError):
                    store.dispatch_block(root, block['id'], 1, '2026-11-25', colour, 0)
            self.assertEqual(store.list_days(root), [])
            for revision, colour in enumerate(('Canyon', 'San Remo', 'Sonoma')):
                record = store.dispatch_block(root, block['id'], 1, '2026-11-25', colour, revision)
                self.assertEqual(record['plans'][-1]['colour'], colour)

    def test_required_quantities_are_saved_and_invalid_values_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            plan = {**sample_plan()[0], 'requiredQuantities': {'600x400': 40, 'strip100': 0}}
            saved = store.save_block(root, plan, 0)
            self.assertEqual(store.list_blocks(root)[0]['plan']['requiredQuantities'], plan['requiredQuantities'])
            for invalid in (None, [], {'0x400': 1}, {'0600x400': 1}, {'600x400': -1}, {'600x400': True}, {'600x400': 1.2}, {'600x400': '20'}, {'600x400': 10000000}):
                with self.subTest(requirements=invalid), self.assertRaises(ValueError):
                    store.save_block(root, {**plan, 'requiredQuantities': invalid}, 1)
            self.assertEqual(store.list_blocks(root)[0], saved)

    def test_named_images_keep_separate_dimensions_when_dispatched(self):
        with tempfile.TemporaryDirectory() as root:
            plan = sample_plan()[0]
            first = {**copy.deepcopy(plan), 'id': 'image-1', 'cutting_image_name': 'Oldalak'}
            second = {**copy.deepcopy(plan), 'id': 'image-2', 'cutting_image_name': 'Polcok'}
            second['mainRows'][0]['width'] = '800'
            plan.update(mainRows=[], offcutRows=[], cuttingImages=[first, second])
            block = store.save_block(root, plan, 0)
            self.assertEqual(store.list_blocks(root)[0], block)
            result = store.dispatch_block(root, block['id'], 1, '2026-11-25', 'Canyon', 0)
            self.assertEqual([p['cutting_image_name'] for p in result['plans']], ['Oldalak', 'Polcok'])
            self.assertEqual([p['mainRows'][0]['width'] for p in result['plans']], ['600', '800'])
            self.assertTrue(all(p['colour'] == 'Canyon' and p['block_id'] == block['id'] for p in result['plans']))
            self.assertEqual(len({p['id'] for p in result['plans']}), 2)
            self.assertEqual(store.list_blocks(root)[0], block)
            for p in result['plans']:
                store.save_progress(root, result['day'], p['id'], 'mainRows', 'row-1', 12, True, 0, 1)
            self.assertEqual({i['cutting_image_name'] for i in pallet_store.load_pallets(root, result['day'])['items']}, {'Oldalak', 'Polcok'})

    def test_invalid_images_and_empty_image_dispatch(self):
        with tempfile.TemporaryDirectory() as root:
            for images in (None, {}, [sample_plan()[0]], [{**sample_plan()[0], 'cutting_image_name': ''}], [sample_plan()[0]] * 101):
                plan = {**sample_plan()[0], 'cuttingImages': images}
                with self.subTest(images=images), self.assertRaises(ValueError):
                    store.save_block(root, plan, 0)
            image = {**sample_plan()[0], 'cutting_image_name': 'Üres', 'mainRows': [], 'offcutRows': []}
            plan = {**sample_plan()[0], 'cuttingImages': [image]}
            block = store.save_block(root, plan, 0)
            with self.assertRaises(ValueError):
                store.dispatch_block(root, block['id'], 1, '2026-11-25', 'Sonoma', 0)
            self.assertEqual(store.list_days(root), [])

    def test_template_survives_dispatch_edit_and_every_production_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            block = store.save_block(root, sample_plan()[0], 0)
            self.assertEqual(store.list_days(root), [])
            day = '2026-11-25'
            record = store.dispatch_block(root, block['id'], 1, day, 'Canyon', 0)
            plan = record['plans'][0]
            self.assertEqual(plan['block_id'], block['id'])
            plan['mainRows'][0]['pieces'] = '20'
            record = store.save_day(root, day, [plan], 1)
            self.assertEqual(store.list_blocks(root)[0], block)
            store.save_progress(root, day, plan['id'], 'mainRows', 'row-1', 20, True, 0, record['revision'])
            allocation = {'plan_id': plan['id'], 'row_group': 'mainRows', 'row_id': 'row-1', 'quantity': 20}
            pallet_id = pallet_store.save_pallet(root, day, None, 'Blokk raklap', 'ready', [allocation], 0)
            self.assertEqual(pallet_store.load_pallets(root, day)['items'][0]['block_id'], block['id'])
            self.assertIn('Canyon · Blokk', render_page(root, day, pallet_id).decode())
            self.assertEqual(pallet_store.list_ready_pallets(root)['pallets'][0]['allocations'][0]['block_id'], block['id'])
            key = pallet_store.wrapping_key(allocation)
            pallet_store.save_wrapping(root, pallet_id, 0, 1, {key: True}, True)
            self.assertEqual(pallet_store.list_putaway_pallets(root)['pallets'][0]['allocations'][0]['block_id'], block['id'])
            pallet_store.save_putaway(root, pallet_id)
            for stage in ('szabasz', 'foliazo', 'elpakolas'):
                self.assertEqual(list_history(root, stage)['events'][0]['items'][0]['block_id'], block['id'])
            second = store.dispatch_block(root, block['id'], 1, day, 'Sonoma', 2)
            self.assertNotEqual(second['plans'][0]['id'], second['plans'][1]['id'])
            self.assertEqual(store.list_blocks(root)[0], block)

    def test_conflicts_invalid_colour_and_marker_protection(self):
        with tempfile.TemporaryDirectory() as root:
            block = store.save_block(root, sample_plan()[0], 0)
            with self.assertRaises(store.PlanConflict):
                store.save_block(root, sample_plan()[0], 0)
            with self.assertRaises(ValueError):
                store.dispatch_block(root, block['id'], 1, '2026-11-25', '', 0)
            record = store.dispatch_block(root, block['id'], 1, '2026-11-25', 'Sonoma', 0)
            with self.assertRaises(store.PlanConflict):
                store.dispatch_block(root, block['id'], 1, '2026-11-25', 'Sonoma', 0)
            plans = copy.deepcopy(record['plans'])
            del plans[0]['block_id']
            with self.assertRaises(ValueError):
                store.save_day(root, record['day'], plans, 1)


@unittest.skipUnless(daily.BROWSER, 'A local Chromium browser is required')
class BlockBrowserTests(unittest.TestCase):
    check_browser = daily.DailyPlanBrowserTests.check_browser
    def block_setup(self):
        return daily.SETUP.replace("if(url==='/apps/szabasterv/blokkok')return {ok:true,json:async()=>({ok:true,blocks:[]})};", """
  if(url==='/apps/szabasterv/blokkok'){
    if(!options)return {ok:true,json:async()=>({ok:true,blocks:window.blocks||[]})};
    const data=JSON.parse(options.body);
    if(data.action==='save'){
      const record={id:data.plan.id,plan:structuredClone(data.plan),revision:data.revision+1};window.blocks=[record];
      return {ok:true,json:async()=>({ok:true,record})};
    }
    window.dispatched=data;return {ok:true,json:async()=>({ok:true})};
  }
""")

    def test_live_size_summary_and_saved_requirements(self):
        checks = r'''<script>(async()=>{
const result=document.createElement('pre');result.id='browserTestResult';document.body.append(result);
const tick=()=>new Promise(r=>setTimeout(r,80));const check=(x,m)=>{if(!x)throw new Error(m);};
const set=(input,value)=>{input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));};
const summary=key=>[...document.querySelectorAll('#blockSummaryRows tr')].find(row=>row.dataset.sizeKey===key);
const count=key=>summary(key)?.querySelector('strong').textContent;
const addImage=name=>{document.getElementById('cuttingImageName').value=name;document.getElementById('addCuttingImage').click();};
const addRow=(index,group,values)=>{
 const article=document.querySelectorAll('.cp-plan')[index];article.querySelector(group==='main' ? '.cp-add-main-row':'.cp-add-offcut-row').click();
 const row=document.querySelectorAll('.cp-plan')[index].querySelector(`[data-${group}-body] tr:last-child`);
 for(const [field,value] of Object.entries(values))set(row.querySelector(`[data-field="${field}"]`),value);
};
try{
 await tick();document.getElementById('newBlock').click();
 check(!document.getElementById('blockSummary').hidden,'Block summary missing');
 addImage('Első');addRow(0,'main',{width:'600',height:'400',boards:'3',pieces:'12'});
 addImage('Második');addRow(1,'main',{width:'600',height:'400',boards:'2',pieces:'8'});
 addRow(1,'offcut',{width:'600',height:'400',pieces:'3'});
 addRow(1,'main',{width:'400',height:'600',pieces:'4'});
 check(count('600x400')==='23 db','Same sizes not summed across images and offcuts, or multiplied by boards');
 check(count('400x600')==='4 db','Dimension order not preserved');
 const main=document.querySelector('.cp-editor-main').getBoundingClientRect(),aside=document.getElementById('blockSummary').getBoundingClientRect();
 if(innerWidth>1100){
  check(aside.left>=main.right,'Summary not beside cutting images');
  check(document.querySelector('[data-field="width"]').getBoundingClientRect().width>=50,'Sidebar compressed the size editor');
 }else check(aside.top>=main.bottom,'Mobile summary overlaps the editor');
 let target=summary('600x400').querySelector('input');target.focus();set(target,'3');set(target,'30');
 check(document.activeElement===target&&target.value==='30','Target input lost focus while typing');
 check(summary('600x400').dataset.balance==='short'&&summary('600x400').querySelector('small').textContent.includes('7'),'Missing quantity not shown');
 set(target,'20');check(summary('600x400').dataset.balance==='extra','Surplus not shown');
 set(target,'23');check(summary('600x400').dataset.balance==='met','Exact match not shown');
 set(summary('400x600').querySelector('input'),'0');check(summary('400x600').dataset.balance==='extra','Explicit zero requirement ignored');
 document.getElementById('saveDay').click();await tick();
 check(window.blocks[0].plan.requiredQuantities['600x400']===23,'Requirement not included in save');
 document.getElementById('backToDays').click();await tick();document.querySelector('#blockCards button').click();
 check(summary('600x400').querySelector('input').value==='23','Saved requirement not restored');
 document.querySelectorAll('.cp-plan')[1].querySelector('.cp-remove-plan').click();await tick();
 check(count('600x400')==='12 db'&&summary('600x400').querySelector('small').textContent.includes('11'),'Removing image did not update total');
 check(count('400x600')==='0 db'&&summary('400x600').querySelector('input').value==='0','Requirement lost when size removed');
 const width=document.querySelector('[data-field="width"]');set(width,'700');
 check(count('600x400')==='0 db'&&count('700x400')==='12 db','Size change not reflected');
 set(summary('600x400').querySelector('input'),'');check(!summary('600x400'),'Cleared orphan requirement remained');
 check(document.documentElement.scrollWidth<=innerWidth+1,'Summary causes page overflow');
 result.textContent='PASS';
}catch(e){result.textContent='FAIL: '+e.stack;}
})();</script>'''
        self.check_browser(checks, self.block_setup())

    def test_block_editor_and_dispatch(self):
        setup = self.block_setup()
        checks = r'''<script>(async()=>{
const result=document.createElement('pre');result.id='browserTestResult';document.body.append(result);
const tick=()=>new Promise(r=>setTimeout(r,80));const check=(x,m)=>{if(!x)throw new Error(m);};
try{
 await tick();document.getElementById('newBlock').click();
 check(getComputedStyle(document.querySelector('.cp-create')).display==='none','Colour selection visible before dispatch');
 check(!document.querySelector('.cp-plan'),'New block should start without images');
 document.getElementById('cuttingImageName').value='Oldalak';document.getElementById('addCuttingImage').click();
 check(document.querySelector('[data-colour]').textContent==='Oldalak','Image heading uses colour instead of name');
 document.querySelector('.cp-add-main-row').click();
 for(const [field,value] of Object.entries({width:'600',height:'400',boards:'3',pieces:'12'})){
  const input=document.querySelector(`[data-field="${field}"]`);input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));
 }
 document.getElementById('cuttingImageName').value='Polcok';document.getElementById('addCuttingImage').click();
 const second=document.querySelectorAll('.cp-plan')[1];second.querySelector('.cp-add-main-row').click();
 const secondWidth=document.querySelectorAll('.cp-plan')[1].querySelector('[data-field="width"]');secondWidth.value='800';secondWidth.dispatchEvent(new Event('input',{bubbles:true}));
 document.getElementById('saveDay').click();await tick();
 document.getElementById('backToDays').click();await tick();
 check(document.querySelectorAll('#blockCards button').length===1,'Saved block missing');
 document.querySelector('#blockCards button').click();
 check(document.querySelectorAll('.cp-plan').length===2,'Multiple cutting images not restored');
 check(!document.querySelector('#plans .cp-collapse-toggle'),'Cutting images must not be collapsible');
 document.querySelector('.cp-plan-head').click();
 check([...document.querySelectorAll('.cp-plan-columns')].every(node=>!node.hidden),'Clicking an image hides its dimensions');
 check(getComputedStyle(document.querySelector('.cp-plan-title')).display==='none','Image title still visible');
 check(getComputedStyle(document.querySelector('.cp-size-heading')).display==='none','Repeated dimension label still visible');
 check(document.querySelectorAll('[data-colour]')[1].textContent==='Polcok','Second image name lost');
 check(document.querySelector('[data-field="width"]').value==='600','Saved size lost');
 check(document.querySelectorAll('.cp-plan')[1].querySelector('[data-field="width"]').value==='800','Second image size lost');
 document.getElementById('dispatchBlock').click();
 const dialog=document.querySelector('dialog'),select=dialog.querySelector('select');
 check([...select.options].filter(option=>option.value).map(option=>option.value).join('|')==='Canyon|San Remo|Sonoma','Block offers colours outside the allowed three');
 check([...document.getElementById('colour').options].some(option=>option.value==='Antracit'),'Normal daily colour choices were restricted');
 check(select.value==='','Colour selected automatically');
 const colourRadios=[...dialog.querySelectorAll('input[type="radio"]')];
 check(colourRadios.length===3&&dialog.querySelectorAll('.cp-colour-choice img').length===3,'Block pictures missing');
 check(colourRadios.every(radio=>!radio.checked),'Block colour preselected');
 colourRadios.find(radio=>radio.value==='Canyon').click();
 check(select.value==='Canyon','Picture selection not reflected in dispatch');
 dialog.querySelector('button[type="submit"]').click();await tick();
 check(window.dispatched.colour==='Canyon','Dispatch did not include colour');
 check(window.blocks[0].plan.colour==='Blokk','Dispatch changed template');
 check(!document.querySelector('dialog'),'Dispatch dialog remained open');
 document.querySelectorAll('.cp-remove-plan')[1].click();await tick();
 check(document.querySelectorAll('.cp-plan').length===1,'Cutting image not removed');
 check(document.querySelector('[data-field="width"]').value==='600','Deleting image changed other image');
 result.textContent='PASS';
}catch(e){result.textContent='FAIL: '+e.stack;}
})();</script>'''
        self.check_browser(checks, setup)
