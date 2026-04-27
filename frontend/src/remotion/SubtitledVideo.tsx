import { Video } from '@remotion/media'
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion'

import { activeCaption, splitCaptionText } from './captionLayout'
import type { SubtitlePreset, SubtitledVideoProps } from './types'

const presetStyles: Record<SubtitlePreset, { container: React.CSSProperties; text: React.CSSProperties; fontScale: number }> = {
  classic: {
    container: {
      background: 'rgba(0,0,0,0.78)',
    },
    text: {
      color: '#ffffff',
      fontWeight: 700,
    },
    fontScale: 0.0268,
  },
  'bold-yellow': {
    container: {
      background: '#FFE24A',
    },
    text: {
      color: '#111111',
      fontWeight: 900,
    },
    fontScale: 0.0293,
  },
  cinema: {
    container: {
      background: 'rgba(24,24,24,0.85)',
    },
    text: {
      color: '#F8F3DB',
      fontWeight: 800,
      letterSpacing: '0.2px',
    },
    fontScale: 0.028,
  },
}

export function SubtitledVideo({ videoSrc, captions, preset }: SubtitledVideoProps) {
  const frame = useCurrentFrame()
  const { fps, height } = useVideoConfig()
  const timeMs = (frame / fps) * 1000
  const caption = activeCaption(captions, timeMs)
  const lines = caption ? splitCaptionText(caption.text) : []
  const cueStartFrame = caption ? Math.round((caption.startMs / 1000) * fps) : frame
  const progress = frame - cueStartFrame
  const entrance = spring({ frame: Math.max(0, progress), fps, config: { damping: 18, stiffness: 180 } })
  const opacity = interpolate(progress, [0, 4], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  const style = presetStyles[preset] ?? presetStyles['bold-yellow']
  const fontSize = Math.max(22, Math.round(height * style.fontScale))
  const resolvedVideoSrc = videoSrc.startsWith('/remotion-media/')
    ? staticFile(videoSrc.slice(1))
    : videoSrc

  return (
    <AbsoluteFill style={{ backgroundColor: '#000' }}>
      <Video src={resolvedVideoSrc} objectFit="cover" style={{ width: '100%', height: '100%' }} />
      {caption && lines.length > 0 ? (
        <AbsoluteFill
          style={{
            alignItems: 'center',
            justifyContent: 'flex-end',
            paddingBottom: `${Math.round(height * 0.2)}px`,
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              maxWidth: '82%',
              borderRadius: 22,
              opacity,
              padding: '12px 20px',
              transform: `scale(${0.94 + entrance * 0.06}) translateY(${(1 - entrance) * 18}px)`,
              boxShadow: '0 4px 14px rgba(0,0,0,0.20)',
              ...style.container,
            }}
          >
            {lines.map((line, index) => (
              <div
                key={`${caption.startMs}-${index}-${line}`}
                style={{
                  fontFamily: 'Inter, Montserrat, Arial, sans-serif',
                  fontSize,
                  lineHeight: 1.16,
                  textAlign: 'center',
                  ...style.text,
                }}
              >
                {line}
              </div>
            ))}
          </div>
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  )
}
