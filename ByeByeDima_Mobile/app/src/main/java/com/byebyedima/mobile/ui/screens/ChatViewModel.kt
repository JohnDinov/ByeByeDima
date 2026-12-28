package com.byebyedima.mobile.ui.screens

import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color as AndroidColor
import android.net.Uri
import android.util.Base64
import android.util.LruCache
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.domain.ConnectionStatus
import java.io.ByteArrayOutputStream
import kotlin.math.max
import kotlin.math.min
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** A picked photo, already downscaled and JPEG-compressed to fit the PC limit. */
class PhotoDraft(
    val bytes: ByteArray,
    val bitmap: ImageBitmap,
    val width: Int,
    val height: Int,
) {
    val sizeLabel: String get() = when {
        bytes.size >= 1024 * 1024 -> String.format(java.util.Locale.US, "%.1f МБ", bytes.size / 1024.0 / 1024.0)
        else -> "${(bytes.size + 1023) / 1024} КБ"
    }
}

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val loading: Boolean = false,
    val sending: Boolean = false,
    val sendingKind: String? = null,
    val error: String? = null,
    val sendError: String? = null,
    val connected: Boolean = false,
    val loadedOnce: Boolean = false,
    val ttlSec: Double = 120.0,
    val textScale: Float = 1f,
    val photoDraft: PhotoDraft? = null,
    val attaching: Boolean = false,
    val settingsLoaded: Boolean = false,
)

