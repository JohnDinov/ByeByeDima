package com.byebyedima.mobile.data

import android.content.Context
import android.util.Base64
import com.byebyedima.mobile.BuildConfig
import com.byebyedima.mobile.core.MobileUpdateInfo
import com.byebyedima.mobile.core.SemVer
import com.byebyedima.mobile.core.UpdateException
import com.byebyedima.mobile.core.isNewerVersion
import com.byebyedima.mobile.core.parseSemVer
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.IOException
import java.net.URL
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.coroutines.cancellation.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONObject
import kotlin.coroutines.coroutineContext

sealed interface MobileUpdateResult {
    data class Available(val info: MobileUpdateInfo, val currentVersion: String) : MobileUpdateResult
    data class UpToDate(val currentVersion: String, val latestVersion: String?) : MobileUpdateResult
}

/**
 * Independent mobile updater: GitHub Releases (tag prefix mobile-v) ->
 * RELEASE.json -> SHA-256 + ECDSA P-256 signature -> system APK installer.
 */
class UpdateRepository(context: Context) {
    private val appContext = context.applicationContext
    private val apiBase = BuildConfig.UPDATE_API_BASE.trimEnd('/')
    private val owner = BuildConfig.UPDATE_REPO_OWNER.trim()
    private val repo = BuildConfig.UPDATE_REPO_NAME.trim()
    val currentVersion: String = BuildConfig.VERSION_NAME

    private val localBase: Boolean = runCatching {
        (URL(apiBase).host ?: "").lowercase(Locale.US) in LOCAL_HOSTS
    }.getOrDefault(false)

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    val isConfigured: Boolean
        get() = repoConfigured() && BuildConfig.UPDATE_PUBLIC_KEY_B64.isNotBlank()

    private fun repoConfigured(): Boolean {
        if (!Regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$").matches("$owner/$repo")) return false
        if (owner.uppercase(Locale.US) in setOf("OWNER", "USERNAME", "YOUR_GITHUB_USERNAME")) return false
        return true
    }

    private fun urlAllowed(url: HttpUrl): Boolean {
        val host = url.host.lowercase(Locale.US)
        val allowed = GITHUB_HOSTS + if (localBase) LOCAL_HOSTS else emptySet()
        if (host !in allowed) return false
        if (url.scheme == "https") return true
        return url.scheme == "http" && localBase && host in LOCAL_HOSTS
    }

    private fun openSafe(urlString: String, accept: String, networkErrorCode: String = "update_check_failed"): Response {
        var current = urlString.toHttpUrlOrNull()
            ?: throw UpdateException(networkErrorCode, "Некорректный адрес обновления")
        var hops = 0
        while (true) {
            if (!urlAllowed(current)) {
                throw UpdateException("update_verification_failed", "Недоверенный адрес обновления заблокирован")
            }
            val request = Request.Builder()
                .url(current)
                .header("User-Agent", "ByeByeDima-Mobile/${BuildConfig.VERSION_NAME}")
                .header("Accept", accept)
                .build()
            val response = try {
                client.newCall(request).execute()
            } catch (e: IOException) {
                throw UpdateException(networkErrorCode, "Нет связи с GitHub: ${e.message ?: "сеть недоступна"}")
            }
            if (response.isRedirect) {
                val location = response.header("Location")
                response.close()
                if (location.isNullOrBlank() || hops >= 5) {
                    throw UpdateException(networkErrorCode, "Слишком много перенаправлений от GitHub")
                }
                current = current.resolve(location)
                    ?: throw UpdateException(networkErrorCode, "Некорректное перенаправление от GitHub")
                hops++
                continue
            }
            return response
        }
    }

    private fun readLimited(response: Response, maxBytes: Long): ByteArray {
        val body = response.body ?: return ByteArray(0)
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(16 * 1024)
        body.byteStream().use { input ->
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                if (out.size() + n > maxBytes) {
                    throw UpdateException("update_check_failed", "Ответ GitHub слишком большой")
                }
                out.write(buffer, 0, n)
            }
        }
        return out.toByteArray()
    }

    private fun httpErrorMessage(code: Int): String = when (code) {
        404 -> "Репозиторий или релиз не найден на GitHub (404)"
        403, 429 -> "GitHub временно ограничил запросы. Попробуйте позже"
        else -> "GitHub вернул ошибку HTTP $code"
    }

    private fun getJsonObject(url: String): JSONObject {
        openSafe(url, "application/vnd.github+json").use { resp ->
            if (!resp.isSuccessful) throw UpdateException("update_check_failed", httpErrorMessage(resp.code))
            val text = String(readLimited(resp, MAX_MANIFEST_BYTES), Charsets.UTF_8)
            return try {
                JSONObject(text)
            } catch (e: Exception) {
                throw UpdateException("update_check_failed", "GitHub вернул некорректный ответ")
            }
        }
    }

