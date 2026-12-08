
'use strict';
// Developer-only check: IMAGEGEN_URL points at a disposable running studio.
// PLAYWRIGHT_MODULE may name an existing local installation (no runtime dependency).
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
(async()=>{
  const url=process.env.IMAGEGEN_URL;
  assert.match(url || '',/^http:\/\/127\.0\.0\.1:\d+\/$/);
  const browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true});
  try{
    const page=await browser.newPage({viewport:{width:1280,height:900},acceptDownloads:true});
    const errors=[], external=[];
    page.on('request',req=>{if(!req.url().startsWith(url)) external.push(req.url());});
    page.on('pageerror',err=>errors.push(String(err)));
    await page.goto(url);
    const deadline=210000;
    await page.getByText('Ready.',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Try an example'}).click();
    assert.match(await page.locator('#prompt').inputValue(),/lighthouse/);
    await page.getByText('More options',{exact:true}).click();
    await page.locator('#seed').fill('49211');
    await page.locator('#negative').fill('watermark, collage');
    await page.locator('#shape').selectOption('landscape');
    for(const [mode,w,h] of [['quality',1152,896],['detail',1440,1120],['compact',896,672]]){
      await page.locator('#quality').selectOption(mode);
      const prior=await page.locator('#preview').getAttribute('src');
      const start=Date.now();
      await page.getByRole('button',{name:'Generate image'}).click();
      await page.waitForFunction(p=>{const img=document.querySelector('#preview');const status=document.querySelector('#status');return (img.getAttribute('src') && img.getAttribute('src')!==p && img.complete && img.naturalWidth) || status.dataset.error==='true';},prior,{timeout:deadline});
      assert.notEqual(await page.locator('#status').getAttribute('data-error'),'true',await page.locator('#status').textContent());
      const img=page.locator('#preview');
      assert.deepEqual(await img.evaluate(x=>[x.naturalWidth,x.naturalHeight]),[w,h]);
      assert.equal(await page.locator('#seed-info').textContent(),'Seed: 49211');
      const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('link',{name:'Download PNG'}).click()]);
      const bytes=await fs.readFile(await download.path());
      assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
      console.log(JSON.stringify({mode,width:w,height:h,seconds:(Date.now()-start)/1000,png_bytes:bytes.length,filename:download.suggestedFilename()}));
    }
    await page.reload();
    await page.getByRole('button',{name:'Open saved image 3'}).waitFor();
    await page.getByRole('button',{name:'Open saved image 3'}).click();
    await page.locator('#preview').waitFor({state:'visible'});
    assert.deepEqual(errors,[]);
    assert.deepEqual(external,[]);
    console.log('PASS: three real browser renders, PNG downloads, gallery reload, no JS errors');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
