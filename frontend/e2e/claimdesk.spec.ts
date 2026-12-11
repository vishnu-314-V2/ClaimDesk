import { test, expect } from '@playwright/test';

test('shows ClaimDesk login screen', async ({ page }) => {
  await page.goto('/');

  await expect(
    page.getByRole('heading', { name: 'ClaimDesk' })
  ).toBeVisible();

  await expect(page.locator('#login-email')).toBeVisible();
  await expect(page.locator('#login-password')).toBeVisible();
});

test('switches to employee registration form', async ({ page }) => {
  await page.goto('/');

  await page.getByRole('button', { name: 'Register' }).click();

  await expect(
    page.getByRole('heading', { name: 'Create employee account' })
  ).toBeVisible();

  await expect(page.locator('#register-department')).toBeVisible();
});