    private fun getManifest(url: String): JSONObject {
        openSafe(url, "application/octet-stream").use { resp ->
            if (!resp.isSuccessful) throw UpdateException("update_check_failed", "Не удалось получить манифест обновления (HTTP ${resp.code})")
            val text = String(readLimited(resp, MAX_MANIFEST_BYTES), Charsets.UTF_8)
            return try {
                JSONObject(text)
            } catch (e: Exception) {
                throw UpdateException("update_verification_failed", "Манифест обновления повреждён")
            }
        }
    }

    private data class Candidate(
        val version: String,
        val semver: SemVer,
        val tag: String,
        val notes: String,
        val publishedAt: String,
        val manifestUrl: String,
    )

    private fun listCandidates(): List<Candidate> {
        val url = "$apiBase/repos/$owner/$repo/releases?per_page=30"
        val rawText: String
        openSafe(url, "application/vnd.github+json").use { resp ->
            if (!resp.isSuccessful) throw UpdateException("update_check_failed", httpErrorMessage(resp.code))
            rawText = String(readLimited(resp, 2 * 1024 * 1024), Charsets.UTF_8)
        }
        val array = try {
            JSONArray(rawText)
        } catch (e: Exception) {
            throw UpdateException("update_check_failed", "Неожиданный формат ответа GitHub")
        }
        val out = ArrayList<Candidate>()
        for (i in 0 until array.length()) {
            val raw = array.optJSONObject(i) ?: continue
            if (raw.optBoolean("draft", false) || raw.optBoolean("prerelease", false)) continue
            val tag = raw.optString("tag_name", "")
            if (!tag.startsWith("mobile-v")) continue
            val version = tag.removePrefix("mobile-v")
            val semver = parseSemVer(version) ?: continue
            val assets = raw.optJSONArray("assets") ?: continue
            var manifestUrl: String? = null
            for (j in 0 until assets.length()) {
                val asset = assets.optJSONObject(j) ?: continue
                if (asset.optString("name") == "RELEASE.json") {
                    manifestUrl = asset.optString("browser_download_url", "")
                    break
                }
            }
            if (manifestUrl.isNullOrBlank()) continue
            out.add(
                Candidate(
                    version = version,
                    semver = semver,
                    tag = tag,
                    notes = raw.optString("body", "").trim().take(4000),
                    publishedAt = raw.optString("published_at", ""),
                    manifestUrl = manifestUrl,
                )
            )
        }
        out.sortWith(compareByDescending<Candidate> { it.semver })
        return out
    }

    private fun loadManifest(candidate: Candidate): MobileUpdateInfo {
        val manifestUrl = candidate.manifestUrl.toHttpUrlOrNull()
            ?: throw UpdateException("update_check_failed", "Некорректный адрес манифеста")
        if (!urlAllowed(manifestUrl)) throw UpdateException("update_verification_failed", "Недоверенный адрес манифеста обновления")
        val manifest = getManifest(candidate.manifestUrl)
        if (manifest.optInt("schema", 0) != 1) throw UpdateException("update_verification_failed", "Неподдерживаемая версия схемы манифеста")
        if (manifest.optString("channel") != "mobile") throw UpdateException("update_verification_failed", "Манифест относится к другому приложению")
        if (manifest.optString("version") != candidate.version) throw UpdateException("update_verification_failed", "Версия в манифесте не совпадает с релизом")
        val asset = manifest.optJSONObject("assets")?.optJSONObject("mobile")
            ?: throw UpdateException("update_verification_failed", "В манифесте нет файла для Android")
        val assetUrl = asset.optString("url", "")
        val sha = asset.optString("sha256", "").lowercase(Locale.US)
        val sig = asset.optString("sig", "")
        val size = asset.optLong("size", 0)
        if (!Regex("^[0-9a-f]{64}$").matches(sha)) throw UpdateException("update_verification_failed", "Некорректная контрольная сумма в манифесте")
        if (size <= 0 || size > MAX_APK_BYTES) throw UpdateException("update_verification_failed", "Некорректный размер APK в манифесте")
        val parsedUrl = assetUrl.toHttpUrlOrNull() ?: throw UpdateException("update_verification_failed", "Некорректный адрес APK")
        if (!urlAllowed(parsedUrl)) throw UpdateException("update_verification_failed", "Недоверенный адрес загрузки APK")
        val sigBytes = try {
            Base64.decode(sig, Base64.DEFAULT)
        } catch (e: Exception) {
            throw UpdateException("update_verification_failed", "Некорректная подпись в манифесте")
        }
        if (sigBytes.size !in 64..80) throw UpdateException("update_verification_failed", "Некорректная подпись в манифесте")
        return MobileUpdateInfo(
            version = candidate.version,
            tag = candidate.tag,
            notes = manifest.optString("notes", candidate.notes).ifBlank { candidate.notes }.take(4000),
            size = size,
            assetName = asset.optString("name", "ByeByeDima_Mobile-${candidate.version}.apk"),
            assetUrl = assetUrl,
            sha256 = sha,
            sig = sig,
            publishedAt = manifest.optString("published_at", candidate.publishedAt),
        )
    }

