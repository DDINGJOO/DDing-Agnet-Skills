// Workflow 가 없는 도구에서 harness.js 와 analyze.js 를 돌린다. 저장한 응답으로 처음부터 다시 재생하고,
// 답이 없는 요청을 모아 돌려준다. 여기서 모델을 부르거나 글을 고치지 않는다.
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { isDeepStrictEqual } from 'node:util'

// needed: 시작하기 전에 있어야 할 파일. written: 이 단계의 응답을 받아들이기 전에 있어야 할 파일. phase 이름은 두 스크립트의 것과 맞춘다
const STAGES = {
  write: { script: 'harness.js', prefix: '', units: 'posts', needed: post => post.mode !== 'new' && post.path, written: (post, phase) => post.mode === 'new' && phase === '초안' && post.path },
  analyze: { script: 'analyze.js', prefix: 'analyze-', units: 'projects', needed: project => project.known, written: (project, phase, answer) => phase === '정리' && answer.written && project.out },
}
const [folder, stageName = 'write'] = process.argv.slice(2)
if (!folder || !Object.hasOwn(STAGES, stageName)) throw new Error('사용법: node codex.mjs <runDir> [write|analyze]')
const stage = STAGES[stageName]

const read = path => JSON.parse(readFileSync(path, 'utf8'))
const write = (path, data) => writeFileSync(path, JSON.stringify(data, null, 2) + '\n', { mode: 0o600 })
function requireFile(path) {
  const file = statSync(path, { throwIfNoEntry: false })
  if (!file?.isFile() || !file.size) throw new Error(`파일이 없거나 비었다: ${path}`)
}

// 두 스크립트가 쓰는 JSON Schema 만 다룬다. 빠진 값이나 문자열로 적은 참·거짓을 통과로 바꾸지 않는다.
function validate(value, schema, path) {
  const fail = () => { throw new Error(`${path}: ${schema.enum?.join('|') || schema.type} 이어야 한다`) }
  switch (schema.type) {
    case 'object':
      if (!value || typeof value !== 'object' || Array.isArray(value)) fail()
      for (const key of schema.required) validate(value[key], schema.properties[key], `${path}.${key}`)
      for (const key of Object.keys(value)) if (!Object.hasOwn(schema.properties, key)) throw new Error(`${path}: 모르는 항목 ${key}`)
      break
    case 'array':
      if (!Array.isArray(value) || value.length < schema.minItems || value.length > schema.maxItems) fail()
      value.forEach((item, i) => validate(item, schema.items, `${path}[${i}]`))
      break
    case 'integer':
      if (!Number.isInteger(value)) fail()
      break
    case 'string':
    case 'boolean':
      if (typeof value !== schema.type || (schema.enum && !schema.enum.includes(value))) fail()
      break
    default: throw new Error(`다루지 않는 형식이다: ${path}`)
  }
}

const skill = realpathSync(new URL('../', import.meta.url))
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const run = new AsyncFunction('agent', 'parallel', 'pipeline', 'log', 'args',
  readFileSync(new URL(`../${stage.script}`, import.meta.url), 'utf8').replace('export const meta', 'const meta'))

// 답을 기다리는 단위는 그 자리에서 멈춘다. 일부 답만으로 다음 요청을 만들면 나중에 요청이 달라진다.
const WAITING = Symbol('waiting')
const parallel = async tasks => {
  const done = await Promise.allSettled(tasks.map(task => task()))
  const failed = done.filter(d => d.status === 'rejected').map(d => d.reason)
  if (failed.length) throw failed.find(reason => reason !== WAITING) ?? WAITING
  return done.map(d => d.value)
}
const pipeline = (items, fn) => Promise.all(items.map(item => fn(item)))

const dir = realpathSync(folder), at = name => join(dir, `${stage.prefix}${name}.json`)
const result = at('result'), saved = at('codex-input')
const original = existsSync(saved) ? read(saved) : null
if (original?.runDir === dir) rmSync(result, { force: true })
else if (existsSync(result)) throw new Error('다른 방식으로 만든 결과가 있다. 새 폴더에서 시작한다')
const args = read(at('args')), units = args[stage.units]
if (args.skill !== skill) throw new Error('설치 경로가 바뀌었다. harness.py 로 새 폴더에 등록한다')
if (args.runDir !== dir || !units?.length) throw new Error('harness.py 로 먼저 등록한다')
if (!original) write(saved, args)
else if (!isDeepStrictEqual(args, original)) throw new Error('입력이 바뀌었다. 새 폴더에 등록한다')

const pending = []
const results = await Promise.all(units.map(async unit => {
  const needed = stage.needed(unit)
  if (needed) requireFile(needed)
  let step = 0
  const agent = async (prompt, { label, phase, schema }) => {
    // 폴더 이름에 단계나 회차가 드러나지 않게 한다. 비평가와 채점자는 몇 번째 원고인지 몰라야 한다.
    const key = createHash('sha256').update(JSON.stringify([stageName, unit.id, ++step])).digest('hex').slice(0, 20)
    const job = join(dir, 'jobs', key), request = join(job, 'request.json'), response = join(job, 'response.json')
    if (!existsSync(request)) {
      if (existsSync(response)) throw new Error(`${label}: 요청 없이 응답만 있다. 새 폴더에서 시작한다`)
      mkdirSync(job, { recursive: true, mode: 0o700 })
      write(request, { prompt, schema })
    } else if (!isDeepStrictEqual(read(request), { prompt, schema })) {
      throw new Error(`${label}: 요청이 바뀌었다. 새 폴더에서 시작한다`)
    }
    if (!existsSync(response)) {
      pending.push({ label, request, response })
      throw WAITING
    }
    const value = read(response), written = stage.written(unit, phase, value)
    validate(value, schema, response)
    if (written) requireFile(written)
    return value
  }
  try {
    return (await run(agent, parallel, pipeline, () => {}, { ...args, [stage.units]: [unit] }))[0]
  } catch (reason) {
    if (reason !== WAITING) throw reason
  }
}))

if (!pending.length) write(result, results)
console.log(JSON.stringify({ pending, result: pending.length ? null : result }, null, 2))
