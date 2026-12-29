package com.byebyedima.mobile.ui.screens

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.ScreamerInfo
import com.byebyedima.mobile.core.ScreamerPack
import com.byebyedima.mobile.domain.ConnectionStatus
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ScreamerUiState(
    val items: List<ScreamerInfo> = ScreamerPack.items,
    val loading: Boolean = false,
    val triggeringId: String? = null,
    val triggeredId: String? = null,
    val connected: Boolean = false,
    val error: String? = null,
)

/** Lists the screamer variants and asks the PC to play the selected one. */
class ScreamerViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val _state = MutableStateFlow(ScreamerUiState())
    val state: StateFlow<ScreamerUiState> = _state.asStateFlow()
    private var loadJob: Job? = null
    private var clearJob: Job? = null

    fun setConnected(connected: Boolean) {
        _state.update { it.copy(connected = connected) }
    }

    fun load() {
        val conn = graph.connection.state.value
        if (conn.status != ConnectionStatus.CONNECTED) {
            _state.update { it.copy(connected = false) }
            return
        }
        if (loadJob?.isActive == true) return
        loadJob = viewModelScope.launch {
            _state.update { it.copy(loading = true, connected = true) }
            try {
                val api = graph.connection.requireApi()
                val items = api.getScreamers()
                _state.update {
                    it.copy(
                        items = if (items.isNotEmpty()) items else ScreamerPack.items,
                        loading = false,
                        error = null,
                    )
                }
            } catch (e: ApiException) {
                _state.update { it.copy(loading = false, error = if (e.code == "not_found") null else e.message) }
                if (e.code == "unauthorized" || e.code == "network_error" || e.code == "offline") {
                    graph.connection.kick()
                }
            } catch (_: Exception) {
                _state.update { it.copy(loading = false) }
            }
        }
    }

    fun trigger(id: String, onTriggered: (String) -> Unit) {
        if (_state.value.triggeringId != null) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(error = "Нет связи с ПК") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(triggeringId = id, error = null) }
            try {
                val res = api.triggerScreamer(id)
                _state.update { it.copy(triggeringId = null, triggeredId = id, connected = true, error = null) }
                onTriggered(res.name)
                clearJob?.cancel()
                clearJob = viewModelScope.launch {
                    delay(2400)
                    _state.update { if (it.triggeredId == id) it.copy(triggeredId = null) else it }
                }
            } catch (e: ApiException) {
                _state.update { it.copy(triggeringId = null, error = e.message) }
                if (e.code == "network_error" || e.code == "offline" || e.code == "unauthorized") {
                    graph.connection.kick()
                }
            } catch (_: Exception) {
                _state.update { it.copy(triggeringId = null, error = "Не удалось запустить скример") }
            }
        }
    }

    fun clearError() {
        _state.update { it.copy(error = null) }
    }
}
