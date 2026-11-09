export const ATTACHMENT_PREFIX = '[image] '
export const MAX_CHAT_IMAGES = 4
const IMAGE_ADDRESS = /^\/api\/public\/images\/[\w-]+\/[0-9a-f]{32}\.(png|jpg|webp|gif)$/

export function withAttachments(text: string, images: string[]): string {
  return [...(text ? [text] : []), ...images.map((url) => `${ATTACHMENT_PREFIX}${url}`)].join('\n')
}

export function splitAttachments(text: string): { text: string; images: string[] } {
  const images: string[] = []
  const lines = text.split('\n').filter((line) => {
    const address = line.startsWith(ATTACHMENT_PREFIX) ? line.slice(ATTACHMENT_PREFIX.length).trim() : ''
    if (IMAGE_ADDRESS.test(address)) {
      images.push(address)
      return false
    }
    return true
  })
  return { text: lines.join('\n').trim(), images }
}

export function imageFiles(list: FileList | DataTransferItemList | null | undefined): File[] {
  if (!list) return []
  const files: File[] = []
  for (const item of Array.from(list as ArrayLike<File | DataTransferItem>)) {
    const file = item instanceof File ? item : item.kind === 'file' ? item.getAsFile() : null
    if (file && file.type.startsWith('image/')) files.push(file)
  }
  return files
}

export async function shrinkImage(file: File, maxSide = 1600): Promise<Blob> {
  if (file.type === 'image/gif') return file
  let bitmap: ImageBitmap
  try {
    bitmap = await createImageBitmap(file)
  } catch {
    return file
  }
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height))
  if (scale === 1 && file.size < 1_500_000) {
    bitmap.close()
    return file
  }
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(bitmap.width * scale))
  canvas.height = Math.max(1, Math.round(bitmap.height * scale))
  canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/webp', 0.85))
  return blob && blob.size < file.size ? blob : file
}
