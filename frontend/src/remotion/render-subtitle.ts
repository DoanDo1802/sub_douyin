import { bundle } from '@remotion/bundler'
import { getCompositions, renderMedia } from '@remotion/renderer'
import { mkdir, readFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { z } from 'zod'

import { subtitlePresets } from './types'

const captionSchema = z.object({
  text: z.string(),
  startMs: z.number(),
  endMs: z.number(),
  timestampMs: z.number().nullable(),
  confidence: z.number().nullable(),
})

const payloadSchema = z.object({
  videoSrc: z.string().min(1),
  captions: z.array(captionSchema),
  preset: z.enum(subtitlePresets),
  width: z.number().int().positive(),
  height: z.number().int().positive(),
  durationInSeconds: z.number().positive(),
  fps: z.number().int().positive(),
  outputPath: z.string().min(1),
})

const payloadPath = process.argv[2]

if (!payloadPath) {
  throw new Error('Usage: npm run remotion:render-subtitle -- /path/to/payload.json')
}

const payload = payloadSchema.parse(JSON.parse(await readFile(payloadPath, 'utf8')))
await mkdir(dirname(payload.outputPath), { recursive: true })

const entryPoint = resolve('src/remotion/index.ts')
const serveUrl = await bundle({ entryPoint })
const compositions = await getCompositions(serveUrl, { inputProps: payload })
const composition = compositions.find((item) => item.id === 'SubtitledVideo')

if (!composition) {
  throw new Error('Composition SubtitledVideo not found')
}

await renderMedia({
  composition,
  serveUrl,
  codec: 'h264',
  outputLocation: payload.outputPath,
  inputProps: payload,
  overwrite: true,
})

console.log(`Rendered subtitled video: ${payload.outputPath}`)
