import { expect, test } from '@playwright/test'

import { installApiMocks } from './helpers/api'

test('мастер создания ассистента: 5 шагов и тест-чат', async ({ page }) => {
  const state = await installApiMocks(page)

  await page.goto('/login')
  await page.getByLabel('Email').fill('anna@company.ru')
  await page.getByLabel('Пароль').fill('password123')
  await page.getByRole('button', { name: 'Войти' }).click()
  await page.waitForURL('**/workspaces')

  await page.getByRole('link', { name: 'Открыть проект Поддержка клиентов' }).click()
  await page.waitForURL('**/workspaces/w-1')
  await expect(page.getByText('Помощник магазина')).toBeVisible()

  await page.getByRole('button', { name: 'Создать ассистента' }).first().click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('Новый ассистент · Основное')).toBeVisible()

  await page.getByLabel('Название ассистента').fill('Помощник магазина')
  await dialog.getByRole('button', { name: 'Далее' }).click()
  await expect(dialog.getByText('Новый ассистент · Подключение')).toBeVisible()

  await page.getByLabel('Токен бота').fill('123456789:AAH-abcdefghijklmnopqrstuvwxyz12345')
  await dialog.getByRole('button', { name: 'Проверить' }).click()
  await expect(dialog.getByText(/Токен принят Telegram/)).toBeVisible()
  await dialog.getByRole('button', { name: 'Далее' }).click()
  await expect(dialog.getByText('Новый ассистент · Личность')).toBeVisible()

  await dialog.getByRole('button', { name: 'FAQ' }).click()
  await dialog.getByRole('button', { name: 'Создать ассистента' }).click()
  await expect(dialog.getByText('Новый ассистент · База знаний')).toBeVisible()

  await dialog.getByRole('button', { name: 'Пропустить' }).click()
  await expect(dialog.getByText('Новый ассистент · Тест')).toBeVisible()

  await page.getByLabel('Сообщение ассистенту').fill('Сколько стоит доставка?')
  await dialog.getByRole('button', { name: 'Отправить', exact: true }).click()
  await expect(dialog.getByText(/Доставка бесплатная/)).toBeVisible()
  await expect(dialog.getByText('guide.pdf', { exact: false })).toBeVisible()

  await dialog.getByRole('button', { name: 'Завершить' }).click()
  await page.waitForURL('**/workspaces/w-1/assistants/a-1')
  await expect(page.getByRole('heading', { name: 'Помощник магазина' })).toBeVisible()

  expect(state.createAssistantBody).toMatchObject({
    name: 'Помощник магазина',
    bot_token: '123456789:AAH-abcdefghijklmnopqrstuvwxyz12345',
    tone: 'friendly',
    language: 'ru',
  })
})
