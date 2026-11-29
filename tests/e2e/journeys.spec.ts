import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';

const databasePath = '/tmp/budget-ui-playwright.sqlite3';

function seed(data: {
  accountName: string;
  accountId: string;
  transactions?: Array<{ id: string; date: string; amount: number; description: string }>;
  categories?: string[];
}): number[] {
  const script = String.raw`
import json, sys
from budget.balances_db import _connect
data = json.loads(sys.argv[1])
db = _connect(${JSON.stringify(databasePath)})
try:
    db.execute("INSERT INTO accounts (id, name) VALUES (?, ?)", (data["accountId"], data["accountName"]))
    category_ids = []
    for name in data.get("categories", []):
        cursor = db.execute("INSERT INTO categories (name) VALUES (?)", (name,))
        category_ids.append(cursor.lastrowid)
    for transaction in data.get("transactions", []):
        db.execute("INSERT INTO transactions (account_id, transaction_id, posted_date, amount, description) VALUES (?, ?, ?, ?, ?)", (data["accountId"], transaction["id"], transaction["date"], transaction["amount"], transaction["description"]))
    db.commit()
    print(json.dumps(category_ids))
finally:
    db.close()
`;
  const result = execFileSync('uv', ['run', '--no-sync', 'python', '-c', script, JSON.stringify(data)], {
    encoding: 'utf8',
    env: { ...process.env, BUDGET_DB_PATH: databasePath, UV_CACHE_DIR: '/tmp/uv-cache' },
  });
  return JSON.parse(result) as number[];
}

function accountData(label: string) {
  const id = randomUUID();
  return { id, name: `${label} ${id.slice(0, 8)}` };
}

test('monthly overview opens the matching transaction activity', async ({ page }) => {
  const account = accountData('Overview account');
  const description = `Overview purchase ${randomUUID()}`;
  seed({
    accountId: account.id,
    accountName: account.name,
    transactions: [
      { id: randomUUID(), date: '2026-02-12', amount: -42.5, description },
      { id: randomUUID(), date: '2026-02-01', amount: 2500, description: `Paycheck ${randomUUID()}` },
    ],
  });

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Budget Overview' })).toBeVisible();
  const monthLink = page.getByRole('link', { name: '2026-02' });
  await expect(monthLink).toBeVisible();
  await monthLink.click();

  await expect(page).toHaveURL(/\/transactions\?month=2026-02/);
  await expect(page.getByText(description)).toBeVisible();
  await expect(page.getByText('Total spend: $42.50')).toBeVisible();
});

test('a manual category change is saved and can be reset to automatic', async ({ page }) => {
  const account = accountData('Category account');
  const description = `Unusual purchase ${randomUUID()}`;
  const [categoryId] = seed({
    accountId: account.id,
    accountName: account.name,
    categories: [`Test category ${randomUUID()}`],
    transactions: [{ id: randomUUID(), date: '2026-03-10', amount: -18, description }],
  });
  await page.goto('/transactions');
  const row = page.getByRole('row').filter({ hasText: description });
  await row.getByLabel(`Category for ${description}`).selectOption(String(categoryId));
  await expect(row.getByText('Manual')).toBeVisible();
  await expect(row.getByRole('button', { name: 'Reset to Auto' })).toBeVisible();
  await row.getByRole('button', { name: 'Reset to Auto' }).click();
  await expect(row.getByText('Manual')).toHaveCount(0);
});

