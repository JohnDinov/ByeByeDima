package com.byebyedima.mobile.data

import android.content.Context
import com.byebyedima.mobile.core.Pairing
import java.util.UUID

/**
 * Persistent local state: pairing credentials, last PC endpoint and the active
 * sleep timer. Survives app updates because it lives in private SharedPreferences
 * (never in cache) and is excluded from cloud backup.
 */
class SettingsStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    val deviceId: String
        get() {
            val existing = prefs.getString(KEY_DEVICE_ID, null)
            if (!existing.isNullOrEmpty()) return existing
            val generated = UUID.randomUUID().toString()
            prefs.edit().putString(KEY_DEVICE_ID, generated).apply()
            return generated
        }

    fun pairing(): Pairing? {
        val pcId = prefs.getString(KEY_PC_ID, null) ?: return null
        val token = prefs.getString(KEY_TOKEN, null) ?: return null
        val fp = prefs.getString(KEY_TLS_FP, null) ?: return null
        val host = prefs.getString(KEY_HOST, null) ?: return null
        val port = prefs.getInt(KEY_PORT, DEFAULT_PORT)
        val name = prefs.getString(KEY_PC_NAME, null) ?: "Компьютер"
        val version = prefs.getString(KEY_PC_VERSION, null) ?: ""
        return Pairing(pcId, host, port, token, fp, name, version)
    }

    fun savePairing(p: Pairing) {
        prefs.edit()
            .putString(KEY_PC_ID, p.pcId)
            .putString(KEY_HOST, p.host)
            .putInt(KEY_PORT, p.port)
            .putString(KEY_TOKEN, p.token)
            .putString(KEY_TLS_FP, p.tlsFp)
            .putString(KEY_PC_NAME, p.pcName)
            .putString(KEY_PC_VERSION, p.pcVersion)
            .apply()
    }

    fun updateEndpoint(host: String, port: Int) {
        prefs.edit().putString(KEY_HOST, host).putInt(KEY_PORT, port).apply()
    }

    fun updatePcMeta(pcName: String, pcVersion: String) {
        prefs.edit().putString(KEY_PC_NAME, pcName).putString(KEY_PC_VERSION, pcVersion).apply()
    }

    fun clearPairing() {
        prefs.edit()
            .remove(KEY_PC_ID)
            .remove(KEY_HOST)
            .remove(KEY_PORT)
            .remove(KEY_TOKEN)
            .remove(KEY_TLS_FP)
            .remove(KEY_PC_NAME)
            .remove(KEY_PC_VERSION)
            .apply()
    }

    // -- Sleep timer persistence ------------------------------------------------
    val sleepActive: Boolean get() = prefs.getBoolean(KEY_SLEEP_ACTIVE, false)
    val sleepEndEpochMs: Long get() = prefs.getLong(KEY_SLEEP_END, 0L)
    val sleepDurationSec: Long get() = prefs.getLong(KEY_SLEEP_DURATION, 0L)
    val sleepPcName: String? get() = prefs.getString(KEY_SLEEP_PC, null)

    fun setSleepSession(endEpochMs: Long, durationSec: Long, pcName: String?) {
        prefs.edit()
            .putBoolean(KEY_SLEEP_ACTIVE, true)
            .putLong(KEY_SLEEP_END, endEpochMs)
            .putLong(KEY_SLEEP_DURATION, durationSec)
            .putString(KEY_SLEEP_PC, pcName)
            .commit()
    }

    fun clearSleep() {
        prefs.edit()
            .putBoolean(KEY_SLEEP_ACTIVE, false)
            .remove(KEY_SLEEP_END)
            .remove(KEY_SLEEP_DURATION)
            .remove(KEY_SLEEP_PC)
            .commit()
    }

    // -- Chat preferences (local mirror; the PC stores the default TTL too) ---
    val chatTtlSec: Double get() = prefs.getFloat(KEY_CHAT_TTL, 120f).toDouble().coerceIn(5.0, 86400.0)
    val chatTextScale: Float get() = prefs.getFloat(KEY_CHAT_SCALE, 1f).coerceIn(0.6f, 1.8f)

    fun setChatTtlSec(ttlSec: Double) {
        prefs.edit().putFloat(KEY_CHAT_TTL, ttlSec.coerceIn(5.0, 86400.0).toFloat()).apply()
    }

    fun setChatTextScale(scale: Float) {
        prefs.edit().putFloat(KEY_CHAT_SCALE, scale.coerceIn(0.6f, 1.8f)).apply()
    }

    companion object {
        private const val PREFS = "bbd_settings"
        private const val KEY_DEVICE_ID = "device_id"
        private const val KEY_PC_ID = "paired_pc_id"
        private const val KEY_HOST = "paired_host"
        private const val KEY_PORT = "paired_port"
        private const val KEY_TOKEN = "paired_token"
        private const val KEY_TLS_FP = "paired_tls_fp"
        private const val KEY_PC_NAME = "paired_pc_name"
        private const val KEY_PC_VERSION = "paired_pc_version"
        private const val KEY_SLEEP_ACTIVE = "sleep_active"
        private const val KEY_SLEEP_END = "sleep_end_ms"
        private const val KEY_SLEEP_DURATION = "sleep_duration_sec"
        private const val KEY_SLEEP_PC = "sleep_pc_name"
        private const val KEY_CHAT_TTL = "chat_ttl_sec"
        private const val KEY_CHAT_SCALE = "chat_text_scale"
        const val DEFAULT_PORT = 47822
    }
}
