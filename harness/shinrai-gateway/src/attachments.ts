/**
 * `MemoryAttachments` — the harness attachment service kept in memory, for page pictures only.
 *
 * SHINRAI Core attaches the pictures of scanned pages to a run so the model can read what OCR could not
 * (a chart, a stamp, handwriting). The harness hands pictures to a model through its attachment service,
 * and the shipped provider writes them to disk. This runtime keeps nothing on the machine it runs on, so
 * it brings its own provider: pictures live in a Map for as long as a run holds them and are dropped when
 * the run ends.
 *
 * It checks a picture's container header (type and dimensions); it does not decode pixels — the model
 * server does that, and a picture it cannot decode fails that one request. Files are not accepted at all.
 *
 * @module @shristyverse/snh-shinrai-gateway/attachments
 */

import { createHash } from 'node:crypto'
import type { Context } from '@shristyverse/cordis'
import { AttachmentError, AttachmentId, AttachmentStore } from '@shristyverse/snh-attachment'
import type {
  FileAttachmentLimits,
  FileAttachmentRef,
  ImageAttachmentLimits,
  ImageAttachmentRef,
  PreparedFileAttachment,
  SaveFileAttachment,
  SaveImageAttachment,
  StoredFileAttachment,
  StoredImageAttachment,
} from '@shristyverse/snh-attachment'

/** What one picture may be, and how many one message may carry. */
export interface PictureLimits {
  /** Encoded bytes of one picture. */
  readonly maxImageBytes: number
  /** Pictures in one message. */
  readonly maxImages: number
  /** Width and height of one picture, in pixels. */
  readonly maxImageDimension: number
}

/** A picture's type and size as its own header states them. */
export interface PictureHeader {
  readonly mediaType: 'image/jpeg' | 'image/png'
  readonly width: number
  readonly height: number
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

/**
 * Read a JPEG's or PNG's type and dimensions from its header, without decoding it.
 * @param data - the complete encoded picture.
 * @returns the header facts, or `null` when the bytes are neither format or are cut short.
 */
export function pictureHeader(data: Uint8Array): PictureHeader | null {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength)
  // PNG: the 8-byte signature, then the IHDR chunk — length, "IHDR", width, height.
  if (view.byteLength >= 24 && PNG_SIGNATURE.every((byte, index) => view.getUint8(index) === byte) && view.getUint32(12) === 0x49484452) {
    return { mediaType: 'image/png', width: view.getUint32(16), height: view.getUint32(20) }
  }
  // JPEG: SOI, then marker segments; the first frame header (SOF0–SOF15, less the three that are not
  // frame headers) carries height then width.
  if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return null
  let at = 2
  while (at + 4 <= view.byteLength) {
    if (view.getUint8(at) !== 0xff) return null
    const marker = view.getUint8(at + 1)
    if (marker === 0xff) { at += 1; continue }                                            // fill byte
    if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) { at += 2; continue }      // no payload
    if (marker === 0xd9 || marker === 0xda) return null                                   // image data before a frame header
    const length = view.getUint16(at + 2)
    if (length < 2) return null
    if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
      if (at + 9 > view.byteLength) return null
      return { mediaType: 'image/jpeg', height: view.getUint16(at + 5), width: view.getUint16(at + 7) }
    }
    at += 2 + length
  }
  return null
}

const NO_FILES: FileAttachmentLimits = {
  maxFileBytes: 0,
  maxFilesPerMessage: 0,
  maxMessageFileBytes: 0,
  maxFileTextChars: 0,
  maxMessageFileTextChars: 0,
  maxPdfPages: 0,
  mediaTypes: [],
}

/** The attachment service for a runtime that keeps nothing: pictures in memory, by content, while held. */
export class MemoryAttachments extends AttachmentStore {
  readonly imageLimits: ImageAttachmentLimits
  readonly fileLimits: FileAttachmentLimits = NO_FILES
  private readonly held = new Map<string, { ref: ImageAttachmentRef; data: Uint8Array; holders: number }>()

