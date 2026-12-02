"""Local picture coverage and the searchable colour selection workflow."""
import unittest
from pathlib import Path
from unittest.mock import patch

from . import test_days as daily
from .colour_images import colour_image_catalog
from .page import load_colour_catalog, load_size_catalog
from tools.static_assets import load_static_asset

ROOT = Path(__file__).resolve().parents[2]


class ColourImageTests(unittest.TestCase):
    def test_all_current_materials_have_real_local_images(self):
        colours = set(load_colour_catalog()) | {row['colour'] for row in load_size_catalog()}
        catalog = colour_image_catalog()
        self.assertTrue(colours)
        self.assertFalse(colours - catalog.keys())
        for colour in colours:
            for url in catalog[colour]['images']:
                with self.subTest(colour=colour, image=url):
                    asset = load_static_asset(ROOT, url)
                    self.assertIsNotNone(asset)
                    self.assertTrue(asset[1].startswith('image/'))
                    self.assertGreater(len(asset[0]), 100)
                    self.assertTrue(asset[0].startswith(b'\xff\xd8') or (asset[0].startswith(b'RIFF') and asset[0][8:12] == b'WEBP'))


@unittest.skipUnless(daily.BROWSER, 'A local Chromium browser is required')
class ColourPickerBrowserTests(unittest.TestCase):
    check_browser = daily.DailyPlanBrowserTests.check_browser

    def test_search_choose_add_and_missing_image_fallback(self):
        checks = r'''<script>(async()=>{
const result=document.createElement('pre');result.id='browserTestResult';document.body.append(result);
const tick=()=>new Promise(r=>setTimeout(r,120));const check=(x,m)=>{if(!x)throw new Error(m);};
try{
 await tick();document.getElementById('newDayButton').click();await tick();
 const trigger=document.querySelector('.cp-colour-trigger');trigger.click();await tick();
 let dialog=document.querySelector('.cp-colour-picker');
 check(dialog?.open,'Colour picker did not open');
 check([...dialog.querySelectorAll('img')].every(img=>img.complete&&img.naturalWidth>0),'Local picture failed to load');
 check(dialog.querySelectorAll('.cp-colour-tile').length===document.getElementById('colour').options.length,'Choices missing');
 const search=dialog.querySelector('input[type="search"]');search.value='sOnOmA';search.dispatchEvent(new Event('input'));
 let shown=[...dialog.querySelectorAll('.cp-colour-tile')].filter(tile=>!tile.hidden);
 check(shown.length===1&&shown[0].textContent==='Sonoma','Case insensitive search failed');
 shown[0].click();await tick();
 check(document.getElementById('colour').value==='Sonoma'&&trigger.textContent.includes('Sonoma'),'Selection not applied');
 document.getElementById('addPlan').click();
 check(document.querySelector('[data-colour]').textContent==='Sonoma','Chosen colour not used in daily plan');
 trigger.click();await tick();dialog=document.querySelector('.cp-colour-picker');
 const search2=dialog.querySelector('input[type="search"]');search2.value='zzzz';search2.dispatchEvent(new Event('input'));
 check(![...dialog.querySelectorAll('.cp-colour-tile')].some(tile=>!tile.hidden),'Empty search not respected');
 search2.value='';search2.dispatchEvent(new Event('input'));
 const tile=[...dialog.querySelectorAll('.cp-colour-tile')].find(tile=>tile.textContent==='Antracit');
 tile.querySelector('img').dispatchEvent(new Event('error'));
 check(tile.querySelector('.cp-colour-no-image')&&tile.textContent.includes('Antracit'),'Failed image lost its label');
 tile.click();await tick();check(document.getElementById('colour').value==='Antracit','Image failure prevented selection');
 check(document.documentElement.scrollWidth<=innerWidth+1,'Colour picker causes page overflow');
 result.textContent='PASS';
}catch(e){result.textContent='FAIL: '+e.stack;}
})();</script>'''
        original = daily.render_page

        def local_images(**kwargs):
            return original(**kwargs).replace(b'"/assets/', ('"' + ROOT.as_uri() + '/assets/').encode())

        with patch.object(daily, 'render_page', side_effect=local_images):
            self.check_browser(checks)
