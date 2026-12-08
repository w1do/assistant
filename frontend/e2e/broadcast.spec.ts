import { expect, test } from '@playwright/test'

import { installApiMocks } from './helpers/api'

test('рассылка по тегу с подтверждением и прогрессом', async ({ page }) => {
  const state = await installApiMocks(page)

  await page.goto('/login')
  await page.getByLabel('Email').fill('anna@company.ru')
  await page.getByLabel('Пароль').fill('password123')
  await page.getByRole('button', { name: 'Войти' }).click()
  await page.waitForURL('**/workspaces')

  await page.getByRole('link', { name: 'Открыть проект Поддержка клиентов' }).click()
  await page.waitForURL('**/workspaces/w-1')

  await page.getByRole('link', { name: 'Открыть ассистента Помощник магазина' }).click()
  await page.waitForURL('**/workspaces/w-1/assistants/a-1')

  await page.getByRole('button', { name: 'Ещё' }).click()
  await expect(page.getByRole('menuitem', { name: 'Реактивация' })).toBeVisible()
  await page.keyboard.press('Escape')

  await page.getByRole('tab', { name: 'Рассылки' }).click()
  await expect(page.getByText('История рассылок')).toBeVisible()

  await page.getByLabel('Сегмент').click()
  await page.getByRole('option', { name: 'vip (3)' }).click()
  await expect(page.getByText('3 получателя')).toBeVisible()

  await page.getByLabel('Текст рассылки').fill('Новая коллекция уже в магазине!')
  await page.getByRole('button', { name: 'Отправить рассылку' }).click()

  const confirm = page.getByRole('dialog')
  await expect(confirm.getByText(/получат/)).toBeVisible()
  await confirm.getByRole('button', { name: 'Запустить' }).click()

  await expect(page.getByText('Рассылка запущена')).toBeVisible()
  await expect(page.getByText('В очереди').first()).toBeVisible()
  await expect(page.getByText('0 из 3')).toBeVisible()

  expect(state.createBroadcastBody).toMatchObject({
    tag: 'vip',
    text: 'Новая коллекция уже в магазине!',
  })
})
