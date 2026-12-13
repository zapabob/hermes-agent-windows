import { useRef } from 'react'

import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'
import { useWallpaperSettings } from '@/store/wallpaper'

import { SETTING_IDS, settingElementId } from './settings-manifest'

export function WallpaperRow() {
  const { t } = useI18n()
  const labels = t.settings.appearance
  const { wallpaper, skins, save, error } = useWallpaperSettings()
  const picker = useRef<HTMLInputElement>(null)

  return (
    <div
      aria-label={labels.wallpaper}
      className="flex min-w-0 flex-col gap-3 py-3"
      id={settingElementId(SETTING_IDS.appearance.wallpaper)}
      role="group"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-auto text-sm font-medium">{labels.wallpaper}</span>
        <input
          accept="image/png,image/jpeg,image/webp"
          className="hidden"
          onChange={event => {
            const file = event.target.files?.[0]
            if (file) {
              save.mutate(file)
            }
            event.target.value = ''
          }}
          ref={picker}
          type="file"
        />
        <Button disabled={save.isPending} onClick={() => picker.current?.click()} size="sm" variant="outline">
          {t.common.choose}…
        </Button>
        <Button disabled={save.isPending} onClick={() => save.mutate(null)} size="sm" variant="ghost">
          {t.common.clear}
        </Button>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button disabled={save.isPending} onClick={() => save.mutate('reset')} size="sm" variant="outline">
          {labels.followSkin}
        </Button>
        {skins.map(skin => (
          <Button
            disabled={save.isPending}
            key={skin.name}
            onClick={() => save.mutate({ skin: skin.name })}
            size="sm"
            variant={wallpaper?.name === skin.name ? 'secondary' : 'outline'}
          >
            {skin.name}
          </Button>
        ))}
      </div>
      {wallpaper && (
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="relative h-16 w-28 overflow-hidden rounded-md">
            <img
              alt={wallpaper.name}
              className="size-full"
              src={wallpaper.src}
              style={{ objectFit: wallpaper.fit, objectPosition: wallpaper.position }}
            />
            <div className="absolute inset-0" style={{ backgroundColor: wallpaper.overlay }} />
          </div>
          <span className="max-w-full truncate sm:max-w-44" title={wallpaper.name}>
            {wallpaper.name}
          </span>
          <Button
            disabled={save.isPending}
            onClick={() => save.mutate({ ...wallpaper, fit: wallpaper.fit === 'cover' ? 'contain' : 'cover' })}
            size="sm"
            variant="outline"
          >
            {wallpaper.fit === 'cover' ? labels.containImage : labels.coverImage}
          </Button>
          <label className="flex items-center gap-2">
            {labels.dimImage}
            <select
              disabled={save.isPending}
              onChange={event =>
                save.mutate({ ...wallpaper, overlay: wallpaper.overlay.slice(0, 7) + event.target.value })
              }
              value={wallpaper.overlay.slice(7) || 'ff'}
            >
              {[...new Set(['00', '33', '66', '99', 'cc', wallpaper.overlay.slice(7) || 'ff'])].sort().map(alpha => (
                <option key={alpha} value={alpha}>
                  {Math.round((parseInt(alpha, 16) * 100) / 255)}%
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {error && (
        <p className="text-sm text-destructive" role="alert">
          {t.common.error} · {error.message}
        </p>
      )}
    </div>
  )
}