    suspend fun checkForUpdate(): MobileUpdateResult = withContext(Dispatchers.IO) {
        if (!isConfigured) {
            throw UpdateException("update_not_configured", "Репозиторий обновлений не настроен")
        }
        val candidates = listCandidates()
        if (candidates.isEmpty()) {
            return@withContext MobileUpdateResult.UpToDate(currentVersion, null)
        }
        val info = loadManifest(candidates.first())
        if (isNewerVersion(info.version, currentVersion)) {
            MobileUpdateResult.Available(info, currentVersion)
        } else {
            MobileUpdateResult.UpToDate(currentVersion, info.version)
        }
    }

    suspend fun downloadAndVerify(info: MobileUpdateInfo, onProgress: (Int) -> Unit): File = withContext(Dispatchers.IO) {
        val dir = File(appContext.cacheDir, "updates").apply { mkdirs() }
        val finalFile = File(dir, "ByeByeDima_Mobile-${info.version}.apk")
        val partFile = File(dir, finalFile.name + ".part")
        // Remove older downloaded packages to keep cache small.
        runCatching {
            dir.listFiles()?.forEach { f ->
                if (f.name != finalFile.name && (f.name.endsWith(".apk") || f.name.endsWith(".part"))) f.delete()
            }
        }
        partFile.delete()
        try {
            openSafe(info.assetUrl, "application/octet-stream", networkErrorCode = "update_download_failed").use { resp ->
                if (!resp.isSuccessful) throw UpdateException("update_download_failed", "Ошибка загрузки обновления (HTTP ${resp.code})")
                val body = resp.body ?: throw UpdateException("update_download_failed", "Пустой ответ сервера загрузки")
                val total = body.contentLength().takeIf { it > 0 } ?: info.size
                var written = 0L
                var lastPct = -1
                body.byteStream().use { input ->
                    partFile.outputStream().use { output ->
                        val buffer = ByteArray(64 * 1024)
                        while (true) {
                            coroutineContext.ensureActive()
                            val n = input.read(buffer)
                            if (n < 0) break
                            written += n
                            if (written > MAX_APK_BYTES || written > info.size + 1024 * 1024) {
                                throw UpdateException("update_verification_failed", "Файл обновления превышает допустимый размер")
                            }
                            output.write(buffer, 0, n)
                            val pct = ((written * 100) / total.coerceAtLeast(1)).toInt().coerceIn(0, 99)
                            if (pct != lastPct) {
                                lastPct = pct
                                onProgress(pct)
                            }
                        }
                    }
                }
                if (written != info.size) {
                    throw UpdateException("update_verification_failed", "Размер загруженного файла не совпадает с манифестом")
                }
            }
            onProgress(100)
            if (!sha256Hex(partFile).equals(info.sha256, ignoreCase = true)) {
                throw UpdateException("update_verification_failed", "Контрольная сумма SHA-256 не совпадает")
            }
            if (!verifyApkSignature(partFile, info.sig)) {
                throw UpdateException("update_verification_failed", "Электронная подпись обновления недействительна")
            }
            if (finalFile.exists()) finalFile.delete()
            if (!partFile.renameTo(finalFile)) {
                partFile.copyTo(finalFile, overwrite = true)
                partFile.delete()
            }
            finalFile
        } catch (e: Exception) {
            partFile.delete()
            if (e is UpdateException || e is CancellationException) throw e
            throw UpdateException("update_download_failed", "Не удалось скачать обновление: ${e.message ?: "ошибка сети"}")
        }
    }

    private fun sha256Hex(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        FileInputStream(file).use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun verifyApkSignature(file: File, signatureB64: String): Boolean {
        return try {
            val keyBytes = Base64.decode(BuildConfig.UPDATE_PUBLIC_KEY_B64, Base64.DEFAULT)
            val publicKey = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(keyBytes))
            val verifier = Signature.getInstance("SHA256withECDSA")
            verifier.initVerify(publicKey)
            FileInputStream(file).use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    verifier.update(buffer, 0, n)
                }
            }
            verifier.verify(Base64.decode(signatureB64, Base64.DEFAULT))
        } catch (e: Exception) {
            false
        }
    }

    companion object {
        private val GITHUB_HOSTS = setOf(
            "github.com",
            "api.github.com",
            "objects.githubusercontent.com",
            "release-assets.githubusercontent.com",
            "github-releases.githubusercontent.com",
        )
        private val LOCAL_HOSTS = setOf("10.0.2.2", "127.0.0.1", "localhost", "::1")
        private const val MAX_MANIFEST_BYTES = 512L * 1024
        private const val MAX_APK_BYTES = 300L * 1024 * 1024
    }
}
