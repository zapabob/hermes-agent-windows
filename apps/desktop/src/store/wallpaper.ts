import type { HermesWallpaper } from '@hermes/shared/skin'
import { useStore } from '@nanostores/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { desktopFsCacheKey } from '@/lib/desktop-fs'
import { useTheme } from '@/themes/context'

import { $connection } from './session'

const MAX_IMAGE_BYTES = 8 * 1024 * 1024
type Choice = HermesWallpaper | null

// An absent record follows the skin. A stored null explicitly hides its image.
// Keep image bytes out of the sync preferences, gateway and localStorage.
export function wallpaperRecord(scope: string, write?: Choice | 'reset'): Promise<Choice | undefined> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('hermes-chat-wallpapers', 1)
    request.onupgradeneeded = () => request.result.createObjectStore('images')
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      const transaction = db.transaction('images', write === undefined ? 'readonly' : 'readwrite')
      const store = transaction.objectStore('images')
      const result =
        write === undefined ? store.get(scope) : write === 'reset' ? store.delete(scope) : store.put(write, scope)
      transaction.oncomplete = () => {
        db.close()
        resolve(write === undefined ? result.result : write === 'reset' ? undefined : write)
      }
      transaction.onabort = () => {
        db.close()
        reject(transaction.error)
      }
    }
  })
}

export async function wallpaperFromFile(file: File): Promise<HermesWallpaper> {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > MAX_IMAGE_BYTES) {
    throw new Error('PNG / JPEG / WebP · 8 MB')
  }
  const image = await createImageBitmap(file)
  image.close()
  const src = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
  return { name: file.name, fit: 'cover', position: 'center', overlay: '#00000099', src }
}

export function useWallpaper() {
  const connection = useStore($connection)
  const profile = connection?.profile || 'default'
  const scope = desktopFsCacheKey(connection)
  const { themeName } = useTheme()
  const local = connection?.mode !== 'remote' ? window.hermesDesktop?.localWallpapers : undefined
  const queryKey = ['chat-wallpaper', scope, themeName]
  const result = useQuery({
    queryKey,
    enabled: Boolean(connection),
    queryFn: async () => {
      const choice = typeof indexedDB === 'undefined' ? undefined : await wallpaperRecord(scope)
      if (choice !== undefined) {
        return choice
      }
      return local && themeName ? ((await local(profile, themeName))[0] ?? null) : null
    },
    staleTime: Infinity,
    gcTime: 0,
    retry: false
  })
  return { wallpaper: result.data ?? null, profile, local, scope, error: result.error }
}

export function useWallpaperSettings() {
  const { wallpaper, local, profile, scope, error } = useWallpaper()
  const query = useQueryClient()
  const skins = useQuery({
    queryKey: ['local-wallpapers', scope],
    queryFn: () => local?.(profile) ?? [],
    enabled: Boolean(local),
    retry: false
  })
  const save = useMutation({
    mutationFn: async (source: Choice | File | { skin: string } | 'reset') => {
      let value: Choice | 'reset'
      if (source && typeof source === 'object' && 'skin' in source) {
        const image = (await local?.(profile, source.skin))?.[0]
        if (!image?.src) {
          throw new Error(source.skin)
        }
        value = image
      } else if (source instanceof File) {
        value = await wallpaperFromFile(source)
      } else {
        value = source
      }
      await wallpaperRecord(scope, value)
      return scope
    },
    onSuccess: savedScope => query.invalidateQueries({ queryKey: ['chat-wallpaper', savedScope] })
  })
  return { wallpaper, skins: skins.data ?? [], save, error: save.error ?? error ?? skins.error }
}
