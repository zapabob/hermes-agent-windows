import { useStore } from '@nanostores/react'

import { $backdrop } from '@/store/backdrop'
import { useWallpaper } from '@/store/wallpaper'

const assetPath = (path: string) => `${import.meta.env.BASE_URL}${path.replace(/^\/+/, '')}`

export function Backdrop() {
  const on = useStore($backdrop)

  const { wallpaper } = useWallpaper()

  if (wallpaper) {
    return (
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 -z-1 overflow-hidden"
        data-hermes-skin-wallpaper=""
      >
        <img
          alt=""
          className="h-full w-full"
          src={wallpaper.src}
          style={{ objectFit: wallpaper.fit, objectPosition: wallpaper.position }}
        />
        <div className="absolute inset-0" style={{ backgroundColor: wallpaper.overlay }} />
      </div>
    )
  }

  if (!on) {
    return null
  }

  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 z-2 opacity-[0.025] mix-blend-difference">
      <img
        alt=""
        className="h-[160dvh] w-auto min-w-dvw object-cover object-left-top [filter:invert(var(--backdrop-invert-mul,1))]"
        fetchPriority="low"
        src={assetPath('ds-assets/filler-bg0.jpg')}
      />
    </div>
  )
}
