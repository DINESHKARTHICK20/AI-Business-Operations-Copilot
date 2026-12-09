import fs from 'node:fs';
import { test, expect } from './fixtures/app-fixtures';
import { extractPdfStreamsText, navigateSidebar, registerAndLoginFreshTenant, uniqueId } from './helpers/auth';

test.describe('Phase 5, 6 & 7 — Customers, Inventory, Invoices, Billing Math, Stock & PDF/CSV', () => {
  test('executes full Customers + Inventory + Invoices lifecycle and verifies Dashboard & ML updates across reload', async ({
    page,
    runtimeMonitor,
  }) => {
    test.setTimeout(90_000);
    const sku1 = `SKU-${uniqueId('P1').toUpperCase()}`;
    const sku2 = `SKU-${uniqueId('P2').toUpperCase()}`;
    const customInv = `INV-QA-${uniqueId('C').slice(-6).toUpperCase()}`;

    await registerAndLoginFreshTenant(page, 'ops');

    // ── 1. Customers CRUD, Search, View Toggle, ML Churn, Delete Cancel/Confirm ──
    await navigateSidebar(page, 'Customers');
    await expect(page.getByRole('heading', { name: 'All Customers (0)' })).toBeVisible();

    await page.getByRole('button', { name: 'Add Customer' }).first().click();
    await expect(page.getByRole('heading', { name: 'Add New Customer' })).toBeVisible();
    await page.getByPlaceholder('e.g. Selvaraj Annamalai').fill('Aarav Mehta');
    await page.getByPlaceholder('selvaraj@company.in').fill('aarav@mehtalabs.example.com');
    await page.getByPlaceholder('Acme Enterprise Pvt. Ltd').fill('Mehta Labs Pvt Ltd');
    await page.getByPlaceholder('₹10,40,000').fill('₹2,50,000');
    await page.getByRole('button', { name: 'Create Customer' }).click();

    await expect(page.getByRole('heading', { name: 'All Customers (1)' })).toBeVisible();
    await expect(page.getByText('Aarav Mehta')).toBeVisible();

    // Add disposable customer and test delete cancel vs accept
    await page.getByRole('button', { name: 'Add Customer' }).first().click();
    await page.getByPlaceholder('e.g. Selvaraj Annamalai').fill('Temp Disposable');
    await page.getByPlaceholder('selvaraj@company.in').fill('temp@disposable.example.com');
    await page.getByPlaceholder('Acme Enterprise Pvt. Ltd').fill('Temp Co');
    await page.getByRole('button', { name: 'Create Customer' }).click();
    await expect(page.getByRole('heading', { name: 'Add New Customer' })).toBeHidden();
    await expect(page.getByRole('heading', { name: 'All Customers (2)' })).toBeVisible();

    // Cancel delete keeps record
    page.once('dialog', (d) => d.dismiss());
    await page.locator('tr', { hasText: 'Temp Disposable' }).getByTitle('Delete').click();
    await expect(page.getByRole('heading', { name: 'All Customers (2)' })).toBeVisible();

    // Accept delete removes record
    page.once('dialog', (d) => d.accept());
    await page.locator('tr', { hasText: 'Temp Disposable' }).getByTitle('Delete').click();
    await expect(page.getByRole('heading', { name: 'All Customers (1)' })).toBeVisible();

    // Search filter & empty search result
    const custSearch = page.getByPlaceholder('Search customers...');
    await custSearch.fill('NonexistentQueryXYZ');
    await expect(page.getByText('No customers found')).toBeVisible();
    await custSearch.fill('Aarav');
    await expect(page.getByText('Aarav Mehta')).toBeVisible();
    await custSearch.fill('');

    // Edit customer
    await page.locator('tr', { hasText: 'Aarav Mehta' }).getByTitle('Edit').click();
    await expect(page.getByRole('heading', { name: 'Edit Customer' })).toBeVisible();
    await page.locator('div:has(> label:has-text("Total Orders")) input').fill('4');
    await page.locator('form button').last().click();
    await expect(page.locator('tr', { hasText: 'Aarav Mehta' }).getByText('4')).toBeVisible();

    // Select customer -> verify AI Churn Prediction panel populates with ML output
    await page.locator('tr', { hasText: 'Aarav Mehta' }).click();
    await expect(page.getByText('AI Churn Prediction (ML Model)')).toBeVisible();
    await expect(page.getByText(/% churn probability/)).toBeVisible({ timeout: 10000 });

    // Switch Cards <-> Table view
    const cardToggleBtns = page.locator('div.flex.items-center.border.border-slate-200.rounded-xl button');
    await cardToggleBtns.nth(1).click();
    await expect(page.getByText('Mehta Labs Pvt Ltd').first()).toBeVisible();
    await cardToggleBtns.nth(0).click();

    // ── 2. Inventory CRUD, Low Stock, Restock, ML Forecast ───────────────────────
    await navigateSidebar(page, 'Inventory');
    await expect(page.getByRole('heading', { name: 'Product Inventory (0)' })).toBeVisible();

    // Product 1 (normal stock = 20, price 10000)
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Cloud Analytics Seat');
    await page.getByPlaceholder('ESP-001').fill(sku1);
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('20');
    await page.locator('div:has(> label:has-text("Reorder Level")) input').fill('5');
    await page.getByPlaceholder('₹3,49,000').fill('₹10,000');
    await page.getByPlaceholder('+12%').fill('+15%');
    await page.locator('form button').last().click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (1)' })).toBeVisible();
    await expect(page.locator('tr', { hasText: sku1 }).getByText('In Stock', { exact: true })).toBeVisible();

    // Product 2 (critical low stock = 3, reorder = 10, price 2000)
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Edge Gateway Hardware');
    await page.getByPlaceholder('ESP-001').fill(sku2);
    await page.locator('form select').selectOption('Hardware');
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('3');
    await page.locator('div:has(> label:has-text("Reorder Level")) input').fill('10');
    await page.getByPlaceholder('₹3,49,000').fill('₹2,000');
    await page.locator('form button').last().click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (2)' })).toBeVisible();
    await expect(page.locator('tr', { hasText: sku2 }).getByText('Hardware', { exact: true })).toBeVisible();
    await expect(page.locator('tr', { hasText: sku2 }).getByText('Critical', { exact: true })).toBeVisible();

    // Restock Product 2 (+50 -> 53 > 10 => In Stock) and inspect ML demand forecast
    await page.locator('tr', { hasText: sku2 }).click();
    await expect(page.getByRole('heading', { name: 'Product Detail' })).toBeVisible();
    await page.getByRole('button', { name: 'Restock Order' }).click();
    await expect(page.getByText(/Successfully restocked/)).toBeVisible({ timeout: 10000 });
    await expect(page.locator('tr', { hasText: sku2 }).getByText('In Stock', { exact: true })).toBeVisible();

    // Edit Product 2 back to controlled stock 15
    await page.locator('tr', { hasText: sku2 }).getByTitle('Edit').click();
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('15');
    await page.locator('form button').last().click();
    await expect(page.locator('tr', { hasText: sku2 }).getByRole('cell', { name: '15', exact: true })).toBeVisible();

    // DEF-014: Full stock status boundaries (Out of Stock = 0, Critical <= 30% reorder, Low Stock == reorder, In Stock > reorder) + Dashboard & Notification consistency
    const skuThresh = `SKU-DEF014-${uniqueId('T').toUpperCase()}`;
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Threshold Monitor Probe');
    await page.getByPlaceholder('ESP-001').fill(skuThresh);
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('0');
    await page.locator('div:has(> label:has-text("Reorder Level")) input').fill('10');
    await page.getByPlaceholder('₹3,49,000').fill('₹1,500');
    await page.locator('form button').last().click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (3)' })).toBeVisible();
    await expect(page.locator('tr', { hasText: skuThresh }).getByText('Out of Stock', { exact: true })).toBeVisible();

    // Check Dashboard Low Stock Alerts & Notifications consistency for zero-stock item
    await navigateSidebar(page, 'Dashboard');
    const lowStockCard = page.locator('div.bg-white', { has: page.getByRole('heading', { name: 'Low Stock Alerts' }) });
    await expect(lowStockCard.getByText('Threshold Monitor Probe')).toBeVisible();
    await expect(lowStockCard.getByText('0/10')).toBeVisible();
    await navigateSidebar(page, 'Notifications');
    await expect(page.getByText('Out of Stock: Threshold Monitor Probe').first()).toBeVisible();

    // Return to Inventory and verify exact reorder threshold (10 == 10 -> Low Stock), Critical (3 -> Critical), Normal (11 -> In Stock)
    await navigateSidebar(page, 'Inventory');
    await page.locator('tr', { hasText: skuThresh }).getByTitle('Edit').click();
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('10');
    await page.locator('form button').last().click();
    await expect(page.locator('tr', { hasText: skuThresh }).getByText('Low Stock', { exact: true })).toBeVisible();

    await page.locator('tr', { hasText: skuThresh }).getByTitle('Edit').click();
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('3');
    await page.locator('form button').last().click();
    await expect(page.locator('tr', { hasText: skuThresh }).getByText('Critical', { exact: true })).toBeVisible();

    await page.locator('tr', { hasText: skuThresh }).getByTitle('Edit').click();
    await page.locator('div:has(> label:has-text("Current Stock")) input').fill('11');
    await page.locator('form button').last().click();
    await expect(page.locator('tr', { hasText: skuThresh }).getByText('In Stock', { exact: true })).toBeVisible();

    // Dashboard clears Threshold Monitor Probe from Low Stock Alerts once back In Stock
    await navigateSidebar(page, 'Dashboard');
    const lowStockCardAfter = page.locator('div.bg-white', { has: page.getByRole('heading', { name: 'Low Stock Alerts' }) });
    await expect(lowStockCardAfter.getByText('Threshold Monitor Probe')).toHaveCount(0);
    await navigateSidebar(page, 'Inventory');
    page.once('dialog', (d) => d.accept());
    await page.locator('tr', { hasText: skuThresh }).getByTitle('Delete').click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (2)' })).toBeVisible();

    // DEF-001: Duplicate same-tenant SKU rejected with HTTP 409 Conflict (create & edit, case-insensitive)
    runtimeMonitor.allowExpectedHttpError('/api/inventory', [409]);
    runtimeMonitor.allowExpectedConsolePattern(/409|Conflict/i);
    await page.getByRole('button', { name: 'Add Product' }).first().click();
    await page.getByPlaceholder('e.g. Enterprise Suite Pro').fill('Duplicate SKU Attempt');
    await page.getByPlaceholder('ESP-001').fill(`  ${sku1.toLowerCase()}  `);
    const [dupCreateRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/inventory') && r.request().method() === 'POST'),
      page.locator('form button').last().click(),
    ]);
    expect(dupCreateRes.status()).toBe(409);
    await expect(page.getByText(/already exists|conflict|duplicate/i).first()).toBeVisible();
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByRole('heading', { name: 'Product Inventory (2)' })).toBeVisible();

    await page.locator('tr', { hasText: sku2 }).getByTitle('Edit').click();
    await page.getByPlaceholder('ESP-001').fill(sku1.toLowerCase());
    const [dupEditRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/inventory/') && r.request().method() === 'PUT'),
      page.locator('form button').last().click(),
    ]);
    expect(dupEditRes.status()).toBe(409);
    await expect(page.getByText(/already exists|conflict|duplicate/i).first()).toBeVisible();
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.locator('tr', { hasText: sku2 })).toBeVisible();

    // ── 3. Invoices Multi-Item Billing, Math, Stock Deduction, Paid, PDF & CSV ──
    await navigateSidebar(page, 'Invoices');
    await expect(page.getByRole('heading', { name: 'Invoices (0)' })).toBeVisible();

    await page.getByRole('button', { name: 'New Invoice' }).first().click();
    await expect(page.getByRole('heading', { name: 'Create New Invoice' })).toBeVisible();

    await page.locator('form select').nth(1).selectOption('Paid');
    await page.getByPlaceholder('Auto-generated if blank').fill(customInv);
    await page.getByPlaceholder('e.g. Sep 30, 2026').fill('Dec 31, 2026');

    // Line item 1: sku1 qty 2 -> 2 * 10000 = 20000
    await page.locator('div.p-3.bg-white select').first().selectOption({ label: 'Cloud Analytics Seat (Stock: 20)' });
    await page.locator('div.p-3.bg-white input[type="number"]').first().fill('2');

    // Add second line item: sku2 qty 3 -> 3 * 2000 = 6000
    await page.locator('form button:has-text("Add Product")').click();
    await page.locator('div.p-3.bg-white select').nth(1).selectOption({ label: 'Edge Gateway Hardware (Stock: 15)' });
    await page.locator('div.p-3.bg-white input[type="number"]').nth(1).fill('3');

    // Tax 10% (+2600), Discount 600 -> 26000 + 2600 - 600 = 28000
    await page.locator('div:has(> label:has-text("Tax Rate (%)")) input').fill('10');
    await page.locator('div:has(> label:has-text("Discount (₹)")) input').fill('600');
    await expect(page.getByText('₹28,000')).toBeVisible();

    await page.getByRole('button', { name: 'Save Invoice & Deduct Stock' }).click();
    await expect(page.getByRole('heading', { name: 'Invoices (1)' })).toBeVisible();
    await expect(page.getByRole('cell', { name: customInv, exact: true })).toBeVisible();

    // Verify Inventory stock deducted (20 -> 18, 15 -> 12)
    await navigateSidebar(page, 'Inventory');
    await expect(page.locator('tr', { hasText: sku1 }).getByRole('cell', { name: '18', exact: true })).toBeVisible();
    await expect(page.locator('tr', { hasText: sku2 }).getByRole('cell', { name: '12', exact: true })).toBeVisible();

    // Return to Invoices, test Pending -> Mark as Paid, PDF download, CSV export, and AI Generate
    await navigateSidebar(page, 'Invoices');
    await page.locator('tr', { hasText: customInv }).click();
    await expect(page.getByRole('heading', { name: 'Invoice Details' })).toBeVisible();

    // Download PDF & verify %PDF- header bytes
    const [pdfDownload] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Download PDF' }).last().click(),
    ]);
    const pdfPath = await pdfDownload.path();
    expect(pdfPath).toBeTruthy();
    const pdfBytes = fs.readFileSync(pdfPath!);
    expect(pdfBytes.subarray(0, 5).toString('utf8')).toBe('%PDF-');
    expect(pdfBytes.length).toBeGreaterThan(1000);
    const stdPdfText = extractPdfStreamsText(pdfBytes);
    expect(stdPdfText).toContain('GST / Tax (10%):');
    expect(stdPdfText).toContain('+ INR 2,600.00');
    expect(stdPdfText).toContain('- INR 600.00');
    expect(stdPdfText).toContain('INR 28,000.00');

    // AI Generate Draft Invoice
    await page.getByRole('button', { name: 'AI Generate' }).click();
    await expect(page.getByRole('heading', { name: 'Invoices (2)' })).toBeVisible({ timeout: 10000 });

    // Open AI generated invoice details explicitly via View button (never toggles preview off) and Mark as Paid
    const aiRow = page.locator('tbody tr').filter({ hasText: 'Draft' }).first();
    await aiRow.getByTitle('View').click();
    await page.getByRole('button', { name: 'Mark as Paid' }).click();
    await expect(page.locator('tbody tr').filter({ hasText: 'Draft' })).toHaveCount(0);

    // Export CSV download
    const [csvDownload] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Export CSV' }).click(),
    ]);
    const csvPath = await csvDownload.path();
    const csvContent = fs.readFileSync(csvPath!, 'utf8');
    expect(csvContent).toContain(customInv);

    // DEF-004: Zero-tax (0%) invoice preserves 0% tax in UI Preview and generated PDF (never defaults to 18%)
    const zeroTaxInv = `INV-ZERO-${uniqueId('Z').slice(-5).toUpperCase()}`;
    await page.getByRole('button', { name: 'New Invoice' }).first().click();
    await page.locator('form select').nth(1).selectOption('Pending');
    await page.getByPlaceholder('Auto-generated if blank').fill(zeroTaxInv);
    await page.locator('div:has(> label:has-text("Tax Rate (%)")) input').fill('0');
    await page.locator('div:has(> label:has-text("Discount (₹)")) input').fill('0');
    await page.getByRole('button', { name: 'Save Invoice & Deduct Stock' }).click();
    await expect(page.getByRole('heading', { name: 'Invoices (3)' })).toBeVisible();

    await page.locator('tr', { hasText: zeroTaxInv }).getByTitle('View').click();
    await expect(page.getByText('Tax (0%)')).toBeVisible();
    await expect(page.getByText('+₹0')).toBeVisible();
    await expect(page.getByText('Tax (18%)')).toHaveCount(0);

    const [zeroPdfDownload] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Download PDF' }).last().click(),
    ]);
    const zeroPdfBytes = fs.readFileSync((await zeroPdfDownload.path())!);
    expect(zeroPdfBytes.subarray(0, 5).toString('utf8')).toBe('%PDF-');
    const zeroPdfText = extractPdfStreamsText(zeroPdfBytes);
    expect(zeroPdfText).toContain('GST / Tax (0%):');
    expect(zeroPdfText).toContain('+ INR 0.00');
    expect(zeroPdfText).toContain('INR 10,000.00');
    expect(zeroPdfText).not.toContain('GST / Tax (18%)');

    page.once('dialog', (d) => d.accept());
    await page.locator('tr', { hasText: zeroTaxInv }).getByTitle('Delete').click();
    await expect(page.getByRole('heading', { name: 'Invoices (2)' })).toBeVisible();

    // Create & delete a disposable pending invoice
    await page.getByRole('button', { name: 'New Invoice' }).first().click();
    await page.getByPlaceholder('Auto-generated if blank').fill('INV-DEL-TEST');
    await page.getByRole('button', { name: 'Save Invoice & Deduct Stock' }).click();
    await expect(page.getByRole('heading', { name: 'Invoices (3)' })).toBeVisible();
    page.once('dialog', (d) => d.accept());
    await page.locator('tr', { hasText: 'INV-DEL-TEST' }).getByTitle('Delete').click();
    await expect(page.getByRole('heading', { name: 'Invoices (2)' })).toBeVisible();

    // DEF-008: Deleting linked customer or product is blocked with HTTP 409 & clear frontend error banner
    runtimeMonitor.allowExpectedHttpError(/\/api\/(customers|inventory)\/\d+$/, [409]);
    await navigateSidebar(page, 'Customers');
    page.once('dialog', (d) => d.accept());
    const [delCustRes] = await Promise.all([
      page.waitForResponse((r) => /\/api\/customers\/\d+$/.test(r.url()) && r.request().method() === 'DELETE'),
      page.locator('tr', { hasText: 'Aarav Mehta' }).getByTitle('Delete').click(),
    ]);
    expect(delCustRes.status()).toBe(409);
    await expect(page.getByRole('alert').getByText(/Cannot delete customer|existing invoices/i)).toBeVisible();
    await expect(page.locator('tr', { hasText: 'Aarav Mehta' })).toBeVisible();

    await navigateSidebar(page, 'Inventory');
    page.once('dialog', (d) => d.accept());
    const [delProdRes] = await Promise.all([
      page.waitForResponse((r) => /\/api\/inventory\/\d+$/.test(r.url()) && r.request().method() === 'DELETE'),
      page.locator('tr', { hasText: sku1 }).getByTitle('Delete').click(),
    ]);
    expect(delProdRes.status()).toBe(409);
    await expect(page.getByRole('alert').getByText(/Cannot delete product|existing invoices/i)).toBeVisible();
    await expect(page.locator('tr', { hasText: sku1 })).toBeVisible();

    // ── 4. Dashboard KPI, Charts & Reload Persistence Verification ───────────────
    await navigateSidebar(page, 'Dashboard');
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect(page.getByText('No revenue data recorded')).toHaveCount(0);
    await expect(page.getByText('Mehta Labs Pvt Ltd').first()).toBeVisible();

    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect(page.getByText('No revenue data recorded')).toHaveCount(0);

    runtimeMonitor.assertZeroUnexpectedErrors();
  });
});
