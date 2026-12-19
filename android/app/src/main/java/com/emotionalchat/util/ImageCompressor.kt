package com.emotionalchat.util

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayOutputStream

/**
 * 이미지 첨부 압축 유틸 (Wave 2 B1).
 *
 * 동작 순서:
 *   1) 입력 크기 sanity check (최대 5MB)
 *   2) bounds-only decode → inSampleSize 결정
 *   3) downsampled decode
 *   4) EXIF 회전 보정
 *   5) 단변 정확히 MAX_DIM 이내로 추가 스케일
 *   6) JPEG 인코딩 (q85)
 *
 * 상위 플랜: docs/plans/llm-default-and-image-upload-plan-2026-04.md §B-2
 */
object ImageCompressor {
    private const val MAX_DIM = 1024
    private const val JPEG_QUALITY = 85
    private const val MAX_INPUT_BYTES = 5 * 1024 * 1024  // 5MB

    /** Uri → JPEG 바이트 (회전 보정, 단변 1024px, q85) */
    fun compressToJpeg(context: Context, uri: Uri): Result<ByteArray> = runCatching {
        val cr = context.contentResolver

        // 1) 입력 크기 sanity check
        cr.openAssetFileDescriptor(uri, "r")?.use {
            require(it.length <= MAX_INPUT_BYTES) { "이미지가 너무 큼 (>5MB)" }
        }

        // 2) bounds-only decode → sample size 결정
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, bounds) }
        val sample = computeInSampleSize(bounds.outWidth, bounds.outHeight, MAX_DIM)

        // 3) 실제 decode (downsampled)
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bmp = cr.openInputStream(uri).use { BitmapFactory.decodeStream(it, null, opts) }
            ?: error("Bitmap decode 실패")

        // 4) EXIF rotation
        val rotated = applyExifRotation(context, uri, bmp)

        // 5) 단변 정확히 MAX_DIM 이내로 추가 스케일
        val scaled = scaleWithin(rotated, MAX_DIM)

        // 6) JPEG 인코딩
        val baos = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, baos)
        if (rotated !== bmp) bmp.recycle()
        if (scaled !== rotated) rotated.recycle()
        scaled.recycle()
        baos.toByteArray()
    }

    private fun computeInSampleSize(w: Int, h: Int, target: Int): Int {
        var s = 1
        while ((w / s) > target * 2 && (h / s) > target * 2) s *= 2
        return s
    }

    private fun scaleWithin(bmp: Bitmap, maxDim: Int): Bitmap {
        val w = bmp.width; val h = bmp.height
        val long = maxOf(w, h)
        if (long <= maxDim) return bmp
        val ratio = maxDim.toFloat() / long
        return Bitmap.createScaledBitmap(bmp, (w * ratio).toInt(), (h * ratio).toInt(), true)
    }

    private fun applyExifRotation(ctx: Context, uri: Uri, bmp: Bitmap): Bitmap {
        val orientation = ctx.contentResolver.openInputStream(uri).use {
            ExifInterface(it!!).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }
        val deg = when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> 90f
            ExifInterface.ORIENTATION_ROTATE_180 -> 180f
            ExifInterface.ORIENTATION_ROTATE_270 -> 270f
            else -> return bmp
        }
        val m = Matrix().apply { postRotate(deg) }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
    }
}