  constructor(ctx: Context, limits: PictureLimits) {
    super(ctx)
    this.imageLimits = {
      maxImageBytes: limits.maxImageBytes,
      maxImagesPerMessage: limits.maxImages,
      maxMessageImageBytes: limits.maxImageBytes * limits.maxImages,
      maxImagePixels: limits.maxImageDimension * limits.maxImageDimension,
      maxImageDimension: limits.maxImageDimension,
      mediaTypes: ['image/jpeg', 'image/png'],
    }
  }

  /** Pictures currently held, for tests and for the health of a long-lived process. */
  get count(): number { return this.held.size }

  private inspect(input: SaveImageAttachment): PictureHeader {
    if (input.data.byteLength === 0 || input.data.byteLength > this.imageLimits.maxImageBytes) {
      throw new AttachmentError('Picture exceeds the configured byte limit.', 'IMAGE_TOO_LARGE')
    }
    const header = pictureHeader(input.data)
    if (header === null) throw new AttachmentError('Unsupported or malformed picture data.', 'INVALID_IMAGE')
    if (header.mediaType !== input.mediaType) {
      throw new AttachmentError('Picture bytes do not match the declared type.', 'IMAGE_TYPE_MISMATCH')
    }
    if (header.width === 0 || header.height === 0
      || Math.max(header.width, header.height) > this.imageLimits.maxImageDimension) {
      throw new AttachmentError('Picture exceeds the configured per-side pixel limit.', 'IMAGE_DIMENSION_TOO_LARGE')
    }
    return header
  }

  validateImage(input: SaveImageAttachment): Promise<void> {
    try {
      this.inspect(input)
      return Promise.resolve()
    } catch (error) {
      return Promise.reject(error as Error)
    }
  }

  /**
   * Hold one picture. The same bytes held twice (two runs citing the same page) are stored once and
   * counted twice; each holder lets go with {@link release}.
   */
  saveImage(input: SaveImageAttachment): Promise<ImageAttachmentRef> {
    let header: PictureHeader
    try {
      header = this.inspect(input)
    } catch (error) {
      return Promise.reject(error as Error)
    }
    const id = createHash('sha256').update(input.data).digest('hex')
    const existing = this.held.get(id)
    if (existing !== undefined) {
      existing.holders += 1
      return Promise.resolve(existing.ref)
    }
    const ref: ImageAttachmentRef = {
      attachmentId: AttachmentId(id),
      mediaType: header.mediaType,
      bytes: input.data.byteLength,
      width: header.width,
      height: header.height,
    }
    this.held.set(id, { ref, data: input.data, holders: 1 })
    return Promise.resolve(ref)
  }

  readImage(ref: ImageAttachmentRef, signal?: AbortSignal): Promise<StoredImageAttachment> {
    if (signal?.aborted === true) return Promise.reject(signal.reason as Error)
    const entry = this.held.get(ref.attachmentId)
    if (entry === undefined) {
      return Promise.reject(new AttachmentError('This picture is no longer held.', 'ATTACHMENT_NOT_FOUND'))
    }
    return Promise.resolve({ ref: entry.ref, data: entry.data })
  }

  /**
   * Let go of pictures a run held. A picture nobody holds any more is dropped.
   * @param refs - what {@link saveImage} returned to this holder, once per save.
   */
  release(refs: readonly ImageAttachmentRef[]): void {
    for (const ref of refs) {
      const entry = this.held.get(ref.attachmentId)
      if (entry === undefined) continue
      entry.holders -= 1
      if (entry.holders <= 0) this.held.delete(ref.attachmentId)
    }
  }

  prepareFile(input: SaveFileAttachment): Promise<PreparedFileAttachment> {
    void input
    return Promise.reject(new AttachmentError('This runtime accepts page pictures only.', 'UNSUPPORTED_FILE_TYPE'))
  }

  saveFile(input: SaveFileAttachment, prepared: PreparedFileAttachment): Promise<FileAttachmentRef> {
    void input; void prepared
    return Promise.reject(new AttachmentError('This runtime accepts page pictures only.', 'UNSUPPORTED_FILE_TYPE'))
  }

  readFile(ref: FileAttachmentRef, signal?: AbortSignal): Promise<StoredFileAttachment> {
    void ref; void signal
    return Promise.reject(new AttachmentError('This runtime holds no files.', 'ATTACHMENT_NOT_FOUND'))
  }
}
