import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from '../src/App'
import SkillFelixStudio from '../src/SkillFelixStudio'
import TeamSettings from '../src/TeamSettings'
import Integrations from '../src/Integrations'
import Operations from '../src/Operations'

afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear() })
beforeEach(() => { sessionStorage.clear() })

test('login failure is visible and password is not stored', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ status: 401, ok: false, json: async () => ({ detail: 'Invalid credentials' }) })))
  render(<App />)
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'incorrect' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in →' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(sessionStorage.getItem('automation_token')).toBeNull()
})

test('HR sees permitted areas and cannot see admin or approval controls', async () => {
  sessionStorage.setItem('automation_token', 'fixture-token')
  vi.stubGlobal('fetch', vi.fn(async (path: string) => ({ status: 200, ok: true, json: async () => path === '/api/me' ? { username: 'hr', role: 'hr', permissions: ['workflows_view', 'skillfelix_view'] } : [] })))
  render(<App />)
  expect(await screen.findByText('hr · HR')).toBeTruthy()
  expect(screen.getByRole('button', { name: '▶ SkillFelix' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: /Team access/ })).toBeNull()
  expect(screen.queryByRole('button', { name: /New workflow/ })).toBeNull()
  expect(screen.queryByRole('button', { name: /Integrations/ })).toBeNull()
})

test('admin can choose workflow fields and submit exact source', async () => {
  sessionStorage.setItem('automation_token', 'fixture-token')
  const calls: { path: string; body?: string }[] = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, options?: RequestInit) => {
    calls.push({ path, body: options?.body as string })
    const data = path === '/api/me' ? { username: 'admin', role: 'admin', permissions: [] } : options?.method === 'POST' ? { id: 'test-run', kind: 'linkedin', account_id: 'default', state: 'queued', stage: 'prepare', request: {}, result: null, error: null, approval: null, created_at: new Date().toISOString() } : []
    return { status: 200, ok: true, json: async () => data }
  }))
  render(<App />)
  await screen.findByText('admin · ADMIN')
  fireEvent.click(screen.getAllByRole('button', { name: /New workflow/ })[0])
  fireEvent.click(screen.getByRole('button', { name: /LinkedIn draft Create a post/ }))
  fireEvent.change(screen.getByLabelText('Post topic'), { target: { value: 'Timing closure' } })
  fireEvent.click(screen.getByRole('button', { name: 'Start workflow →' }))
  await waitFor(() => expect(calls.some(call => call.path === '/api/runs' && call.body?.includes('Timing closure'))).toBe(true))
})

test('SkillFelix start sends only the authorized synthetic source', async () => {
  const api = vi.fn(async () => ({ id: 'pilot', kind: 'skillfelix', state: 'queued', result: null, error: null, created_at: new Date().toISOString() }))
  render(<SkillFelixStudio api={api as never} runs={[]} canCreate onCreated={() => {}} onOpen={() => {}} />)
  fireEvent.click(screen.getByRole('button', { name: '＋ Run synthetic pilot' }))
  await waitFor(() => expect(api).toHaveBeenCalledOnce())
  const body = JSON.parse(api.mock.calls[0][1].body)
  expect(body.kind).toBe('skillfelix')
  expect(body.data.rights).toBe('synthetic_demo')
  expect(body.data.source_text).toContain('Synthetic teaching sample only')
})

test('SkillFelix viewer has no create control without permission', () => {
  render(<SkillFelixStudio api={vi.fn() as never} runs={[]} canCreate={false} onCreated={() => {}} onOpen={() => {}} />)
  expect(screen.queryByRole('button', { name: '＋ Run synthetic pilot' })).toBeNull()
})

test('team creation sends selected permissions and displays one-time TOTP setup', async () => {
  const api = vi.fn(async (_path: string, options?: RequestInit) => options?.method === 'POST' ? { username: 'hr', role: 'hr', permissions: ['workflows_view'], active: true, totp_secret: 'TESTSETUPKEY' } : [])
  render(<TeamSettings api={api as never} />)
  fireEvent.change(screen.getByLabelText('Temporary password'), { target: { value: 'testing-password-123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create HR login' }))
  expect(await screen.findByText('TESTSETUPKEY')).toBeTruthy()
  const call = api.mock.calls.find(item => item[1]?.method === 'POST')
  expect(JSON.parse(call![1]!.body as string).permissions).toContain('workflows_view')
  expect((screen.getByLabelText('Temporary password') as HTMLInputElement).value).toBe('')
})

test('integration panel reports unconnected providers and keeps HR key controls hidden', async () => {
  const api = vi.fn(async (path: string) => path.endsWith('/host') ? { checked_at: null, codex: {}, claude: {}, agent_reach: {}, rea: {} } : [{ id: 'openai', name: 'OpenAI API', model: 'model', connected: false, mode: 'API key', docs: 'https://platform.openai.com/api-keys' }])
  render(<Integrations api={api as never} admin={false} />)
  expect(await screen.findByText('Not connected')).toBeTruthy()
  expect(screen.queryByPlaceholderText('Paste provider API key')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Connect' })).toBeNull()
})

test('Operations shows recorded checks rather than claiming unexecuted checks passed', async () => {
  const api = vi.fn(async (path: string) => path === '/api/health' ? { status: 'ok' } : { result: 'failed', checks: [{ name: 'https_database_health', result: 'passed' }], error: 'video_mp4', started_at: null, finished_at: null })
  render(<Operations api={api as never} />)
  expect(await screen.findByText('https database health')).toBeTruthy()
  expect(screen.getByText('video_mp4')).toBeTruthy()
  expect(screen.getByText('failed')).toBeTruthy()
})

test('Agent Reach research submits the query and shows queued status', async () => {
  const api = vi.fn(async (path: string, options?: RequestInit) => path === '/api/research' && options?.method === 'POST' ? { id: 'research-job', state: 'queued' } : path.endsWith('/host') ? { checked_at: null, codex: {}, claude: {}, agent_reach: {}, rea: {} } : [])
  render(<Integrations api={api as never} admin canResearch />)
  fireEvent.change(screen.getByLabelText('Research query'), { target: { value: 'VLSI content automation' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search public sources' }))
  expect(await screen.findByText(/queued on Linux/)).toBeTruthy()
  const call = api.mock.calls.find(item => item[0] === '/api/research')
  expect(JSON.parse(call![1]!.body as string).query).toBe('VLSI content automation')
})

test('sign out removes the prior operator data from the screen and session', async () => {
  sessionStorage.setItem('automation_token', 'fixture-token')
  const run = { id: 'private-run', kind: 'linkedin', account_id: 'private-workspace', state: 'queued', created_at: new Date().toISOString(), result: null }
  vi.stubGlobal('fetch', vi.fn(async (path: string) => ({ status: 200, ok: true, json: async () => path === '/api/me' ? { username: 'admin', role: 'admin', permissions: [] } : [run] })))
  render(<App />)
  expect(await screen.findByText(/private-workspace/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(screen.getByRole('button', { name: 'Sign in →' })).toBeTruthy()
  expect(screen.queryByText(/private-workspace/)).toBeNull()
  expect(sessionStorage.getItem('automation_token')).toBeNull()
})
