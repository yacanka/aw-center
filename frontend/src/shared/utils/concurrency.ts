/** Run asynchronous work with a fixed concurrency limit while preserving order. */
export async function mapWithConcurrencyLimit<T, R>(
  items: readonly T[],
  limit: number,
  task: (item: T) => Promise<R>
) {
  if (!Number.isSafeInteger(limit) || limit < 1)
    throw new RangeError('Expected a positive concurrency limit.')
  const results: R[] = []
  let nextIndex = 0

  async function worker() {
    while (nextIndex < items.length) {
      const currentIndex = nextIndex++
      results[currentIndex] = await task(items[currentIndex])
    }
  }

  const workers = Array.from({ length: Math.min(limit, items.length) }, worker)
  await Promise.all(workers)
  return results
}
