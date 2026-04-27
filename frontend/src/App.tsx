import { useMemo, useRef, useState } from 'react'

import {
  deleteSubtitleArtifacts,
  exportSubtitleVideo,
  generateSubtitle,
  getDouyinSecUserId,
  getDouyinUserPostVideos,
  getExportHistory,
  getSubtitleSegments,
  parseSingle,
  reloadDouyinCookieFromFile,
  searchDouyinVideos,
  subtitleExportFileUrl,
  subtitleFileUrl,
  updateSubtitleSegment,
} from './lib/api'
import type { DouyinSearchItem, ExportHistoryItem, StudioItem, SubtitleSegment } from './lib/types'

function parseUrls(input: string) {
  const matches = input.match(/https?:\/\/[^\s]+/g)
  return matches ?? []
}

function toStudioItem(sourceUrl: string, data: any): StudioItem {
  const awemeId = String(data.aweme_id ?? data.video_id ?? Date.now())
  const platform = data.platform ?? 'unknown'
  return {
    id: `${platform}_${awemeId}`,
    sourceUrl,
    type: data.type,
    platform,
    awemeId,
    desc: data.desc ?? '',
    author: data.author?.nickname ?? '',
    videoUrl: data.video_data?.nwm_video_url_HQ,
    previewUrl: `/api/download?url=${encodeURIComponent(sourceUrl)}&prefix=true&with_watermark=false`,
    subtitleReady: false,
  }
}

