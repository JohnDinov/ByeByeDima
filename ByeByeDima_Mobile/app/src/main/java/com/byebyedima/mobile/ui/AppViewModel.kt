package com.byebyedima.mobile.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.DiscoveredPc
import com.byebyedima.mobile.core.MobileUpdateInfo
import com.byebyedima.mobile.core.PcUpdateCheck
import com.byebyedima.mobile.core.PlayResult
import com.byebyedima.mobile.core.RobloxProfile
import com.byebyedima.mobile.core.UpdateException
import com.byebyedima.mobile.data.MobileUpdateResult
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import kotlin.coroutines.cancellation.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

sealed interface PairingUiState {
    data object Idle : PairingUiState
    data class Connecting(val pcName: String, val host: String, val port: Int) : PairingUiState
    data class Success(val pcName: String) : PairingUiState
    data class Error(val message: String) : PairingUiState
}

data class DiscoveryUiState(
    val scanning: Boolean = false,
    val results: List<DiscoveredPc> = emptyList(),
    val hasScanned: Boolean = false,
)

sealed interface PlayUiState {
    data object Idle : PlayUiState
    data class Sending(val mode: String = "launch") : PlayUiState
    data class Active(val result: PlayResult) : PlayUiState
    data class Restoring(val result: PlayResult) : PlayUiState
    data class Restored(val restored: Int) : PlayUiState
    data class Error(val message: String, val code: String = "") : PlayUiState
}

sealed interface MobileUpdateUiState {
    data object Idle : MobileUpdateUiState
    data object Checking : MobileUpdateUiState
    data class UpToDate(val current: String, val latest: String?) : MobileUpdateUiState
    data class Available(val info: MobileUpdateInfo, val current: String) : MobileUpdateUiState
    data class Downloading(val info: MobileUpdateInfo, val progress: Int) : MobileUpdateUiState
    data class ReadyToInstall(val info: MobileUpdateInfo, val apkPath: String, val installerLaunched: Boolean = false) : MobileUpdateUiState
    data class Error(val message: String) : MobileUpdateUiState
}

sealed interface PcUpdateUiState {
    data object Idle : PcUpdateUiState
    data object Checking : PcUpdateUiState
    data class UpToDate(val current: String, val latest: String?) : PcUpdateUiState
    data class Available(val check: PcUpdateCheck) : PcUpdateUiState
    data class Applying(val check: PcUpdateCheck, val phase: String, val progress: Int) : PcUpdateUiState
    data class Reconnecting(val targetVersion: String) : PcUpdateUiState
    data class Done(val version: String) : PcUpdateUiState
    data class Error(val message: String) : PcUpdateUiState
}

data class UpdateBadge(
    val mobileAvailable: Boolean = false,
    val mobileVersion: String? = null,
    val pcAvailable: Boolean = false,
    val pcVersion: String? = null,
) {
    val anyAvailable: Boolean get() = mobileAvailable || pcAvailable
}

class AppViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val settings = graph.settings
    private val updateRepo = graph.updates

    val connState: StateFlow<ConnectionUiState> = graph.connection.state

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    private val _connectSheetVisible = MutableStateFlow(false)
    val connectSheetVisible: StateFlow<Boolean> = _connectSheetVisible.asStateFlow()

    private val _pairing = MutableStateFlow<PairingUiState>(PairingUiState.Idle)
    val pairing: StateFlow<PairingUiState> = _pairing.asStateFlow()

    private val _discovery = MutableStateFlow(DiscoveryUiState())
    val discovery: StateFlow<DiscoveryUiState> = _discovery.asStateFlow()

    private val _playState = MutableStateFlow<PlayUiState>(PlayUiState.Idle)
    val playState: StateFlow<PlayUiState> = _playState.asStateFlow()

    private val _playProfile = MutableStateFlow(RobloxProfile())
    val playProfile: StateFlow<RobloxProfile> = _playProfile.asStateFlow()

    private val _mobileUpdate = MutableStateFlow<MobileUpdateUiState>(MobileUpdateUiState.Idle)
    val mobileUpdate: StateFlow<MobileUpdateUiState> = _mobileUpdate.asStateFlow()

    private val _pcUpdate = MutableStateFlow<PcUpdateUiState>(PcUpdateUiState.Idle)
    val pcUpdate: StateFlow<PcUpdateUiState> = _pcUpdate.asStateFlow()

    private val _updateBadge = MutableStateFlow(UpdateBadge())
    val updateBadge: StateFlow<UpdateBadge> = _updateBadge.asStateFlow()

    private val _installRequests = MutableSharedFlow<String>(extraBufferCapacity = 2)
    val installRequests: SharedFlow<String> = _installRequests.asSharedFlow()

    private val _todayScreenTime = MutableStateFlow<Long?>(null)
    val todayScreenTime: StateFlow<Long?> = _todayScreenTime.asStateFlow()

    private val _lastChatText = MutableStateFlow<String?>(null)
    val lastChatText: StateFlow<String?> = _lastChatText.asStateFlow()

    private var pairingJob: Job? = null
    private var discoveryJob: Job? = null
    private var mobileCheckJob: Job? = null
    private var pcCheckJob: Job? = null
    private var downloadJob: Job? = null
    private var pcApplyJob: Job? = null
    private var homeDataJob: Job? = null
    private var autoDiscoveryDone = false

    init {
        refreshMobileBadge()
        viewModelScope.launch {
            var lastKey: String? = null
            connState.collect { state ->
                val key = "${state.status.name}:${state.pcVersion ?: ""}"
                if (state.status == ConnectionStatus.CONNECTED) {
                    if (key != lastKey) {
                        lastKey = key
                        refreshPcBadge()
                        refreshHomeData()
                    }
                } else {
                    lastKey = null
                }
            }
        }
        // First launch with no paired PC: discover and auto-pair without any user action.
        viewModelScope.launch {
            delay(500)
            if (connState.value.status == ConnectionStatus.NOT_CONFIGURED && !autoDiscoveryDone) {
                startDiscovery(auto = true)
            }
        }
    }

    fun emitMessage(text: String) {
        _messages.tryEmit(text)
    }

    private fun ensureConnectedOrPrompt(): Boolean {
        val state = connState.value
        return when (state.status) {
            ConnectionStatus.CONNECTED -> true
            ConnectionStatus.NOT_CONFIGURED -> {
                openConnectSheet()
                false
            }
            ConnectionStatus.CONNECTING -> {
                emitMessage("Подключение к компьютеру…")
                false
            }
            ConnectionStatus.OFFLINE -> {
                if (state.authLost) {
                    emitMessage("Нужно подключить компьютер заново")
                    openConnectSheet()
                } else {
                    emitMessage(state.lastError ?: "Нет связи с компьютером")
                }
                graph.connection.kick()
                false
            }
        }
    }

    // ------------------------------------------------------------------ Connect
    fun openConnectSheet() {
        _connectSheetVisible.value = true
        if (_pairing.value !is PairingUiState.Connecting) {
            _pairing.value = PairingUiState.Idle
        }
        startDiscovery(auto = false)
    }

    fun closeConnectSheet() {
        _connectSheetVisible.value = false
        cancelPairing()
        if (_pairing.value !is PairingUiState.Success) _pairing.value = PairingUiState.Idle
        _discovery.value = DiscoveryUiState()
    }

    fun startDiscovery(auto: Boolean = false) {
        if (discoveryJob?.isActive == true) return
        discoveryJob = viewModelScope.launch {
            _discovery.update { it.copy(scanning = true) }
            val result = runCatching { graph.discovery.discover(2600) }
            result.onSuccess { list ->
                _discovery.value = DiscoveryUiState(scanning = false, results = list, hasScanned = true)
                if (auto) {
                    autoDiscoveryDone = true
                    if (connState.value.status == ConnectionStatus.NOT_CONFIGURED && list.size == 1) {
                        val pc = list.first()
                        pairWith(pc.host, pc.port, pc, auto = true)
                    }
                }
            }.onFailure {
                _discovery.value = DiscoveryUiState(scanning = false, results = emptyList(), hasScanned = true)
            }
        }
    }

    fun cancelPairing() {
        pairingJob?.cancel()
        pairingJob = null
        if (_pairing.value is PairingUiState.Connecting) {
            _pairing.value = PairingUiState.Idle
        }
    }

    fun clearPairingError() {
        if (_pairing.value is PairingUiState.Error) _pairing.value = PairingUiState.Idle
    }

    /**
     * Automatic pairing (no confirmation on the PC). The phone verifies the PC's
     * HMAC proof bound to its TLS certificate before trusting it.
     */
    fun pairWith(host: String, port: Int, offer: DiscoveredPc? = null, auto: Boolean = false) {
        val current = _pairing.value
        if (current is PairingUiState.Connecting) return
        pairingJob?.cancel()
        pairingJob = viewModelScope.launch {
            val name = offer?.name ?: host
            if (!auto) _pairing.value = PairingUiState.Connecting(name, host, port)
            try {
                val pairing = graph.connection.autoPair(
                    host = host,
                    port = port,
                    expectedFp = offer?.tlsFp,
                    expectedPcId = offer?.pcId,
                )
                _pairing.value = PairingUiState.Success(pairing.pcName)
                _discovery.value = DiscoveryUiState()
                _connectSheetVisible.value = false
                if (auto) emitMessage("Компьютер ${pairing.pcName} подключён")
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                if (auto) {
                    _pairing.value = PairingUiState.Idle
                    emitMessage("Не удалось подключиться автоматически: ${e.message}")
                } else {
                    _pairing.value = PairingUiState.Error(e.message)
                }
            } catch (e: Exception) {
                val msg = "Не удалось подключиться: ${e.message ?: "неизвестная ошибка"}"
                if (auto) {
                    _pairing.value = PairingUiState.Idle
                    emitMessage(msg)
                } else {
                    _pairing.value = PairingUiState.Error(msg)
                }
            }
        }
    }

    fun finishPairingSuccess() {
        if (_pairing.value is PairingUiState.Success) {
            _pairing.value = PairingUiState.Idle
            _connectSheetVisible.value = false
        }
    }

    fun forgetPc() {
        cancelPairing()
        graph.connection.forgetPc()
        _pairing.value = PairingUiState.Idle
        startDiscovery(auto = false)
    }

    // --------------------------------------------------------------------- Play
    fun loadPlayProfile() {
        val api = graph.connection.currentApiOrNull() ?: return
        viewModelScope.launch {
            runCatching { api.getPlayProfile() }.onSuccess { p -> _playProfile.value = p }
        }
    }

    /**
     * Launch Roblox on the PC:
     *  * mode="launch"        — open Roblox Player (Roblox uses its saved PC session);
     *  * mode="place"         — join the place from `place` (link / id);
     *  * mode="account_place" — resolve `username` on Roblox, pick the account's
     *                           public place and join it directly.
     */
    fun play(mode: String, username: String = "", place: String = "") {
        if (!ensureConnectedOrPrompt()) return
        val api = graph.connection.currentApiOrNull() ?: return
        if (_playState.value is PlayUiState.Sending || _playState.value is PlayUiState.Restoring) return
        viewModelScope.launch {
            _playState.value = PlayUiState.Sending(mode)
            try {
                val res = api.play(mode = mode, username = username, place = place)
                _playState.value = PlayUiState.Active(res)
                graph.connection.kick()
                runCatching { api.getPlayProfile() }.onSuccess { p -> _playProfile.value = p }
                val msg = when {
                    res.mode == "place" || res.mode == "account_place" -> {
                        val target = res.placeName?.takeIf { it.isNotBlank() } ?: res.placeId?.let { "#$it" }
                        if (res.placeName.isNullOrBlank() && res.placeId != null) "Заходим на плейс ${res.placeId}" else if (target != null) "Заходим на плейс «$target»" else "Заходим на плейс"
                    }
                    !res.foreground -> "Окно Roblox не вышло вперёд"
                    else -> "Roblox запущен"
                }
                emitMessage(msg)
            } catch (e: ApiException) {
                _playState.value = PlayUiState.Error(e.message, e.code)
                if (e.code == "roblox_not_installed") emitMessage("Roblox не установлен")
            } catch (e: Exception) {
                _playState.value = PlayUiState.Error("Не удалось запустить Roblox")
            }
        }
    }

    fun restorePlay() {
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            emitMessage("Нет связи с компьютером")
            return
        }
        val current = _playState.value
        if (current is PlayUiState.Sending || current is PlayUiState.Restoring) return
        val previous: PlayResult? = (current as? PlayUiState.Active)?.result
        viewModelScope.launch {
            if (previous != null) _playState.value = PlayUiState.Restoring(previous) else _playState.value = PlayUiState.Sending("restore")
            try {
                val res = api.playRestore()
                _playState.value = PlayUiState.Restored(res.restored)
                graph.connection.kick()
                emitMessage(if (res.restored > 0) "Окна восстановлены: ${res.restored}" else "Свёрнутых окон не осталось")
            } catch (e: ApiException) {
                _playState.value = if (previous != null) PlayUiState.Active(previous) else PlayUiState.Error(e.message)
                emitMessage(e.message)
            }
        }
    }

    fun syncPlayStateOnOpen() {
        loadPlayProfile()
        if (_playState.value !is PlayUiState.Idle) return
        val api = graph.connection.currentApiOrNull() ?: return
        viewModelScope.launch {
            runCatching { api.getState() }.onSuccess { state ->
                if (state.playActive && _playState.value is PlayUiState.Idle) {
                    _playState.value = PlayUiState.Active(
                        PlayResult(
                            playing = true,
                            app = "Roblox",
                            exe = state.playExe ?: "",
                            method = "",
                            foreground = true,
                            minimized = state.playMinimized,
                            totalMinimized = state.playMinimized,
                            mode = state.playMode,
                            username = state.playUsername,
                            placeId = state.playPlaceId,
                            placeName = state.playPlaceName,
                        )
                    )
                }
            }
        }
    }

    // ------------------------------------------------------------------ Home data
    fun refreshHomeData() {
        val api = graph.connection.currentApiOrNull() ?: return
        if (connState.value.status != ConnectionStatus.CONNECTED) return
        if (homeDataJob?.isActive == true) return
        homeDataJob = viewModelScope.launch {
            runCatching { api.getScreenTimeReport("today") }.onSuccess { rep ->
                _todayScreenTime.value = rep.summary.totalSeconds
            }
            runCatching { api.getChatMessages(limit = 1) }.onSuccess { msgs ->
                val last = msgs.lastOrNull()
                _lastChatText.value = when (last?.kind) {
                    "sticker" -> last.text.ifBlank { "Стикер" }
                    "photo" -> last.text.ifBlank { "Фото" }
                    else -> last?.text?.takeIf { it.isNotBlank() }
                }
            }
        }
    }

    // ------------------------------------------------------------------ Updates
    private fun refreshMobileBadge() {
        viewModelScope.launch {
            val res = runCatching { updateRepo.checkForUpdate() }.getOrNull()
            when (res) {
                is MobileUpdateResult.Available -> _updateBadge.update { it.copy(mobileAvailable = true, mobileVersion = res.info.version) }
                is MobileUpdateResult.UpToDate -> _updateBadge.update { it.copy(mobileAvailable = false, mobileVersion = res.latestVersion) }
                null -> Unit
            }
        }
    }

    private fun refreshPcBadge() {
        val api = graph.connection.currentApiOrNull() ?: return
        viewModelScope.launch {
            val chk = runCatching { api.checkPcUpdate() }.getOrNull() ?: return@launch
            _updateBadge.update {
                it.copy(pcAvailable = chk.available, pcVersion = if (chk.available) chk.latestVersion else chk.currentVersion)
            }
        }
    }

    fun checkMobileUpdate() {
        if (_mobileUpdate.value is MobileUpdateUiState.Downloading) return
        mobileCheckJob?.cancel()
        mobileCheckJob = viewModelScope.launch {
            _mobileUpdate.value = MobileUpdateUiState.Checking
            try {
                when (val res = updateRepo.checkForUpdate()) {
                    is MobileUpdateResult.Available -> {
                        _mobileUpdate.value = MobileUpdateUiState.Available(res.info, res.currentVersion)
                        _updateBadge.update { it.copy(mobileAvailable = true, mobileVersion = res.info.version) }
                    }
                    is MobileUpdateResult.UpToDate -> {
                        _mobileUpdate.value = MobileUpdateUiState.UpToDate(res.currentVersion, res.latestVersion)
                        _updateBadge.update { it.copy(mobileAvailable = false, mobileVersion = res.latestVersion) }
                    }
                }
            } catch (e: UpdateException) {
                _mobileUpdate.value = MobileUpdateUiState.Error(e.message)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _mobileUpdate.value = MobileUpdateUiState.Error("Не удалось проверить обновления")
            }
        }
    }

    fun downloadMobileUpdate() {
        val cur = _mobileUpdate.value as? MobileUpdateUiState.Available ?: return
        if (downloadJob?.isActive == true) return
        downloadJob = viewModelScope.launch {
            val info = cur.info
            _mobileUpdate.value = MobileUpdateUiState.Downloading(info, 0)
            try {
                val file = updateRepo.downloadAndVerify(info) { p ->
                    _mobileUpdate.update { s -> if (s is MobileUpdateUiState.Downloading) s.copy(progress = p) else s }
                }
                _mobileUpdate.value = MobileUpdateUiState.ReadyToInstall(info, file.absolutePath)
                _installRequests.emit(file.absolutePath)
            } catch (e: UpdateException) {
                _mobileUpdate.value = MobileUpdateUiState.Error(e.message)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _mobileUpdate.value = MobileUpdateUiState.Error("Не удалось загрузить обновление")
            }
        }
    }

    fun requestInstallAgain() {
        val cur = _mobileUpdate.value as? MobileUpdateUiState.ReadyToInstall ?: return
        _installRequests.tryEmit(cur.apkPath)
    }

    fun markInstallerLaunched() {
        val cur = _mobileUpdate.value as? MobileUpdateUiState.ReadyToInstall ?: return
        _mobileUpdate.value = cur.copy(installerLaunched = true)
    }

    fun cancelMobileDownload() {
        downloadJob?.cancel()
        val cur = _mobileUpdate.value
        if (cur is MobileUpdateUiState.Downloading) {
            _mobileUpdate.value = MobileUpdateUiState.Available(cur.info, updateRepo.currentVersion)
        }
    }

    fun checkPcUpdate() {
        val api = graph.connection.currentApiOrNull()
        val st = connState.value
        if (api == null) {
            _pcUpdate.value = PcUpdateUiState.Error(
                if (st.status == ConnectionStatus.NOT_CONFIGURED) "Компьютер не подключён" else "Нет связи с компьютером"
            )
            return
        }
        pcCheckJob?.cancel()
        pcCheckJob = viewModelScope.launch {
            _pcUpdate.value = PcUpdateUiState.Checking
            try {
                val chk = api.checkPcUpdate()
                when {
                    !chk.configured -> {
                        _pcUpdate.value = PcUpdateUiState.Error("Репозиторий обновлений не настроен на компьютере")
                        _updateBadge.update { it.copy(pcAvailable = false) }
                    }
                    chk.available -> {
                        _pcUpdate.value = PcUpdateUiState.Available(chk)
                        _updateBadge.update { it.copy(pcAvailable = true, pcVersion = chk.latestVersion) }
                    }
                    else -> {
                        _pcUpdate.value = PcUpdateUiState.UpToDate(chk.currentVersion, chk.latestVersion)
                        _updateBadge.update { it.copy(pcAvailable = false, pcVersion = chk.currentVersion) }
                    }
                }
            } catch (e: ApiException) {
                _pcUpdate.value = PcUpdateUiState.Error(e.message)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _pcUpdate.value = PcUpdateUiState.Error("Не удалось проверить обновления компьютера")
            }
        }
    }

    fun applyPcUpdate() {
        val cur = _pcUpdate.value as? PcUpdateUiState.Available ?: return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _pcUpdate.value = PcUpdateUiState.Error("Нет связи с компьютером")
            return
        }
        if (pcApplyJob?.isActive == true) return
        pcApplyJob = viewModelScope.launch {
            val targetVersion = cur.check.latestVersion ?: ""
            val oldVersion = cur.check.currentVersion
            try {
                _pcUpdate.value = PcUpdateUiState.Applying(cur.check, "starting", 0)
                api.applyPcUpdate()
                var dropped = false
                val start = System.currentTimeMillis()
                while (System.currentTimeMillis() - start < 240_000) {
                    delay(650)
                    if (targetVersion.isNotEmpty() && connState.value.pcVersion == targetVersion) {
                        _pcUpdate.value = PcUpdateUiState.Done(targetVersion)
                        _updateBadge.update { it.copy(pcAvailable = false, pcVersion = targetVersion) }
                        emitMessage("Компьютер обновлён до v$targetVersion")
                        return@launch
                    }
                    val client = graph.connection.currentApiOrNull()
                    if (connState.value.status != ConnectionStatus.CONNECTED || client == null) {
                        dropped = true
                        break
                    }
                    try {
                        val job = client.getPcUpdateStatus()
                        when (job.state) {
                            "failed" -> {
                                _pcUpdate.value = PcUpdateUiState.Error(job.error ?: "Не удалось обновить компьютер")
                                return@launch
                            }
                            "installing" -> _pcUpdate.value = PcUpdateUiState.Applying(cur.check, "installing", 100)
                            else -> _pcUpdate.value = PcUpdateUiState.Applying(cur.check, job.state, job.progress)
                        }
                    } catch (e: ApiException) {
                        if (e.code == "network_error" || e.code == "offline") {
                            dropped = true
                            break
                        }
                    }
                }
                if (!dropped) {
                    _pcUpdate.value = PcUpdateUiState.Error("ПК не завершил обновление вовремя")
                    return@launch
                }
                _pcUpdate.value = PcUpdateUiState.Reconnecting(targetVersion)
                graph.connection.kick()
                val waitStart = System.currentTimeMillis()
                while (System.currentTimeMillis() - waitStart < 150_000) {
                    delay(500)
                    val st = connState.value
                    if (st.status == ConnectionStatus.CONNECTED) {
                        val ver = st.pcVersion ?: ""
                        if (ver == targetVersion && ver != oldVersion) {
                            _pcUpdate.value = PcUpdateUiState.Done(targetVersion)
                            _updateBadge.update { it.copy(pcAvailable = false, pcVersion = targetVersion) }
                            emitMessage("ПК обновлён до v$targetVersion")
                            return@launch
                        }
                        val since = st.connectedSince
                        if (since != null && since > waitStart + 1200) {
                            _pcUpdate.value = PcUpdateUiState.Error("Версия осталась v$ver")
                            return@launch
                        }
                    }
                }
                _pcUpdate.value = PcUpdateUiState.Error("ПК не вернулся на связь · старая версия сохранена")
            } catch (e: ApiException) {
                _pcUpdate.value = PcUpdateUiState.Error(e.message)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _pcUpdate.value = PcUpdateUiState.Error("Не удалось запустить обновление компьютера")
            }
        }
    }

    fun refreshUpdateBadgesNow() {
        refreshMobileBadge()
        refreshPcBadge()
    }

    fun retryConnection() {
        graph.connection.kick()
    }
}
