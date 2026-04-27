import type { Caption } from '@remotion/captions'

export const subtitlePresets = ['classic', 'bold-yellow', 'cinema'] as const

export type SubtitlePreset = (typeof subtitlePresets)[number]

export type SubtitledVideoProps = {
  videoSrc: string
  captions: Caption[]
  preset: SubtitlePreset
  width: number
  height: number
  durationInSeconds: number
  fps: number
}

export type RenderPayload = SubtitledVideoProps & {
  outputPath: string
}