function formatTime(seconds: number) {
  const ms = Math.max(0, Math.floor(seconds * 1000))
  const hh = Math.floor(ms / 3600000)
  const mm = Math.floor((ms % 3600000) / 60000)
  const ss = Math.floor((ms % 60000) / 1000)
  const mss = ms % 1000
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}.${String(mss).padStart(3, '0')}`
}

export default function App() {
  const [input, setInput] = useState('')
  const [items, setItems] = useState<StudioItem[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [segments, setSegments] = useState<SubtitleSegment[]>([])
  const [loading, setLoading] = useState(false)
  const [showInputPanel, setShowInputPanel] = useState(false)
  const [searchKeyword, setSearchKeyword] = useState('')
  const [searching, setSearching] = useState(false)
  const [profileUrlInput, setProfileUrlInput] = useState('')
  const [profileFetchCount, setProfileFetchCount] = useState(10)
  const [profileFetching, setProfileFetching] = useState(false)
  const [profileFetchMessage, setProfileFetchMessage] = useState<string | null>(null)
  const [reloadingCookie, setReloadingCookie] = useState(false)
  const [searchResults, setSearchResults] = useState<DouyinSearchItem[]>([])
  const [searchVerifyRequired, setSearchVerifyRequired] = useState(false)
  const [cookieReloadMessage, setCookieReloadMessage] = useState<string | null>(null)
  const [generating, setGenerating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [exportHistory, setExportHistory] = useState<ExportHistoryItem[]>([])
  const [exportPreviewUrl, setExportPreviewUrl] = useState<string | null>(null)
  const [cuePreset, setCuePreset] = useState<'classic' | 'bold-yellow' | 'cinema'>('bold-yellow')
  const [currentTime, setCurrentTime] = useState(0)
  const videoRef = useRef<HTMLVideoElement | null>(null)

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  )

  const activeSegmentText = useMemo(() => {
    if (!segments.length) return ''
    const segment = segments.find((seg) => currentTime >= seg.start && currentTime <= seg.end)
    return segment?.text ?? ''
  }, [currentTime, segments])

  const overlayPresetClass = useMemo(() => {
    if (cuePreset === 'classic') {
      return 'bg-[rgba(0,0,0,0.78)] text-white'
    }
    if (cuePreset === 'cinema') {
      return 'bg-[rgba(24,24,24,0.85)] text-[#F8F3DB]'
    }
    return 'bg-[#FFE24A] text-[#111111]'
  }, [cuePreset])

  const overlayTextPresetClass = useMemo(() => {
    if (cuePreset === 'classic') {
      return 'text-[22px] font-bold'
    }
    if (cuePreset === 'cinema') {
      return 'text-[23px] font-extrabold tracking-[0.2px]'
    }
    return 'text-[24px] font-black'
  }, [cuePreset])

  async function handleParse() {
    const urls = parseUrls(input)
    if (!urls.length) {
      return
    }

    setLoading(true)
    const parsed: StudioItem[] = []

    for (const url of urls) {
      try {
        const data = await parseSingle(url)
        parsed.push(toStudioItem(url, data))
      } catch (error) {
        parsed.push({
          id: `error_${Math.random()}`,
          sourceUrl: url,
          type: 'image',
          platform: 'unknown',
          awemeId: 'N/A',
          desc: '',
          author: '',
          subtitleReady: false,
          error: String(error),
        })
      }
    }

    setItems(parsed)
    setSelectedId(parsed[0]?.id ?? null)
    setSegments([])
    setLoading(false)
  }

  async function handleReloadCookieFromFile() {
    setReloadingCookie(true)
    setCookieReloadMessage(null)
    try {
      await reloadDouyinCookieFromFile()
      setCookieReloadMessage('Cookie reloaded from cookie.txt')
      setSearchVerifyRequired(false)
    } catch (error) {
      setCookieReloadMessage('Reload cookie failed')
    } finally {
      setReloadingCookie(false)
    }
  }

  async function handleFetchProfileLatestVideos() {
    const url = profileUrlInput.trim()
    if (!url) {
      setProfileFetchMessage('Profile URL is required')
      return
    }

    const safeCount = Math.max(1, Math.min(50, Math.floor(profileFetchCount || 10)))
    setProfileFetchCount(safeCount)
    setProfileFetching(true)
    setProfileFetchMessage(null)

    try {
      const secUserId = await getDouyinSecUserId(url)
      const videos = await getDouyinUserPostVideos(secUserId, safeCount)
      setSearchResults(videos)
      setSearchVerifyRequired(false)
      setProfileFetchMessage(`Loaded ${videos.length} videos`)
    } catch (error) {
      setProfileFetchMessage('Fetch profile videos failed')
    } finally {
      setProfileFetching(false)
    }
  }

  async function handleSearchVideos() {
    const keyword = searchKeyword.trim()
    if (!keyword) {
      setSearchResults([])
      setSearchVerifyRequired(false)
      return
    }
    setSearching(true)
    try {
      const result = await searchDouyinVideos(keyword, 10)
      setSearchResults(result.items)
      setSearchVerifyRequired(result.verifyRequired)
    } catch (error) {
      setSearchResults([])
      setSearchVerifyRequired(false)
    } finally {
      setSearching(false)
    }
  }

  async function handleSelectSearchItem(item: DouyinSearchItem) {
    setLoading(true)
    try {
      const data = await parseSingle(item.share_url)
      const parsedItem = toStudioItem(item.share_url, data)
      setItems((prev) => {
        const exists = prev.some((it) => it.id === parsedItem.id)
        if (exists) {
          return prev.map((it) => (it.id === parsedItem.id ? { ...parsedItem } : it))
        }
        return [parsedItem, ...prev]
      })
      setSelectedId(parsedItem.id)
      setExportPreviewUrl(null)
      await loadSegments(parsedItem)
      if (parsedItem.type === 'video') {
        await loadExportHistory()
      }
    } catch (error) {
    } finally {
      setLoading(false)
    }
  }

  async function loadSegments(item: StudioItem) {
    if (item.type !== 'video') {
      setSegments([])
      return
    }
    const data = await getSubtitleSegments(item.platform, item.awemeId)
    setSegments(data)
    setItems((prev) =>
      prev.map((it) =>
        it.id === item.id ? { ...it, subtitleReady: data.length > 0 } : it,
      ),
    )
  }

  async function selectItem(item: StudioItem) {
    setSelectedId(item.id)
    setExportPreviewUrl(null)
    await loadSegments(item)
    if (item.type === 'video') {
      await loadExportHistory()
    }
  }

  async function handleGenerateSubtitle() {
    if (!selected || selected.type !== 'video' || !selected.videoUrl) return
    setGenerating(true)
    try {
      await generateSubtitle({
        platform: selected.platform,
        aweme_id: selected.awemeId,
        video_url: selected.videoUrl,
      })
      setItems((prev) =>
        prev.map((item) =>
          item.id === selected.id ? { ...item, subtitleReady: true, error: undefined } : item,
        ),
      )
      await loadSegments(selected)
    } catch (error) {
    } finally {
      setGenerating(false)
    }
  }

  async function handleSaveSegments() {
    if (!selected || selected.type !== 'video') return
    setSaving(true)
    try {
      for (const segment of segments) {
        await updateSubtitleSegment({
          platform: selected.platform,
          aweme_id: selected.awemeId,
          index: segment.index,
          text: segment.text,
        })
      }
      await loadSegments(selected)
    } catch (error) {
    } finally {
      setSaving(false)
    }
  }

  async function loadExportHistory() {
    setLoadingHistory(true)
    try {
      const items = await getExportHistory(30)
      setExportHistory(items)
    } catch (error) {
    } finally {
      setLoadingHistory(false)
    }
  }

  function historySourceUrl(item: ExportHistoryItem) {
    const matched = items.find(
      (candidate) => candidate.platform === item.platform && candidate.awemeId === item.aweme_id,
    )
    return matched?.previewUrl || matched?.videoUrl || null
  }

  async function handleDeleteHistoryItem(item: ExportHistoryItem, includeSubtitles: boolean) {
    const message = includeSubtitles
      ? 'Delete exported video, SRT and VTT for this item?'
      : 'Delete this exported video from history?'
    if (!window.confirm(message)) return

    await deleteSubtitleArtifacts({
      platform: item.platform,
      aweme_id: item.aweme_id,
      preset: item.preset,
      include_subtitles: includeSubtitles,
    })
    if (exportPreviewUrl === item.download_url) setExportPreviewUrl(null)
    await loadExportHistory()
  }

  async function handleExportVideo() {
    if (!selected || selected.type !== 'video' || !selected.videoUrl) return
    setExporting(true)
    try {
      const exportSourceUrl = selected.previewUrl
        ? new URL(selected.previewUrl, window.location.origin).toString()
        : selected.videoUrl
      const data = await exportSubtitleVideo({
        platform: selected.platform,
        aweme_id: selected.awemeId,
        video_url: exportSourceUrl,
        preset: cuePreset,
      })
      await loadExportHistory()
      const url = data.video_url || subtitleExportFileUrl(selected.platform, selected.awemeId, cuePreset)
      setExportPreviewUrl(url)
    } catch (error) {
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="h-screen overflow-hidden bg-[var(--bg-parchment)] px-4 py-3 text-[var(--text-primary)]">
      <div className="mx-auto h-full max-w-[1500px]">
        <main className="grid h-full grid-cols-12 gap-3">
          <section className="col-span-12 rounded-2xl border border-[var(--border-cream)] bg-[var(--bg-ivory)] p-3 lg:col-span-3">
            <h2 className="mb-3 text-lg font-semibold">Library</h2>
            <button
              className="mb-3 w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
              onClick={() => setShowInputPanel((v) => !v)}
            >
              {showInputPanel ? 'Hide Input Panel' : 'Input Links'}
            </button>
            {showInputPanel && (
              <div className="mb-3 rounded-xl border border-[var(--border-cream)] bg-white p-2">
                <textarea
                  className="h-24 w-full rounded-lg border border-[var(--border-cream)] p-2 text-sm"
                  placeholder="Paste multiple links here..."
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                />
                <button
                  className="mt-2 w-full rounded-xl border border-[var(--brand)] bg-[var(--brand)] px-3 py-2 text-sm text-[var(--bg-ivory)]"
                  onClick={handleParse}
                  disabled={loading}
                >
                  {loading ? 'Parsing...' : 'Parse'}
                </button>
              </div>
            )}
            <div className="mb-3 rounded-xl border border-[var(--border-cream)] bg-white p-2">
              <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">Search Douyin</label>
              <input
                className="w-full rounded-lg border border-[var(--border-cream)] p-2 text-sm"
                placeholder="Enter keyword..."
                value={searchKeyword}
                onChange={(event) => setSearchKeyword(event.target.value)}
                onKeyDown={async (event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault()
                    await handleSearchVideos()
                  }
                }}
              />
              <button
                className="mt-2 w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                onClick={handleSearchVideos}
                disabled={searching}
              >
                {searching ? 'Searching...' : 'Search'}
              </button>

              <div className="mt-2 rounded-lg border border-[var(--border-cream)] p-2">
                <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">Fetch by profile URL</label>
                <input
                  className="w-full rounded-lg border border-[var(--border-cream)] p-2 text-sm"
                  placeholder="https://www.douyin.com/user/..."
                  value={profileUrlInput}
                  onChange={(event) => setProfileUrlInput(event.target.value)}
                />
                <div className="mt-2 flex items-center gap-2">
                  <input
                    className="w-20 rounded-lg border border-[var(--border-cream)] p-2 text-sm"
                    type="number"
                    min={1}
                    max={50}
                    value={profileFetchCount}
                    onChange={(event) => setProfileFetchCount(Number(event.target.value) || 10)}
                  />
                  <button
                    className="flex-1 rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                    onClick={handleFetchProfileLatestVideos}
                    disabled={profileFetching}
                  >
                    {profileFetching ? 'Fetching...' : 'Fetch latest videos'}
                  </button>
                </div>
                {profileFetchMessage && (
                  <p className="mt-2 text-xs text-[var(--text-secondary)]">{profileFetchMessage}</p>
                )}
              </div>

              <button
                className="mt-2 w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                onClick={handleReloadCookieFromFile}
                disabled={reloadingCookie}
              >
                {reloadingCookie ? 'Reloading cookie...' : 'Reload cookie.txt'}
              </button>
              {cookieReloadMessage && (
                <p className="mt-2 text-xs text-[var(--text-secondary)]">{cookieReloadMessage}</p>
              )}

              {searchVerifyRequired && (
                <p className="mt-2 text-xs text-[var(--text-secondary)]">
                  Douyin yêu cầu verify cookie. Hãy cập nhật cookie mới rồi search lại.
                </p>
              )}
              {!!searchResults.length && (
                <div className="mt-2 max-h-44 space-y-2 overflow-auto">
                  {searchResults.map((result) => (
                    <button
                      key={result.aweme_id}
                      className="block w-full rounded-lg border border-[var(--border-cream)] px-2 py-2 text-left text-xs"
                      onClick={() => handleSelectSearchItem(result)}
                    >
                      <div className="font-semibold text-[var(--text-primary)]">douyin_{result.aweme_id}</div>
                      <div className="mt-1 line-clamp-2 text-[var(--text-secondary)]">{result.desc || '(no description)'}</div>
                    </button>
                  ))}
                </div>
              )}
              {!searching && !searchVerifyRequired && !searchResults.length && searchKeyword.trim() && (
                <p className="mt-2 text-xs text-[var(--text-secondary)]">No results</p>
              )}
            </div>
            <div className="space-y-2">
              {items.map((item) => {
                const selectedClass = selectedId === item.id ? 'ring-1 ring-[#d1cfc5]' : ''
                const status = item.type === 'image'
                  ? 'Image Unsupported'
                  : item.subtitleReady
                    ? 'SRT Ready'
                    : item.error
                      ? 'Error'
                      : 'Parsed'
                return (
                  <button
                    key={item.id}
                    className={`w-full rounded-xl border border-[var(--border-cream)] bg-white p-3 text-left ${selectedClass}`}
                    onClick={() => selectItem(item)}
                  >
                    <div className="text-sm font-medium">{item.platform}_{item.awemeId}</div>
                    <div className="mt-1 text-xs text-[var(--text-secondary)]">{status}</div>
                  </button>
                )
              })}
            </div>
          </section>

          <section className="col-span-12 h-full overflow-auto rounded-2xl border border-[var(--border-cream)] bg-[var(--bg-ivory)] p-3 lg:col-span-6">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-lg font-semibold">Preview</h2>
              {exportPreviewUrl && (
                <button
                  className="rounded-lg border border-[var(--border-cream)] bg-white px-2 py-1 text-xs"
                  onClick={() => setExportPreviewUrl(null)}
                >
                  Back to Source
                </button>
              )}
            </div>
            {!selected && !exportPreviewUrl && <p className="text-sm text-[var(--text-secondary)]">Select an item from Library</p>}
            {selected && selected.type === 'image' && !exportPreviewUrl && (
              <p className="text-sm text-[var(--text-secondary)]">Not supported for image</p>
            )}
            {(exportPreviewUrl || (selected && selected.type === 'video')) && (
              <>
                <div className="relative mx-auto w-fit">
                  <video
                    ref={videoRef}
                    key={`${selected?.id ?? 'history'}-${segments.length}-${selected?.subtitleReady ? 'sub' : 'nosub'}-${cuePreset}-${exportPreviewUrl ?? 'source'}`}
                    controls
                    onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
                    className={`mx-auto h-[70vh] max-h-[820px] w-auto max-w-full rounded-2xl border border-[var(--border-cream)] bg-black subtitle-${cuePreset}`}
                  >
                    {(exportPreviewUrl || selected?.previewUrl || selected?.videoUrl) && (
                      <source src={exportPreviewUrl || selected?.previewUrl || selected?.videoUrl} type="video/mp4" />
                    )}
                  </video>

                  {selected?.subtitleReady && activeSegmentText && !exportPreviewUrl && (
                    <div className="pointer-events-none absolute bottom-[20%] left-1/2 z-20 w-[82%] -translate-x-1/2 text-center">
                      <span
                        className={`inline-block rounded-[22px] px-5 py-3 leading-[1.16] shadow-[0_4px_14px_rgba(0,0,0,0.20)] ${overlayPresetClass} ${overlayTextPresetClass}`}
                      >
                        {activeSegmentText}
                      </span>
                    </div>
                  )}
                </div>

                {!exportPreviewUrl && selected && !selected.previewUrl && (
                  <p className="mt-2 text-xs text-[var(--text-secondary)]">
                    Preview source unavailable. Try Regenerate or check /api/download availability.
                  </p>
                )}
              </>
            )}
          </section>

          <section className="col-span-12 h-full overflow-auto rounded-2xl border border-[var(--border-cream)] bg-[var(--bg-ivory)] p-3 lg:col-span-3">
            <h2 className="mb-3 text-lg font-semibold">Functions</h2>
            {selected && selected.type === 'video' && (
              <div className="mb-4 space-y-2 rounded-xl border border-[var(--border-cream)] bg-white p-2">
                <label className="mb-1 block text-xs font-semibold text-[var(--text-secondary)]">Subtitle Style</label>
                <select
                  className="w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                  value={cuePreset}
                  onChange={(event) => setCuePreset(event.target.value as 'classic' | 'bold-yellow' | 'cinema')}
                >
                  <option value="classic">Classic</option>
                  <option value="bold-yellow">Bold Yellow</option>
                  <option value="cinema">Cinema</option>
                </select>
                <button
                  className="w-full rounded-xl border border-[var(--brand)] bg-[var(--brand)] px-3 py-2 text-sm text-[var(--bg-ivory)]"
                  onClick={async () => {
                    await handleGenerateSubtitle()
                    if (selected) {
                      await loadSegments(selected)
                    }
                  }}
                  disabled={generating}
                >
                  {generating ? 'Generating...' : 'Generate SRT'}
                </button>
                <button
                  className="w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                  onClick={async () => {
                    await handleGenerateSubtitle()
                    if (selected) {
                      await loadSegments(selected)
                    }
                  }}
                  disabled={generating}
                >
                  Regenerate
                </button>
                <a
                  href={subtitleFileUrl(selected.platform, selected.awemeId, 'srt')}
                  target="_blank"
                  className="block w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-center text-sm no-underline"
                  rel="noreferrer"
                >
                  Download SRT
                </a>
                <a
                  href={subtitleFileUrl(selected.platform, selected.awemeId, 'vtt')}
                  target="_blank"
                  className="block w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-center text-sm no-underline"
                  rel="noreferrer"
                >
                  Download VTT
                </a>
                <button
                  className="w-full rounded-xl border border-[var(--brand)] bg-[var(--brand)] px-3 py-2 text-sm text-[var(--bg-ivory)]"
                  onClick={handleExportVideo}
                  disabled={exporting || !selected.subtitleReady}
                >
                  {exporting ? 'Exporting...' : 'Export Video with Subtitles'}
                </button>
                <a
                  href={subtitleExportFileUrl(selected.platform, selected.awemeId, cuePreset)}
                  target="_blank"
                  className="block w-full rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-center text-sm no-underline"
                  rel="noreferrer"
                >
                  Download Exported MP4
                </a>
              </div>
            )}

            <div className="mb-4 rounded-xl border border-[var(--border-cream)] bg-white p-2">
              <div className="mb-2 flex items-center justify-between">
                <label className="block text-xs font-semibold text-[var(--text-secondary)]">Export History</label>
                <button
                  className="rounded-lg border border-[var(--border-cream)] bg-white px-2 py-1 text-xs"
                  onClick={loadExportHistory}
                  disabled={loadingHistory}
                >
                  {loadingHistory ? 'Refreshing...' : 'Refresh'}
                </button>
              </div>
              <div className="max-h-40 space-y-2 overflow-auto pr-1">
                {!exportHistory.length && (
                  <p className="text-xs text-[var(--text-secondary)]">No exported videos yet</p>
                )}
                {exportHistory.map((item) => {
                  const sourceUrl = historySourceUrl(item)
                  return (
                    <div
                      key={`${item.file_name}-${item.updated_at}`}
                      className="rounded-lg border border-[var(--border-cream)] px-2 py-2 text-xs"
                    >
                      <button
                        onClick={() => setExportPreviewUrl(item.download_url)}
                        className="block w-full text-left"
                        title="View subtitled video"
                      >
                        <div className="font-semibold text-[var(--text-primary)]">{item.platform}_{item.aweme_id}</div>
                        <div className="mt-1 text-[var(--text-secondary)]">{item.preset} · {new Date(item.updated_at).toLocaleString()}</div>
                      </button>
                      <div className="mt-2 flex items-center gap-1">
                        <button
                          className="rounded-md border border-[var(--border-cream)] bg-white px-2 py-1"
                          onClick={() => setExportPreviewUrl(item.download_url)}
                          title="View subtitled video"
                        >
                          ▶
                        </button>
                        <button
                          className="rounded-md border border-[var(--border-cream)] bg-white px-2 py-1 disabled:opacity-40"
                          onClick={() => sourceUrl && setExportPreviewUrl(sourceUrl)}
                          disabled={!sourceUrl}
                          title="View source video"
                        >
                          SRC
                        </button>
                        <a
                          href={subtitleFileUrl(item.platform, item.aweme_id, 'srt')}
                          target="_blank"
                          className="rounded-md border border-[var(--border-cream)] bg-white px-2 py-1 no-underline"
                          rel="noreferrer"
                          title="View SRT"
                        >
                          SRT
                        </a>
                        <a
                          href={subtitleFileUrl(item.platform, item.aweme_id, 'vtt')}
                          target="_blank"
                          className="rounded-md border border-[var(--border-cream)] bg-white px-2 py-1 no-underline"
                          rel="noreferrer"
                          title="View VTT"
                        >
                          VTT
                        </a>
                        <button
                          className="ml-auto rounded-md border border-red-200 bg-white px-2 py-1 text-red-600"
                          onClick={() => handleDeleteHistoryItem(item, true)}
                          title="Delete video and subtitle files"
                        >
                          🗑
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>

            <h2 className="mb-3 text-lg font-semibold">Caption Editor</h2>
            {!selected && <p className="text-sm text-[var(--text-secondary)]">Select an item from Library</p>}
            {selected && selected.type === 'image' && (
              <p className="text-sm text-[var(--text-secondary)]">Not supported for image</p>
            )}
            {selected && selected.type === 'video' && (
              <>
                <div className="max-h-[42vh] space-y-3 overflow-auto pr-1">
                  {segments.map((segment) => (
                    <div key={segment.index} className="rounded-xl border border-[var(--border-cream)] bg-white p-2">
                      <div className="mb-2 text-xs text-[var(--text-secondary)]">
                        {formatTime(segment.start)} → {formatTime(segment.end)}
                      </div>
                      <textarea
                        className="h-20 w-full rounded-lg border border-[var(--border-cream)] p-2 text-sm"
                        value={segment.text}
                        onChange={(event) => {
                          const nextText = event.target.value
                          setSegments((prev) =>
                            prev.map((seg) =>
                              seg.index === segment.index ? { ...seg, text: nextText } : seg,
                            ),
                          )
                        }}
                      />
                    </div>
                  ))}
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    className="rounded-xl border border-[var(--brand)] bg-[var(--brand)] px-3 py-2 text-sm text-[var(--bg-ivory)]"
                    onClick={handleSaveSegments}
                    disabled={saving || !segments.length}
                  >
                    {saving ? 'Saving...' : 'Save all'}
                  </button>
                  <button
                    className="rounded-xl border border-[var(--border-cream)] bg-white px-3 py-2 text-sm"
                    onClick={() => selected && loadSegments(selected)}
                  >
                    Reload
                  </button>
                </div>
              </>
            )}
          </section>
        </main>
      </div>
    </div>
  )
}
