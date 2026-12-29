package com.byebyedima.mobile.data

import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.AppInfo
import com.byebyedima.mobile.core.AppUsage
import com.byebyedima.mobile.core.ChartPoint
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.core.ChatSettings
import com.byebyedima.mobile.core.LockState
import com.byebyedima.mobile.core.PairOutcome
import com.byebyedima.mobile.core.PcInfo
import com.byebyedima.mobile.core.PcState
import com.byebyedima.mobile.core.PcUpdateCheck
import com.byebyedima.mobile.core.PcUpdateJob
import com.byebyedima.mobile.core.PlayResult
import com.byebyedima.mobile.core.RestoreResult
import com.byebyedima.mobile.core.RobloxProfile
import com.byebyedima.mobile.core.ScreamerInfo
import com.byebyedima.mobile.core.ScreamerTriggerResult
import com.byebyedima.mobile.core.ScreenTimeCharts
import com.byebyedima.mobile.core.ScreenTimeReport
import com.byebyedima.mobile.core.ScreenTimeSummary
import com.byebyedima.mobile.core.TopApp
import java.io.IOException
import java.net.SocketTimeoutException
import java.security.cert.CertificateException
import java.util.UUID
import javax.net.ssl.SSLException
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONObject

internal val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

internal fun JSONObject.str(key: String): String = if (isNull(key)) "" else optString(key, "")
internal fun JSONObject.strOrNull(key: String): String? = if (!has(key) || isNull(key)) null else optString(key, "").takeIf { it.isNotEmpty() }
internal fun JSONObject.dblOrNull(key: String): Double? = if (!has(key) || isNull(key)) null else optDouble(key, 0.0)
internal fun JSONObject.intList(key: String): List<Int> {
    val arr = optJSONArray(key) ?: return emptyList()
    val out = ArrayList<Int>(arr.length())
    for (i in 0 until arr.length()) out.add(arr.optInt(i))
    return out
}

internal fun parseLockState(o: JSONObject?): LockState? {
    if (o == null) return null
    return LockState(
        state = o.str("state").ifEmpty { "idle" },
        scheduleId = o.strOrNull("schedule_id"),
        startAt = o.dblOrNull("start_at"),
        endAt = o.dblOrNull("end_at"),
        untilStartSec = o.dblOrNull("until_start_sec"),
        remainingSec = o.dblOrNull("remaining_sec"),
        locked = o.optBoolean("locked", false),
        pinLen = if (o.has("pin_len") && !o.isNull("pin_len")) o.optInt("pin_len") else null,
        reason = o.strOrNull("reason"),
        serverTime = o.optDouble("server_time", 0.0),
        messageTtlSec = o.optDouble("message_ttl_sec", 120.0),
    )
}

/**
 * HTTPS client for System32_cmd (API v2). The PC's self-signed certificate is
 * authenticated during auto-pairing by the shared device-link HMAC proof bound to
 * the observed TLS certificate fingerprint; after pairing the fingerprint is pinned.
 */
