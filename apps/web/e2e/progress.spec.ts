import {test,expect} from '@playwright/test';

test('care KPIs count confirmed latest reports and show a selectable activity calendar',async({page},testInfo)=>{
 await page.clock.setFixedTime(new Date('2026-11-30T04:00:00Z'));
 await page.route('**/api/context',async route=>{
  const response=await route.fetch(),data=await response.json();
  const report=(id:string,medicine_id:string,status:string,confirmed=true,confirmed_at='2026-11-30T03:00:00Z')=>({id,medicine_id,medicine_name:'Saved medicine',date:'2026-11-30',dose_time:'08:00',status,confirmed,confirmed_at});
  const observation=(id:string,kind:string,answer:object,confirmed_at='2026-11-30T03:00:00Z',date='2026-11-30')=>({id,kind,answer,reported_for_date:date,confirmed_at,question:{reading_context:kind==='sugar'?'fasting':undefined}});
  data.checkins=[report('dose-old','medicine-1','taken',true,'2026-11-30T01:00:00Z'),report('dose-correction','medicine-1','missed'),report('dose-taken','medicine-2','taken'),report('dose-draft','medicine-3','taken',false)];
  data.observations=[observation('bp-old','bp',{status:'measured',systolic:120,diastolic:80},'2026-11-30T01:00:00Z'),observation('bp-correction','bp',{status:'not_measured'}),observation('sugar','sugar',{status:'measured',value:98,unit:'mg/dL'}),observation('walk','walk',{status:'yes',minutes:20}),observation('outside-window','bp',{status:'measured',systolic:119,diastolic:79},'2026-10-31T03:00:00Z','2026-10-31'),observation('yesterday','bp',{status:'measured',systolic:118,diastolic:78},'2026-11-29T03:00:00Z','2026-11-29')];
  await route.fulfill({response,json:data});
 });
 await page.route('**/api/checkin-calls/plan',async route=>{
  const response=await route.fetch(),data=await response.json();data.version=1;data.config={...data.config,enabled:false,ask_bp:true,ask_sugar:true,ask_walk:true,medicine_times:[{medicine_id:'medicine-1',times:['08:00','20:00']}]};await route.fulfill({response,json:data});
 });
 await page.goto('/');await page.getByRole('button',{name:'Sign in to demo',exact:true}).click();
 const children=page.getByRole('region',{name:'Family care progress',exact:true});
 await expect(children.locator('.progress-card').nth(0).locator('strong')).toHaveText('1');
 await expect(children.locator('.progress-card').nth(1).locator('strong')).toHaveText('1');
 await expect(children.locator('.progress-card').nth(2).locator('strong')).toHaveText('Yes');
 await expect(children.locator('.progress-card').nth(3).locator('strong')).toHaveText('4 / 4');
 await expect(children.getByText('4 confirmed activities over the last 30 days',{exact:true})).toBeVisible();
 await expect(children.locator('.calendar-day')).toHaveCount(30);
 await expect(children.getByRole('button',{name:'1 Nov 2026: 0 confirmed activities',exact:true})).toBeVisible();
 await expect(children.getByRole('button',{name:/31 Oct 2026:/})).toHaveCount(0);
 await expect(children.getByText('Saved plan · automatic calls paused',{exact:true})).toBeVisible();
 await expect(children.locator('.calendar-day[aria-pressed=true]')).toHaveCount(0);
 await expect(children.locator('.day-summary')).toHaveText('Select a day to see confirmed reports.');
 await children.getByRole('button',{name:'30 Nov 2026: 3 confirmed activities',exact:true}).click();
 await expect(children.locator('.day-summary')).toContainText('BP: not measured');
 await children.getByRole('button',{name:'29 Nov 2026: 1 confirmed activities',exact:true}).click();
 await expect(children.locator('.day-summary')).toContainText('118 / 78 mmHg');
 await page.screenshot({path:testInfo.outputPath('progress-children-desktop.png'),fullPage:true});
 await page.getByRole('group',{name:'App view',exact:true}).getByRole('button',{name:'Parent',exact:true}).click();
 const parent=page.getByRole('region',{name:'Your progress today',exact:true});
 await expect(parent.locator('.progress-card').nth(0).locator('strong')).toHaveText('1');
 await expect(parent.locator('.progress-card').nth(1).locator('strong')).toHaveText('1');
 await expect(parent.getByText('20 minutes reported',{exact:true})).toBeVisible();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:testInfo.outputPath('progress-parent-mobile.png'),fullPage:true});
 await page.getByRole('group',{name:'App view',exact:true}).getByRole('button',{name:'Children',exact:true}).click();
 await expect(children.getByRole('button',{name:'29 Nov 2026: 1 confirmed activities',exact:true})).toHaveAttribute('aria-pressed','true');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
 await page.screenshot({path:testInfo.outputPath('progress-children-mobile.png'),fullPage:true});
});
