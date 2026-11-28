import { test, expect } from '@playwright/test';

async function loginAsAdmin(page: any) {
  await page.goto('/login');
  await page.fill('input[id="username"]', 'admin');
  await page.fill('input[id="password"]', 'admin123');
  await page.click('button[type="submit"]');
  await page.waitForURL(/\/parking/, { timeout: 15000 });
  await expect(page.locator('text=Quản lý Bãi xe Chung Cư')).toBeVisible({ timeout: 10000 });
}

test.describe('Login Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/login');
  });

  test('should display login form', async ({ page }) => {
    await expect(page.locator('h1')).toContainText('SMART ALPR 2.0');
    await expect(page.locator('input[id="username"]')).toBeVisible();
    await expect(page.locator('input[id="password"]')).toBeVisible();
    await expect(page.locator('button[type="submit"]')).toContainText('Đăng nhập');
  });

  test('should show error with invalid credentials', async ({ page }) => {
    await page.fill('input[id="username"]', 'wrong');
    await page.fill('input[id="password"]', 'wrong');
    await page.click('button[type="submit"]');
    await expect(page.locator('.bg-red-50')).toBeVisible({ timeout: 5000 });
  });

  test('should login with valid credentials and redirect to /parking', async ({ page }) => {
    await loginAsAdmin(page);
  });
});

test.describe('Protected Routes Redirect', () => {
  test('should redirect to login when accessing /parking without auth', async ({ page }) => {
    await page.goto('/parking');
    await expect(page).toHaveURL(/\/login\?redirect=%2Fparking/, { timeout: 5000 });
  });

  test('should redirect to login when accessing /parking/exceptions without auth', async ({ page }) => {
    await page.goto('/parking/exceptions');
    await expect(page).toHaveURL(/\/login\?redirect=%2Fparking%2Fexceptions/, { timeout: 5000 });
  });

  test('should redirect to login when accessing /parking/shift without auth', async ({ page }) => {
    await page.goto('/parking/shift');
    await expect(page).toHaveURL(/\/login\?redirect=%2Fparking%2Fshift/, { timeout: 5000 });
  });
});

test.describe('Authenticated Pages', () => {
  test.beforeEach(async ({ page }) => {
    await loginAsAdmin(page);
  });

  test('should access /parking/exceptions and show exception queue', async ({ page }) => {
    await page.goto('/parking/exceptions');
    await expect(page).toHaveURL(/\/parking\/exceptions/);
    await expect(page.locator('h1:has-text("Hàng Chờ Ngoại Lệ Bảo Vệ")')).toBeVisible({ timeout: 10000 });
  });

  test('should access /parking/shift and show shift handover', async ({ page }) => {
    await page.goto('/parking/shift');
    await expect(page).toHaveURL(/\/parking\/shift/);
    await expect(page.locator('h1:has-text("Bàn Giao Ca")')).toBeVisible({ timeout: 10000 });
  });

  test('should access /cameras and show camera management', async ({ page }) => {
    await page.goto('/cameras');
    await expect(page).toHaveURL(/\/cameras/);
    await expect(page.locator('h1:has-text("Camera Giám sát")')).toBeVisible({ timeout: 10000 });
  });

  test('should access /residents and show resident vehicles', async ({ page }) => {
    await page.goto('/residents');
    await expect(page).toHaveURL(/\/residents/);
    await expect(page.locator('h1:has-text("Quản lý Xe Cư Dân")')).toBeVisible({ timeout: 10000 });
  });

  test('should logout and redirect to login', async ({ page }) => {
    await page.goto('/parking');
    await expect(page.locator('text=Quản lý Bãi xe Chung Cư')).toBeVisible({ timeout: 5000 });
    await page.click('button[title="Đăng xuất"]');
    await expect(page).toHaveURL(/\/login/, { timeout: 5000 });
  });
});