/** Shared chat state used by the Chat screen and the Sleep/Lock control screen. */
class ChatViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val settings = graph.settings
    private val _state = MutableStateFlow(
        ChatUiState(
            ttlSec = settings.chatTtlSec,
            textScale = settings.chatTextScale,
        )
    )
    val state: StateFlow<ChatUiState> = _state.asStateFlow()
    private var refreshJob: Job? = null
    private var settingsJob: Job? = null
    private val photoCache = object : LruCache<String, ImageBitmap>(24 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap): Int = max(1, value.height * value.width * 4 / 1024)
    }

    fun refresh(showSpinner: Boolean = false) {
        val conn = graph.connection.state.value
        if (conn.status != ConnectionStatus.CONNECTED) {
            _state.update {
                it.copy(
                    connected = false,
                    loading = false,
                    error = if (it.messages.isEmpty()) "Нет связи с компьютером" else it.error,
                )
            }
            return
        }
        if (refreshJob?.isActive == true) return
        refreshJob = viewModelScope.launch {
            if (showSpinner) _state.update { it.copy(loading = true) }
            try {
                val api = graph.connection.requireApi()
                val msgs = api.getChatMessages(limit = 200)
                val needSettings = !_state.value.settingsLoaded
                val fetched = if (needSettings) runCatching { api.getChatSettings() }.getOrNull() else null
                if (fetched != null) {
                    settings.setChatTtlSec(fetched.ttlSec)
                }
                _state.update {
                    it.copy(
                        messages = msgs,
                        loading = false,
                        connected = true,
                        error = null,
                        loadedOnce = true,
                        ttlSec = fetched?.ttlSec ?: it.ttlSec,
                        settingsLoaded = it.settingsLoaded || fetched != null,
                    )
                }
            } catch (e: ApiException) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = if (it.messages.isEmpty()) e.message else it.error,
                    )
                }
                if (e.code == "unauthorized" || e.code == "network_error" || e.code == "offline") {
                    graph.connection.kick()
                }
            } catch (e: Exception) {
                _state.update {
                    it.copy(loading = false, error = if (it.messages.isEmpty()) "Не удалось загрузить сообщения" else it.error)
                }
            }
        }
    }

    // ------------------------------------------------------------------ Sizing / TTL
    fun setTextScale(scale: Float) {
        val clamped = scale.coerceIn(0.6f, 1.8f)
        settings.setChatTextScale(clamped)
        _state.update { it.copy(textScale = clamped) }
    }

    fun setTtl(ttlSec: Double) {
        val clamped = ttlSec.coerceIn(5.0, 86400.0)
        settings.setChatTtlSec(clamped)
        _state.update { it.copy(ttlSec = clamped, sendError = null) }
        val api = graph.connection.currentApiOrNull() ?: return
        settingsJob?.cancel()
        settingsJob = viewModelScope.launch {
            try {
                val saved = api.setChatSettings(clamped)
                settings.setChatTtlSec(saved.ttlSec)
                _state.update { it.copy(ttlSec = saved.ttlSec, settingsLoaded = true) }
            } catch (e: ApiException) {
                if (e.code == "network_error" || e.code == "offline") graph.connection.kick()
                // The per-message ttl_sec still travels with each message; the PC default
                // could not be updated, so keep the local value and tell the user quietly.
                _state.update { it.copy(sendError = e.message) }
            } catch (_: Exception) {
                _state.update { it.copy(sendError = "Не удалось сохранить время на ПК") }
            }
        }
    }

    // ------------------------------------------------------------------ Text / sticker
    fun send(text: String, onSent: () -> Unit = {}) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            _state.update { it.copy(sendError = "Введите сообщение") }
            return
        }
        val snapshot = _state.value
        if (snapshot.sending) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(sendError = "Нет связи с компьютером") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(sending = true, sendingKind = "text", sendError = null) }
            try {
                api.sendChatMessage(clean, ttlSec = snapshot.ttlSec, textScale = snapshot.textScale.toDouble())
                _state.update { it.copy(sending = false, sendingKind = null, sendError = null) }
                onSent()
                refresh()
            } catch (e: ApiException) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = e.message) }
                if (e.code == "network_error" || e.code == "offline") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = "Не удалось отправить") }
            }
        }
    }

    fun sendSticker(sticker: String, onSent: () -> Unit = {}) {
        val snapshot = _state.value
        if (snapshot.sending) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(sendError = "Нет связи с компьютером") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(sending = true, sendingKind = "sticker", sendError = null) }
            try {
                api.sendChatSticker(
                    sticker = sticker,
                    caption = null,
                    ttlSec = snapshot.ttlSec,
                    textScale = snapshot.textScale.toDouble(),
                )
                _state.update { it.copy(sending = false, sendingKind = null, sendError = null) }
                onSent()
                refresh()
            } catch (e: ApiException) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = e.message) }
                if (e.code == "network_error" || e.code == "offline") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = "Не удалось отправить стикер") }
            }
        }
    }

    // ------------------------------------------------------------------ Photo
    fun attachPhoto(uri: Uri) {
        if (_state.value.attaching) return
        val resolver = getApplication<Application>().contentResolver
        viewModelScope.launch {
            _state.update { it.copy(attaching = true, sendError = null) }
            val draft = withContext(Dispatchers.IO) {
                runCatching { preparePhoto(getApplication(), resolver, uri) }.getOrNull()
            }
            _state.update {
                it.copy(
                    attaching = false,
                    photoDraft = draft ?: it.photoDraft,
                    sendError = if (draft == null) "Не удалось открыть фото" else it.sendError,
                )
            }
        }
    }

    fun removePhoto() {
        _state.update { it.copy(photoDraft = null) }
    }

    /** Sends the composer: a photo with optional caption, or plain text. */
    fun sendCurrent(text: String, onSent: () -> Unit = {}) {
        val draft = _state.value.photoDraft
        if (draft != null) {
            sendPhoto(draft.bytes, text.trim(), onSent)
        } else {
            send(text, onSent)
        }
    }

    private fun sendPhoto(bytes: ByteArray, caption: String, onSent: () -> Unit) {
        val snapshot = _state.value
        if (snapshot.sending) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(sendError = "Нет связи с компьютером") }
            return
        }
        val cleanCaption = caption.trim().take(600)
        viewModelScope.launch {
            _state.update { it.copy(sending = true, sendingKind = "photo", sendError = null) }
            try {
                val b64 = Base64.encodeToString(bytes, Base64.NO_WRAP)
                api.sendChatPhoto(
                    imageBase64 = b64,
                    caption = cleanCaption.ifEmpty { null },
                    ttlSec = snapshot.ttlSec,
                    textScale = snapshot.textScale.toDouble(),
                )
                _state.update { it.copy(sending = false, sendingKind = null, sendError = null, photoDraft = null) }
                onSent()
                refresh()
            } catch (e: ApiException) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = e.message) }
                if (e.code == "network_error" || e.code == "offline") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(sending = false, sendingKind = null, sendError = "Не удалось отправить фото") }
            }
        }
    }

    /** Downloads and decodes a chat photo (authenticated), cached in memory. */
    suspend fun loadPhoto(message: ChatMessage): ImageBitmap? {
        if (!message.hasImage) return null
        photoCache.get(message.id)?.let { return it }
        val api = graph.connection.currentApiOrNull() ?: return null
        return withContext(Dispatchers.IO) {
            photoCache.get(message.id)?.let { return@withContext it }
            try {
                val raw = api.getChatMedia(message.id)
                val bmp = decodeScaled(raw, 1280)
                if (bmp != null) {
                    val image = bmp.asImageBitmap()
                    photoCache.put(message.id, image)
                    image
                } else null
            } catch (_: Exception) {
                null
            }
        }
    }

    fun clearSendError() {
        _state.update { it.copy(sendError = null) }
    }

    private fun preparePhoto(app: Application, resolver: android.content.ContentResolver, uri: Uri): PhotoDraft? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        // decodeStream returns null when only decoding bounds, so only the stream open matters here.
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        val srcW = bounds.outWidth
        val srcH = bounds.outHeight
        if (srcW <= 0 || srcH <= 0) return null
        var sample = 1
        while (max(srcW, srcH) / sample > 1600) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val decoded = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) } ?: return null
        var bmp = decoded
        val maxSide = max(bmp.width, bmp.height)
        if (maxSide > 1280) {
            val scale = 1280f / maxSide
            bmp = Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt().coerceAtLeast(1), (bmp.height * scale).toInt().coerceAtLeast(1), true)
        }
        val out = compressUnderLimit(bmp)
        return PhotoDraft(out.first, out.second.asImageBitmap(), out.second.width, out.second.height)
    }

    private fun compressUnderLimit(source: Bitmap): Pair<ByteArray, Bitmap> {
        var bmp = source
        var quality = 84
        var last = ByteArray(0)
        var attempt = 0
        while (attempt < 7) {
            val flat = Bitmap.createBitmap(bmp.width, bmp.height, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(flat)
            canvas.drawColor(AndroidColor.rgb(15, 22, 34))
            canvas.drawBitmap(bmp, 0f, 0f, null)
            val baos = ByteArrayOutputStream()
            flat.compress(Bitmap.CompressFormat.JPEG, quality, baos)
            last = baos.toByteArray()
            if (last.size <= 2_200_000) return last to flat
            if (quality > 60) {
                quality -= 12
            } else {
                val scale = 0.82f
                bmp = Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt().coerceAtLeast(1), (bmp.height * scale).toInt().coerceAtLeast(1), true)
                quality = 76
            }
            attempt += 1
        }
        return last to bmp
    }

    private fun decodeScaled(raw: ByteArray, maxSide: Int): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds)
        var sample = 1
        val longest = max(bounds.outWidth, bounds.outHeight)
        if (longest > 0) {
            while (longest / sample > maxSide * 2) sample *= 2
        }
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bmp = BitmapFactory.decodeByteArray(raw, 0, raw.size, opts) ?: return null
        val side = max(bmp.width, bmp.height)
        if (side <= maxSide) return bmp
        val scale = maxSide.toFloat() / side
        return Bitmap.createScaledBitmap(bmp, min(maxSide, (bmp.width * scale).toInt()), min(maxSide, (bmp.height * scale).toInt()), true)
    }
}
