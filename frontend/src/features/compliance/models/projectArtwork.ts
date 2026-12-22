const paths = import.meta.glob<string>('../assets/aircraft/*.webp', {
  eager: true,
  query: '?url',
  import: 'default'
})

const images = new Map(
  Object.entries(paths).map(([path, url]) => [path.split('/').pop()!.slice(0, -5), url])
)

export function bundledArtwork(key: string) {
  return images.get(key)
}
