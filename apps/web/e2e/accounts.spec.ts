import {test,expect} from '@playwright/test';

test('demo sign-in rejects a wrong password, persists on reload, and signs out',async({page},testInfo)=>{
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Good to see you.'})).toBeVisible();
  await page.screenshot({path:testInfo.outputPath('signin-desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:testInfo.outputPath('signin-mobile.png'),fullPage:true});
  await page.getByLabel('Username',{exact:true}).fill('testuer');
  await page.getByLabel('Password',{exact:true}).fill('wrong-password');
  await page.getByRole('button',{name:'Sign in',exact:true}).last().click();
  await expect(page.getByRole('alert')).toHaveText('Username or password is incorrect.');
  await page.getByLabel('Password',{exact:true}).fill('tesuser');
  await page.getByRole('button',{name:'Sign in',exact:true}).last().click();
  await expect(page.getByRole('heading',{name:'Good to have you here.'})).toBeVisible();
  await expect(page.getByTestId('children-view').getByText('Dummy demo profile',{exact:true})).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading',{name:'Good to have you here.'})).toBeVisible();
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Good to see you.'})).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading',{name:'Good to see you.'})).toBeVisible();
});
