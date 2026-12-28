package com.byebyedima.mobile.ui.screens

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.LockState
import com.byebyedima.mobile.domain.ConnectionStatus
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class LockUiState(
    val lock: LockState? = null,
    val loading: Boolean = false,
    val scheduling: Boolean = false,
    val cancelling: Boolean = false,
    val error: String? = null,
    val connected: Boolean = false,
)

/** Drives the ByeByeDima Lock schedule screen (Sleep). */
class LockViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val _state = MutableStateFlow(LockUiState())
    val state: StateFlow<LockUiState> = _state.asStateFlow()
    private val _events = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val events: SharedFlow<String> = _events.asSharedFlow()
    private var refreshJob: Job? = null

    fun refresh(showSpinner: Boolean = false) {
        val conn = graph.connection.state.value
        if (conn.status != ConnectionStatus.CONNECTED) {
            _state.update { it.copy(connected = false, loading = false) }
            return
        }
        if (refreshJob?.isActive == true) return
        refreshJob = viewModelScope.launch {
            if (showSpinner) _state.update { it.copy(loading = true) }
            try {
                val api = graph.connection.requireApi()
                val ls = api.getLockState()
                _state.update { it.copy(lock = ls, loading = false, connected = true, error = null) }
            } catch (e: ApiException) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = if (it.lock == null) e.message else it.error,
                    )
                }
                if (e.code == "network_error" || e.code == "offline" || e.code == "unauthorized") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(loading = false) }
            }
        }
    }

    fun schedule(startDelaySec: Long, durationSec: Long, pin: String, onSuccess: () -> Unit) {
        if (_state.value.scheduling) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(error = "Нет связи с компьютером") }
            _events.tryEmit("Нет связи с компьютером")
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(scheduling = true, error = null) }
            try {
                val ls = api.scheduleLock(startDelaySec, durationSec, pin)
                _state.update { it.copy(scheduling = false, lock = ls, connected = true, error = null) }
                _events.tryEmit(if (startDelaySec <= 0) "Блокировка запускается" else "Расписание создано")
                onSuccess()
            } catch (e: ApiException) {
                _state.update { it.copy(scheduling = false, error = e.message) }
                _events.tryEmit(e.message)
            } catch (e: Exception) {
                val msg = "Не удалось создать расписание"
                _state.update { it.copy(scheduling = false, error = msg) }
                _events.tryEmit(msg)
            }
        }
    }

    fun cancelSchedule() {
        if (_state.value.cancelling) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _events.tryEmit("Нет связи с компьютером")
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(cancelling = true, error = null) }
            try {
                val ls = api.cancelLock()
                _state.update { it.copy(cancelling = false, lock = ls, error = null) }
                _events.tryEmit(if (ls.locked) "Блокировка снята" else "Расписание отменено")
            } catch (e: ApiException) {
                _state.update { it.copy(cancelling = false, error = e.message) }
                _events.tryEmit(e.message)
            } catch (e: Exception) {
                _state.update { it.copy(cancelling = false) }
                _events.tryEmit("Не удалось отменить расписание")
            }
        }
    }

    fun clearError() {
        _state.update { it.copy(error = null) }
    }
}
