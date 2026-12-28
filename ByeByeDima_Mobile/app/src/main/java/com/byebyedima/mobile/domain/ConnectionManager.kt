package com.byebyedima.mobile.domain

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.PairOutcome
import com.byebyedima.mobile.core.Pairing
import com.byebyedima.mobile.core.PcInfo
import com.byebyedima.mobile.data.DiscoveryClient
import com.byebyedima.mobile.data.PcApiClient
import com.byebyedima.mobile.data.SettingsStore
import java.security.SecureRandom
import java.util.concurrent.atomic.AtomicReference
import kotlin.coroutines.cancellation.CancellationException
import kotlin.math.min
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

enum class ConnectionStatus { NOT_CONFIGURED, CONNECTING, CONNECTED, OFFLINE }

data class ConnectionUiState(
    val status: ConnectionStatus = ConnectionStatus.NOT_CONFIGURED,
    val pcName: String? = null,
    val pcVersion: String? = null,
    val pcId: String? = null,
    val host: String? = null,
    val port: Int? = null,
    val pcLocked: Boolean = false,
    val frozenCount: Int = 0,
    val playActive: Boolean = false,
    val authLost: Boolean = false,
    val lastError: String? = null,
    val connectedSince: Long? = null,
)

/**
 * Keeps the TLS connection to the paired PC alive and reconnects automatically.
 * Pairing is fully automatic (API v2): the phone proves knowledge of the shared
 * device-link secret and verifies the PC's HMAC proof bound to its TLS certificate —
 * no confirmation window ever appears on the PC.
 */