class PcApiClient(
    private val host: String,
    private val port: Int,
    pinnedFp: String?,
    private val token: String?,
    readTimeoutSec: Long = 12,
) {
    private val trust: PinnedTrustManager
    private val client: OkHttpClient
    // /play waits up to 25 s on the PC for the Roblox window to appear, so it needs a longer read timeout.
    private val longClient: OkHttpClient
    private val base: String = if (host.contains(":") && !host.startsWith("[")) "https://[$host]:$port" else "https://$host:$port"

    init {
        val (c, t) = buildPinnedClientWithManager(pinnedFp, readTimeoutSec = readTimeoutSec)
        client = c
        trust = t
        longClient = buildPinnedClientWithManager(pinnedFp, readTimeoutSec = 45, writeTimeoutSec = 15, connectTimeoutSec = 5).first
    }

    /** Fingerprint of the certificate presented during the last TLS handshake. */
    val lastSeenFingerprint: String?
        get() = trust.lastSeenFingerprint

    private fun mapError(t: Throwable): ApiException {
        var cause: Throwable? = t
        while (cause != null) {
            if (cause is CertificateException || cause is SSLException) {
                return ApiException("tls_mismatch", "Сертификат компьютера не совпадает с сохранённым. Требуется повторное подключение.")
            }
            cause = cause.cause
        }
        val message = when (t) {
            is SocketTimeoutException -> "Компьютер не отвечает"
            is IOException -> "Нет связи с компьютером"
            else -> "Ошибка сети: ${t.message ?: "неизвестно"}"
        }
        return ApiException("network_error", message)
    }

    private suspend fun executeRaw(
        method: String,
        path: String,
        body: JSONObject? = null,
        requestId: String? = null,
        authenticated: Boolean = true,
        clientOverride: OkHttpClient? = null,
    ): JSONObject {
        val builder = Request.Builder().url(base + path).header("Accept", "application/json")
        if (authenticated && !token.isNullOrEmpty()) {
            builder.header("Authorization", "Bearer $token")
        }
        val rid = requestId ?: if (method != "GET") UUID.randomUUID().toString() else null
        if (rid != null) builder.header("X-Request-Id", rid)
        val requestBody = if (method == "GET" || method == "HEAD") null else (body ?: JSONObject()).toString().toRequestBody(JSON_MEDIA)
        builder.method(method, requestBody)
        val request = builder.build()

        return suspendCancellableCoroutine { cont ->
            val call = (clientOverride ?: client).newCall(request)
            cont.invokeOnCancellation { runCatching { call.cancel() } }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    if (!cont.isActive) return
                    cont.resumeWithException(mapError(e))
                }

                override fun onResponse(call: Call, response: Response) {
                    if (!cont.isActive) {
                        response.close()
                        return
                    }
                    try {
                        response.use { resp ->
                            val raw = resp.body?.string().orEmpty()
                            val json = try {
                                if (raw.isBlank()) JSONObject() else JSONObject(raw)
                            } catch (e: Exception) {
                                throw ApiException("bad_response", "Некорректный ответ компьютера", resp.code)
                            }
                            if (resp.isSuccessful && json.optBoolean("ok", false)) {
                                cont.resume(json.optJSONObject("result") ?: JSONObject())
                                return
                            }
                            val err = json.optJSONObject("error")
                            var code = err?.optString("code", "") ?: ""
                            var message = err?.optString("message", "") ?: ""
                            if (resp.code == 401) {
                                code = "unauthorized"
                                if (message.isBlank()) message = "Требуется повторное подключение"
                            }
                            if (code.isBlank()) code = "http_${resp.code}"
                            if (message.isBlank()) message = "Ошибка компьютера (HTTP ${resp.code})"
                            cont.resumeWithException(ApiException(code, message, resp.code))
                        }
                    } catch (e: ApiException) {
                        if (cont.isActive) cont.resumeWithException(e)
                    } catch (e: Exception) {
                        if (cont.isActive) cont.resumeWithException(mapError(e))
                    }
                }
            })
        }
    }

    private suspend fun execute(method: String, path: String, body: JSONObject? = null, requestId: String? = null): JSONObject =
        executeRaw(method, path, body, requestId)

    // -- Automatic pairing (no confirmation on the PC) ---------------------------
    /**
     * Calls /ping with a fresh nonce, verifies the PC's HMAC proof bound to the observed
     * TLS certificate, and returns PC info + the fingerprint to pin.
     */
    suspend fun probeIdentity(nonce: String): Pair<PcInfo, String> {
        val r = executeRaw("GET", "/api/v1/ping?nonce=$nonce", authenticated = false)
        val fp = lastSeenFingerprint ?: throw ApiException("tls_error", "Не удалось получить сертификат компьютера")
        val api = r.optInt("api", 0)
        if (api < 2 || !r.optBoolean("auto_pair", false)) {
            throw ApiException("unsupported_pc", "На компьютере установлена несовместимая версия System32_cmd. Обновите программу на ПК.")
        }
        val pcId = r.str("pc_id")
        val proof = r.str("proof").lowercase()
        val expected = LinkCrypto.pingProof(nonce, fp, pcId)
        if (!LinkCrypto.constantTimeEquals(expected, proof)) {
            throw ApiException("pairing_denied", "Компьютер не подтвердил ключ устройства. Возможно, это посторонний сервер в сети.")
        }
        return Pair(
            PcInfo(
                pcName = r.str("name"),
                pcVersion = r.str("version"),
                pcId = pcId,
                apiVersion = api,
                locked = false,
                frozenCount = 0,
                playActive = false,
            ),
            fp,
        )
    }

    suspend fun autoPair(deviceId: String, deviceName: String, probeInfo: PcInfo, pinnedFp: String, nonce: String): Pair<PairOutcome, String> {
        val proof = LinkCrypto.pairProof(deviceId, probeInfo.pcId, pinnedFp, nonce)
        val body = JSONObject()
            .put("device_id", deviceId)
            .put("device_name", deviceName)
            .put("nonce", nonce)
            .put("proof", proof)
        val r = executeRaw("POST", "/api/v1/pair/auto", body, authenticated = false)
        val fp = lastSeenFingerprint ?: throw ApiException("tls_error", "Не удалось получить сертификат компьютера")
        val outcome = PairOutcome(
            token = r.str("token"),
            deviceId = r.str("device_id"),
            pcName = r.str("pc_name"),
            pcVersion = r.str("pc_version"),
            pcId = r.str("pc_id"),
            tlsFp = r.str("tls_fp"),
        )
        return Pair(outcome, fp)
    }

    // -- Authenticated API --------------------------------------------------------
    suspend fun getInfo(): PcInfo {
        val r = execute("GET", "/api/v1/info")
        return PcInfo(
            pcName = r.str("pc_name"),
            pcVersion = r.str("pc_version"),
            pcId = r.str("pc_id"),
            apiVersion = r.optInt("api_version", 2),
            locked = r.optBoolean("locked", false),
            frozenCount = r.optInt("frozen_count", 0),
            playActive = r.optBoolean("play_active", false),
            lockState = r.str("lock_state").ifEmpty { "idle" },
            tlsFpShort = r.strOrNull("tls_fp_short"),
        )
    }

    suspend fun getState(): PcState {
        val r = execute("GET", "/api/v1/state")
        val frozenArr = r.optJSONArray("frozen") ?: JSONArray()
        val frozen = ArrayList<String>(frozenArr.length())
        for (i in 0 until frozenArr.length()) frozen.add(frozenArr.optString(i))
        val playObj = r.optJSONObject("play")
        return PcState(
            pcVersion = r.str("pc_version"),
            locked = r.optBoolean("locked", false),
            workstationLocked = r.optBoolean("workstation_locked", false),
            frozen = frozen,
            playActive = r.optBoolean("play_active", false),
            lock = parseLockState(r.optJSONObject("lock")),
            serverTime = r.optDouble("server_time", 0.0),
            playExe = playObj?.strOrNull("exe"),
            playMinimized = playObj?.optInt("minimized", 0) ?: 0,
            playMode = playObj?.str("mode").orEmpty().ifEmpty { "launch" },
            playUsername = playObj?.strOrNull("username"),
            playPlaceId = if (playObj != null && playObj.has("place_id") && !playObj.isNull("place_id")) playObj.optLong("place_id") else null,
            playPlaceName = playObj?.strOrNull("place_name"),
        )
    }

    suspend fun getApps(includeIcons: Boolean = true): List<AppInfo> {
        val q = if (includeIcons) "?include_icons=1" else "?include_icons=0"
        val r = execute("GET", "/api/v1/apps$q")
        val arr = r.optJSONArray("apps") ?: JSONArray()
        val out = ArrayList<AppInfo>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            out.add(parseApp(o))
        }
        return out
    }

    private fun parseApp(o: JSONObject): AppInfo = AppInfo(
        id = o.str("id"),
        name = o.str("name"),
        exe = o.str("exe"),
        iconBase64 = o.strOrNull("icon"),
        pids = o.intList("pids"),
        frozen = o.optBoolean("frozen", false),
        status = o.str("status").ifEmpty { if (o.optBoolean("frozen", false)) "frozen" else "active" },
        title = o.str("title"),
        frozenAppId = o.strOrNull("frozen_app_id"),
        error = o.strOrNull("error"),
        rejectedLaunches = o.optInt("rejected_launches", 0),
    )

    suspend fun setAppFrozen(appId: String, frozen: Boolean, requestId: String? = null): AppInfo {
        val r = execute("POST", "/api/v1/apps/$appId/freeze", JSONObject().put("frozen", frozen), requestId)
        val o = r.optJSONObject("app") ?: JSONObject()
        return parseApp(o)
    }

    // -- Play (Roblox client) -----------------------------------------------------
    private fun parsePlayResult(r: JSONObject): PlayResult = PlayResult(
        playing = r.optBoolean("playing", false),
        app = r.str("app").ifEmpty { "Roblox" },
        exe = r.str("exe"),
        method = r.str("method"),
        foreground = r.optBoolean("foreground", false),
        minimized = r.optInt("minimized", 0),
        totalMinimized = r.optInt("total_minimized", r.optInt("minimized", 0)),
        mode = r.str("mode").ifEmpty { "launch" },
        username = r.strOrNull("username"),
        placeId = if (r.has("place_id") && !r.isNull("place_id")) r.optLong("place_id") else null,
        placeName = r.strOrNull("place_name"),
    )

    suspend fun play(mode: String = "launch", username: String? = null, place: String? = null): PlayResult {
        val body = JSONObject().put("mode", mode)
        if (!username.isNullOrBlank()) body.put("username", username.trim())
        if (!place.isNullOrBlank()) body.put("place", place.trim())
        val r = executeRaw("POST", "/api/v1/play", body, clientOverride = longClient)
        return parsePlayResult(r)
    }

    suspend fun getPlayProfile(): RobloxProfile {
        val r = execute("GET", "/api/v1/play/profile")
        return RobloxProfile(username = r.str("username"), place = r.str("place"))
    }

    suspend fun playRestore(): RestoreResult {
        val r = execute("POST", "/api/v1/play/restore", JSONObject())
        return RestoreResult(restored = r.optInt("restored", 0), playing = r.optBoolean("playing", false))
    }

    // -- Screamers ---------------------------------------------------------------
    suspend fun getScreamers(): List<ScreamerInfo> {
        val r = execute("GET", "/api/v1/screamers")
        val arr = r.optJSONArray("items") ?: JSONArray()
        val out = ArrayList<ScreamerInfo>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val id = o.str("id")
            if (id.isBlank()) continue
            out.add(
                ScreamerInfo(
                    id = id,
                    name = o.str("name").ifEmpty { id },
                    durationSec = o.optDouble("duration_sec", 3.5),
                    source = o.str("source").ifEmpty { "generated" },
                )
            )
        }
        return out
    }

    suspend fun triggerScreamer(id: String): ScreamerTriggerResult {
        val r = execute("POST", "/api/v1/screamers/trigger", JSONObject().put("id", id))
        return ScreamerTriggerResult(
            id = r.str("id").ifEmpty { id },
            name = r.str("name"),
            durationSec = r.optDouble("duration_sec", 3.5),
            startedAt = r.optDouble("started_at", 0.0),
        )
    }

    // -- ByeByeDima Lock ----------------------------------------------------------
    suspend fun getLockState(): LockState {
        val r = execute("GET", "/api/v1/lock/state")
        return parseLockState(r) ?: LockState("idle", null, null, null, null, null, false, null, null, 0.0)
    }

    suspend fun scheduleLock(startDelaySec: Long, durationSec: Long, pin: String, requestId: String? = null): LockState {
        val body = JSONObject()
            .put("start_delay_sec", startDelaySec)
            .put("duration_sec", durationSec)
            .put("pin", pin)
        val r = execute("POST", "/api/v1/lock/schedule", body, requestId)
        return parseLockState(r) ?: throw ApiException("bad_response", "Некорректный ответ планировщика")
    }

    suspend fun cancelLock(requestId: String? = null): LockState {
        val r = execute("POST", "/api/v1/lock/cancel", JSONObject(), requestId)
        return parseLockState(r) ?: LockState("idle", null, null, null, null, null, false, null, null, 0.0)
    }

    // -- Chat ----------------------------------------------------------------------
    private fun parseChatMessage(o: JSONObject): ChatMessage = ChatMessage(
        id = o.str("id"),
        text = o.str("text"),
        createdAt = o.optDouble("created_at", 0.0),
        deliveredAt = o.dblOrNull("delivered_at"),
        shownAt = o.dblOrNull("shown_at"),
        status = o.str("status").ifEmpty { "delivered" },
        ttlSec = o.optDouble("ttl_sec", 120.0),
        kind = o.str("kind").ifEmpty { "text" },
        sticker = o.strOrNull("sticker"),
        textScale = o.optDouble("text_scale", 1.0).let { if (it.isFinite() && it > 0.0) it else 1.0 },
        hasImage = o.optBoolean("has_image", false),
        imageUrl = o.strOrNull("image_url"),
    )

    private fun parseChatSettings(o: JSONObject): ChatSettings {
        val stickers = ArrayList<String>()
        o.optJSONArray("stickers")?.let { arr ->
            for (i in 0 until arr.length()) arr.optString(i, "").takeIf { it.isNotBlank() }?.let { stickers.add(it) }
        }
        return ChatSettings(
            ttlSec = o.optDouble("ttl_sec", 120.0),
            ttlMin = o.optDouble("ttl_min", 5.0),
            ttlMax = o.optDouble("ttl_max", 86400.0),
            textScaleMin = o.optDouble("text_scale_min", 0.6),
            textScaleMax = o.optDouble("text_scale_max", 1.8),
            stickers = stickers,
        )
    }

    suspend fun getChatMessages(limit: Int = 200, since: Double? = null): List<ChatMessage> {
        val q = StringBuilder("?limit=$limit")
        if (since != null) q.append("&since=$since")
        val r = execute("GET", "/api/v1/chat/messages$q")
        val arr = r.optJSONArray("messages") ?: JSONArray()
        val out = ArrayList<ChatMessage>(arr.length())
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            out.add(parseChatMessage(o))
        }
        return out
    }

    private fun chatPayload(
        kind: String,
        text: String?,
        sticker: String?,
        imageBase64: String?,
        ttlSec: Double?,
        textScale: Double,
    ): JSONObject {
        val body = JSONObject()
            .put("kind", kind)
            .put("text_scale", textScale)
        if (!text.isNullOrBlank()) body.put("text", text.trim())
        if (kind == "sticker" && !sticker.isNullOrBlank()) body.put("sticker", sticker)
        if (kind == "photo" && !imageBase64.isNullOrBlank()) body.put("image_base64", imageBase64)
        if (ttlSec != null) body.put("ttl_sec", ttlSec)
        return body
    }

    suspend fun sendChatMessage(
        text: String,
        ttlSec: Double? = null,
        textScale: Double = 1.0,
        requestId: String? = null,
    ): ChatMessage {
        val body = chatPayload("text", text, null, null, ttlSec, textScale)
        return parseChatMessage(execute("POST", "/api/v1/chat/messages", body, requestId))
    }

    suspend fun sendChatSticker(
        sticker: String,
        caption: String? = null,
        ttlSec: Double? = null,
        textScale: Double = 1.0,
        requestId: String? = null,
    ): ChatMessage {
        val body = chatPayload("sticker", caption, sticker, null, ttlSec, textScale)
        return parseChatMessage(execute("POST", "/api/v1/chat/messages", body, requestId))
    }

    suspend fun sendChatPhoto(
        imageBase64: String,
        caption: String? = null,
        ttlSec: Double? = null,
        textScale: Double = 1.0,
        requestId: String? = null,
    ): ChatMessage {
        val body = chatPayload("photo", caption, null, imageBase64, ttlSec, textScale)
        return parseChatMessage(execute("POST", "/api/v1/chat/messages", body, requestId))
    }

    suspend fun getChatSettings(): ChatSettings =
        parseChatSettings(execute("GET", "/api/v1/chat/settings"))

    suspend fun setChatSettings(ttlSec: Double): ChatSettings =
        parseChatSettings(execute("POST", "/api/v1/chat/settings", JSONObject().put("ttl_sec", ttlSec)))

    /** Authenticated binary download of a chat photo (the endpoint is not JSON). */
    suspend fun getChatMedia(id: String): ByteArray {
        val builder = Request.Builder().url("$base/api/v1/chat/media/$id").header("Accept", "image/*")
        if (!token.isNullOrEmpty()) builder.header("Authorization", "Bearer $token")
        val request = builder.get().build()
        return suspendCancellableCoroutine { cont ->
            val call = client.newCall(request)
            cont.invokeOnCancellation { runCatching { call.cancel() } }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    if (cont.isActive) cont.resumeWithException(mapError(e))
                }

                override fun onResponse(call: Call, response: Response) {
                    if (!cont.isActive) {
                        response.close()
                        return
                    }
                    try {
                        response.use { resp ->
                            val raw = resp.body?.bytes() ?: ByteArray(0)
                            if (resp.isSuccessful && raw.isNotEmpty()) {
                                cont.resume(raw)
                                return
                            }
                            val json = runCatching { JSONObject(raw.toString(Charsets.UTF_8)) }.getOrNull()
                            val err = json?.optJSONObject("error")
                            var code = err?.optString("code", "") ?: ""
                            var message = err?.optString("message", "") ?: ""
                            if (resp.code == 401) {
                                code = "unauthorized"
                                if (message.isBlank()) message = "Требуется повторное подключение"
                            }
                            if (code.isBlank()) code = "http_${resp.code}"
                            if (message.isBlank()) message = "Не удалось загрузить фото (HTTP ${resp.code})"
                            cont.resumeWithException(ApiException(code, message, resp.code))
                        }
                    } catch (e: ApiException) {
                        if (cont.isActive) cont.resumeWithException(e)
                    } catch (e: Exception) {
                        if (cont.isActive) cont.resumeWithException(mapError(e))
                    }
                }
            })
        }
    }

    // -- Screen time -----------------------------------------------------------------
    suspend fun getScreenTimeReport(period: String, from: Double? = null, to: Double? = null): ScreenTimeReport {
        val q = StringBuilder("?period=$period")
        if (from != null) q.append("&from=$from")
        if (to != null) q.append("&to=$to")
        val r = execute("GET", "/api/v1/screentime/report$q")
        val s = r.optJSONObject("summary") ?: JSONObject()
        val topObj = s.optJSONObject("top_app")
        val top = topObj?.let { TopApp(it.str("id"), it.str("name"), it.optLong("seconds", 0), it.strOrNull("icon")) }
        val summary = ScreenTimeSummary(
            totalSeconds = s.optLong("total_seconds", 0),
            activeSeconds = s.optLong("active_seconds", 0),
            idleSeconds = s.optLong("idle_seconds", 0),
            appSeconds = s.optLong("app_seconds", 0),
            launches = s.optInt("launches", 0),
            topApp = top,
            avgPerDaySeconds = s.optLong("avg_per_day_seconds", 0),
            changePercent = s.dblOrNull("change_percent"),
            prevTotalSeconds = if (s.has("prev_total_seconds") && !s.isNull("prev_total_seconds")) s.optLong("prev_total_seconds") else null,
            days = s.optInt("days", 1),
        )
        val apps = ArrayList<AppUsage>()
        val appsArr = r.optJSONArray("apps") ?: JSONArray()
        for (i in 0 until appsArr.length()) {
            val o = appsArr.optJSONObject(i) ?: continue
            apps.add(
                AppUsage(
                    id = o.str("id"),
                    name = o.str("name"),
                    exe = o.str("exe"),
                    iconBase64 = o.strOrNull("icon"),
                    seconds = o.optLong("seconds", 0),
                    percent = o.optDouble("percent", 0.0),
                    launches = o.optInt("launches", 0),
                )
            )
        }
        val c = r.optJSONObject("charts") ?: JSONObject()
        fun points(key: String): List<ChartPoint> {
            val arr = c.optJSONArray(key) ?: return emptyList()
            val out = ArrayList<ChartPoint>(arr.length())
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                out.add(
                    ChartPoint(
                        key = o.str("key"),
                        label = o.str("label"),
                        start = o.optDouble("start", 0.0),
                        end = o.optDouble("end", 0.0),
                        totalSeconds = o.optLong("total_seconds", 0),
                        activeSeconds = o.optLong("active_seconds", 0),
                        idleSeconds = o.optLong("idle_seconds", 0),
                        appSeconds = o.optLong("app_seconds", 0),
                        current = o.optBoolean("current", false),
                    )
                )
            }
            return out
        }
        val charts = ScreenTimeCharts(
            granularity = c.str("granularity").ifEmpty { "day" },
            series = points("series"),
            weekly = points("weekly"),
            monthly = points("monthly"),
            yearly = points("yearly"),
        )
        return ScreenTimeReport(
            period = r.str("period"),
            from = r.optDouble("from", 0.0),
            to = r.optDouble("to", 0.0),
            serverTime = r.optDouble("server_time", 0.0),
            summary = summary,
            apps = apps,
            charts = charts,
        )
    }

    // -- Updates -----------------------------------------------------------------
    suspend fun checkPcUpdate(): PcUpdateCheck {
        val r = execute("POST", "/api/v1/update/check", JSONObject())
        return PcUpdateCheck(
            configured = r.optBoolean("configured", true),
            available = r.optBoolean("available", false),
            currentVersion = r.str("current_version"),
            latestVersion = r.strOrNull("latest_version"),
            notes = r.strOrNull("notes"),
            size = if (r.has("size") && !r.isNull("size")) r.optLong("size") else null,
            releaseTag = r.strOrNull("release_tag"),
            reason = r.strOrNull("reason"),
        )
    }

    suspend fun applyPcUpdate(): JSONObject = execute("POST", "/api/v1/update/apply", JSONObject())

    suspend fun getPcUpdateStatus(): PcUpdateJob {
        val r = execute("GET", "/api/v1/update/status")
        return PcUpdateJob(
            state = r.str("state").ifEmpty { "idle" },
            progress = r.optInt("progress", 0),
            version = r.strOrNull("version"),
            error = r.strOrNull("error"),
            code = r.strOrNull("code"),
        )
    }

    companion object {
        /** Bootstrap client used for the initial /ping proof and /pair/auto request. */
        fun bootstrapClient(host: String, port: Int): PcApiClient =
            PcApiClient(host, port, null, null, readTimeoutSec = 15)
    }
}