test('creating a description rule categorizes matching transactions', async ({ page }) => {
  const account = accountData('Rules account');
  const merchant = `Corner Market ${randomUUID()}`;
  const description = `${merchant} #123`;
  const [categoryId] = seed({
    accountId: account.id,
    accountName: account.name,
    categories: [`Rule category ${randomUUID()}`],
    transactions: [{ id: randomUUID(), date: '2026-04-06', amount: -27, description }],
  });
  await page.goto(`/rules?category_id=${categoryId}`);
  const addRule = page.locator('form.rule-add');
  await addRule.getByLabel('Rule name').fill('Market purchases');
  await addRule.getByLabel('Criterion').selectOption('description');
  await addRule.getByLabel('Description', { exact: true }).fill(merchant);
  await addRule.getByRole('button', { name: 'Add rule' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Rule saved.' })).toHaveText('Rule saved.');

  await page.goto('/transactions');
  const row = page.getByRole('row').filter({ hasText: description });
  await expect(row.getByLabel(`Category for ${description}`)).toHaveValue(String(categoryId));
  await expect(row.getByText('Manual')).toHaveCount(0);
});

test('a newly created account can be assigned an owner', async ({ page }) => {
  const account = accountData('New account');
  const owner = `Household ${randomUUID().slice(0, 8)}`;

  await page.goto('/accounts');
  await page.getByLabel('Add a canonical account').fill(account.name);
  await page.getByRole('button', { name: 'Add account' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Account added.' })).toHaveText('Account added.');

  const row = page.getByRole('row').filter({ hasText: account.name });
  await row.getByLabel(`Owner for ${account.name}`).fill(owner);
  await row.getByRole('button', { name: 'Save' }).first().click();
  await expect(row.getByLabel(`Owner for ${account.name}`)).toHaveValue(owner);
});

test('a transaction can be split across categories with notes and unsplit', async ({ page }) => {
  const account = accountData('Split account');
  const groceries = `Groceries ${randomUUID().slice(0, 8)}`;
  const clothes = `Clothes ${randomUUID().slice(0, 8)}`;
  const description = `Target ${randomUUID()}`;
  const [groceriesId, clothesId] = seed({
    accountId: account.id,
    accountName: account.name,
    categories: [groceries, clothes],
    transactions: [{ id: randomUUID(), date: '2026-05-15', amount: -100, description }],
  });

  await page.goto(`/transactions?account_id=${account.id}`);
  const row = page.getByRole('row').filter({ hasText: description });
  await row.getByRole('button', { name: 'Split' }).click();

  const modal = page.locator('#splitModal');
  await expect(modal).toBeVisible();
  const splitRows = modal.locator('.split-row');
  await expect(splitRows).toHaveCount(2);

  // Fill first split and verify second split auto-calculates remaining balance ($35.00)
  await splitRows.nth(0).getByLabel('Split category').selectOption(String(groceriesId));
  await splitRows.nth(0).getByLabel('Split amount').fill('65');
  await splitRows.nth(0).getByLabel('Split note').fill('Weekly food');

  await expect(splitRows.nth(1).getByLabel('Split amount')).toHaveValue('35.00');
  await splitRows.nth(1).getByLabel('Split category').selectOption(String(clothesId));
  await splitRows.nth(1).getByLabel('Split note').fill('Kids shirt');

  await expect(modal.locator('#splitRemaining')).toHaveText('$0.00');
  await modal.getByRole('button', { name: 'Save splits' }).click();

  const updatedRow = page.getByRole('row').filter({ hasText: description });
  await expect(updatedRow.getByText('Split', { exact: true })).toBeVisible();
  await expect(updatedRow.getByText(`${groceries}: -$65.00`)).toBeVisible();
  await expect(updatedRow.getByText('Weekly food')).toBeVisible();
  await expect(updatedRow.getByText(`${clothes}: -$35.00`)).toBeVisible();
  await expect(updatedRow.getByText('Kids shirt')).toBeVisible();
  await expect(page.locator('.legend')).toContainText(`${groceries}: $65.00`);
  await expect(page.locator('.legend')).toContainText(`${clothes}: $35.00`);

  // Unsplit via Edit Split modal
  await updatedRow.getByRole('button', { name: 'Edit Split' }).click();
  await expect(modal).toBeVisible();
  await modal.getByRole('button', { name: 'Unsplit' }).click();

  const unsplitRow = page.getByRole('row').filter({ hasText: description });
  await expect(unsplitRow.getByRole('button', { name: 'Split' })).toBeVisible();
  await expect(unsplitRow.getByLabel(`Category for ${description}`)).toBeVisible();
});