class ConnectionManager(
    context: Context,
    private val settings: SettingsStore,
    private val scope: CoroutineScope,
) {
    private val appContext = context.applicationContext
    private val discovery = DiscoveryClient()
    private val _state = MutableStateFlow(initialState())
    val state: StateFlow<ConnectionUiState> = _state.asStateFlow()

    private val apiRef = AtomicReference<PcApiClient?>(null)
    private val wake = Channel<Unit>(Channel.CONFLATED)
    private var monitorJob: Job? = null
    private var retryAttempt = 0
    private var authLostToken: String? = null
    private val rng = SecureRandom()

    private val deviceName: String =
        "${Build.MANUFACTURER} ${Build.MODEL}".trim().ifBlank { "Android" }.take(40)

    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            wake.trySend(Unit)
        }

        override fun onLost(network: Network) {
            wake.trySend(Unit)
        }

        override fun onUnavailable() {
            wake.trySend(Unit)
        }
    }

    init {
        runCatching {
            val cm = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            cm.registerDefaultNetworkCallback(networkCallback)
        }
        startMonitor()
    }

    private fun initialState(): ConnectionUiState {
        val p = settings.pairing() ?: return ConnectionUiState(status = ConnectionStatus.NOT_CONFIGURED)
        return ConnectionUiState(
            status = ConnectionStatus.CONNECTING,
            pcName = p.pcName,
            pcVersion = p.pcVersion,
            pcId = p.pcId,
            host = p.host,
            port = p.port,
        )
    }

    fun requireApi(): PcApiClient = apiRef.get() ?: throw ApiException("offline", "Нет связи с компьютером")

    fun currentApiOrNull(): PcApiClient? = apiRef.get()

    /** Requests an immediate health check / reconnect attempt. */
    fun kick() {
        wake.trySend(Unit)
    }

    /** Call after saving or clearing pairing credentials. */
    fun notifyPairingChanged() {
        apiRef.set(null)
        wake.trySend(Unit)
    }

    fun forgetPc() {
        settings.clearPairing()
        apiRef.set(null)
        _state.value = ConnectionUiState(status = ConnectionStatus.NOT_CONFIGURED)
        wake.trySend(Unit)
    }

    private fun markAuthLost(pairing: Pairing, message: String) {
        authLostToken = pairing.token
        apiRef.set(null)
        _state.value = ConnectionUiState(
            status = ConnectionStatus.OFFLINE,
            pcName = pairing.pcName,
            pcVersion = pairing.pcVersion,
            pcId = pairing.pcId,
            host = pairing.host,
            port = pairing.port,
            authLost = true,
            lastError = message,
        )
    }

    private fun markOffline(pairing: Pairing, message: String?) {
        _state.value = ConnectionUiState(
            status = ConnectionStatus.OFFLINE,
            pcName = pairing.pcName,
            pcVersion = pairing.pcVersion,
            pcId = pairing.pcId,
            host = pairing.host,
            port = pairing.port,
            authLost = false,
            lastError = message,
        )
    }

    private fun backoffMs(): Long {
        val attempt = min(retryAttempt, 4)
        retryAttempt += 1
        return min(15_000L, 1_000L shl attempt)
    }

    private fun randomNonce(): String {
        val bytes = ByteArray(16)
        rng.nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    private suspend fun tryRediscover(pairing: Pairing): Pairing? {
        val found = runCatching { discovery.discover(1600) }.getOrNull() ?: return null
        val match = found.firstOrNull { it.pcId == pairing.pcId && it.tlsFp.equals(pairing.tlsFp, ignoreCase = true) } ?: return null
        if (match.host != pairing.host || match.port != pairing.port) {
            settings.updateEndpoint(match.host, match.port)
            return pairing.copy(host = match.host, port = match.port)
        }
        return null
    }

    /** Attempts silent re-pairing with the already trusted PC identity (same cert & pc_id). */
    private suspend fun tryAutoRepair(pairing: Pairing): Boolean {
        return try {
            val updated = autoPair(
                host = pairing.host,
                port = pairing.port,
                expectedFp = pairing.tlsFp,
                expectedPcId = pairing.pcId,
                save = false,
            )
            // Keep pcName/version from the PC response in the new pairing, then save.
            settings.savePairing(updated)
            authLostToken = null
            true
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            false
        }
    }

    private fun startMonitor() {
        monitorJob?.cancel()
        monitorJob = scope.launch(Dispatchers.IO) {
            while (isActive) {
                val pairing = settings.pairing()
                if (pairing == null) {
                    apiRef.set(null)
                    _state.value = ConnectionUiState(status = ConnectionStatus.NOT_CONFIGURED)
                    wake.receive()
                    continue
                }
                if (_state.value.authLost && authLostToken == pairing.token) {
                    wake.receive()
                    continue
                }
                runCatching {
                    _state.update {
                        it.copy(
                            status = ConnectionStatus.CONNECTING,
                            authLost = false,
                            lastError = null,
                            pcName = pairing.pcName,
                            pcVersion = pairing.pcVersion,
                            host = pairing.host,
                            port = pairing.port,
                        )
                    }
                }
                val client = PcApiClient(pairing.host, pairing.port, pairing.tlsFp, pairing.token)
                try {
                    val info = client.getInfo()
                    apiRef.set(client)
                    retryAttempt = 0
                    val displayName = info.pcName.ifBlank { pairing.pcName }
                    val version = info.pcVersion.ifBlank { pairing.pcVersion }
                    runCatching { settings.updatePcMeta(displayName, version) }
                    _state.value = ConnectionUiState(
                        status = ConnectionStatus.CONNECTED,
                        pcName = displayName,
                        pcVersion = version,
                        pcId = info.pcId.ifBlank { pairing.pcId },
                        host = pairing.host,
                        port = pairing.port,
                        pcLocked = info.locked,
                        frozenCount = info.frozenCount,
                        playActive = info.playActive,
                        authLost = false,
                        lastError = null,
                        connectedSince = System.currentTimeMillis(),
                    )

                    // Supervision loop while connected.
                    while (isActive) {
                        withTimeoutOrNull(HEALTH_INTERVAL_MS) { wake.receive() }
                        val latest = settings.pairing()
                        if (latest == null || latest.token != pairing.token || latest.pcId != pairing.pcId) break
                        try {
                            val fresh = client.getInfo()
                            val name = fresh.pcName.ifBlank { pairing.pcName }
                            val ver = fresh.pcVersion.ifBlank { pairing.pcVersion }
                            runCatching { settings.updatePcMeta(name, ver) }
                            _state.update { cur ->
                                if (cur.status == ConnectionStatus.CONNECTED) {
                                    cur.copy(
                                        pcName = name,
                                        pcVersion = ver,
                                        host = latest.host,
                                        port = latest.port,
                                        pcLocked = fresh.locked,
                                        frozenCount = fresh.frozenCount,
                                        playActive = fresh.playActive,
                                        lastError = null,
                                    )
                                } else cur
                            }
                            if (latest.host != pairing.host || latest.port != pairing.port) break
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: ApiException) {
                            if (e.code == "unauthorized") {
                                val repaired = tryAutoRepair(pairing)
                                if (repaired) {
                                    apiRef.set(null)
                                    break
                                }
                                markAuthLost(pairing, e.message)
                                break
                            }
                            if (e.code == "tls_mismatch") {
                                markAuthLost(pairing, "Сертификат компьютера изменился. Подключите компьютер заново.")
                                break
                            }
                            apiRef.set(null)
                            markOffline(pairing, e.message)
                            break
                        } catch (e: Exception) {
                            apiRef.set(null)
                            markOffline(pairing, "Нет связи с компьютером")
                            break
                        }
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: ApiException) {
                    apiRef.set(null)
                    if (e.code == "unauthorized") {
                        if (tryAutoRepair(pairing)) continue
                        markAuthLost(pairing, e.message)
                        continue
                    }
                    if (e.code == "tls_mismatch") {
                        markAuthLost(pairing, "Сертификат компьютера изменился. Подключите компьютер заново.")
                        continue
                    }
                    val moved = tryRediscover(pairing)
                    markOffline(pairing, e.message)
                    if (moved != null) continue
                    withTimeoutOrNull(backoffMs()) { wake.receive() }
                } catch (e: Exception) {
                    apiRef.set(null)
                    markOffline(pairing, "Нет связи с компьютером")
                    withTimeoutOrNull(backoffMs()) { wake.receive() }
                }
            }
        }
    }

    // -- Automatic pairing --------------------------------------------------------
    /**
     * Full zero-confirmation pairing flow:
     *  1. identifies the PC with /ping + HMAC proof bound to its TLS certificate,
     *  2. verifies the optional discovery offer (tls_fp / pc_id) before trusting,
     *  3. exchanges a device proof for a device token via /pair/auto and pins the cert.
     */
    suspend fun autoPair(
        host: String,
        port: Int,
        expectedFp: String? = null,
        expectedPcId: String? = null,
        save: Boolean = true,
    ): Pairing {
        val nonce1 = randomNonce()
        val bootstrap = PcApiClient.bootstrapClient(host, port)
        val (info, fp) = bootstrap.probeIdentity(nonce1)
        if (!expectedFp.isNullOrEmpty() && !fp.equals(expectedFp, ignoreCase = true)) {
            throw ApiException("tls_mismatch", "Сертификат компьютера не совпадает с найденным в сети")
        }
        if (!expectedPcId.isNullOrEmpty() && info.pcId != expectedPcId) {
            throw ApiException("tls_mismatch", "Компьютер не прошёл проверку подлинности")
        }
        val pinned = PcApiClient(host, port, fp, null, readTimeoutSec = 15)
        val nonce2 = randomNonce()
        val (outcome, fp2) = pinned.autoPair(settings.deviceId, deviceName, info, fp, nonce2)
        if (!fp2.equals(fp, ignoreCase = true) || !outcome.tlsFp.equals(fp, ignoreCase = true) || outcome.pcId != info.pcId) {
            throw ApiException("tls_mismatch", "Сертификат компьютера изменился во время подключения")
        }
        if (outcome.token.isBlank()) throw ApiException("pairing_failed", "Компьютер не выдал токен доступа")
        val pairing = Pairing(
            pcId = info.pcId.ifBlank { outcome.pcId },
            host = host,
            port = port,
            token = outcome.token,
            tlsFp = fp,
            pcName = info.pcName.ifBlank { outcome.pcName },
            pcVersion = info.pcVersion.ifBlank { outcome.pcVersion },
        )
        if (save) {
            settings.savePairing(pairing)
            authLostToken = null
            notifyPairingChanged()
        }
        return pairing
    }

    companion object {
        private const val HEALTH_INTERVAL_MS = 20_000L
    }
}
