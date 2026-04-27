import { Composition, type CalculateMetadataFunction } from 'remotion'

import { SubtitledVideo } from './SubtitledVideo'
import type { SubtitledVideoProps } from './types'

const defaultProps: SubtitledVideoProps = {
  videoSrc: '',
  captions: [],
  preset: 'bold-yellow',
  width: 1080,
  height: 1920,
  durationInSeconds: 10,
  fps: 30,
}

const calculateMetadata: CalculateMetadataFunction<SubtitledVideoProps> = ({ props }) => {
  return {
    durationInFrames: Math.max(1, Math.ceil(props.durationInSeconds * props.fps)),
    width: props.width,
    height: props.height,
    fps: props.fps,
  }
}

export const RemotionRoot = () => {
  return (
    <Composition
      id="SubtitledVideo"
      component={SubtitledVideo}
      durationInFrames={300}
      fps={30}
      width={1080}
      height={1920}
      defaultProps={defaultProps}
      calculateMetadata={calculateMetadata}
    />
  )
}
