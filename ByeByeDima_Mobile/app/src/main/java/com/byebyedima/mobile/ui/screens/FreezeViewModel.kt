package com.byebyedima.mobile.ui.screens

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.AppInfo
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class FreezePending { FREEZING, UNFREEZING }

class FreezeViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph

    private val _apps = MutableStateFlow<List<AppInfo>>(emptyList())
    val apps: StateFlow<List<AppInfo>> = _apps.asStateFlow()

    private val _loading = MutableStateFlow(false)
    val loading: StateFlow<Boolean> = _loading.asStateFlow()

    private val _refreshing = MutableStateFlow(false)
    val refreshing: StateFlow<Boolean> = _refreshing.asStateFlow()

    /** Apps with an operation currently in flight. Taps on these cards are ignored. */
    private val _pending = MutableStateFlow<Map<String, FreezePending>>(emptyMap())
    val pending: StateFlow<Map<String, FreezePending>> = _pending.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    private var refreshJob: Job? = null

    fun refresh(showSpinner: Boolean = false) {
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            if (_apps.value.isEmpty()) _error.value = "Нет связи с компьютером"
            return
        }
        if (refreshJob?.isActive == true) return
        refreshJob = viewModelScope.launch {
            if (showSpinner) _loading.value = true
            _refreshing.value = true
            try {
                val list = api.getApps(includeIcons = true)
                _apps.value = list
                _error.value = null
            } catch (e: ApiException) {
                if (_apps.value.isEmpty()) _error.value = e.message else _messages.tryEmit(e.message)
                if (e.code == "offline" || e.code == "network_error" || e.code == "unauthorized") graph.connection.kick()
            } catch (e: Exception) {
                if (_apps.value.isEmpty()) _error.value = "Не удалось получить список приложений"
            } finally {
                _loading.value = false
                _refreshing.value = false
            }
        }
    }

    /**
     * One tap = one operation. While an operation for this app is in flight further taps
     * are ignored; the server also enforces single-flight per app and X-Request-Id
     * idempotency, so a burst of taps can never queue multiple freeze/unfreeze actions.
     */
    fun toggle(app: AppInfo) {
        if (_pending.value.containsKey(app.id)) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _messages.tryEmit("Нет связи с компьютером")
            return
        }
        val isFrozen = app.frozen || app.status == "frozen" || app.status == "unfreezing"
        val desired = !isFrozen
        val targetId = if (!desired) (app.frozenAppId ?: app.id) else app.id
        val op = if (desired) FreezePending.FREEZING else FreezePending.UNFREEZING
        _pending.update { it + (app.id to op) }
        viewModelScope.launch {
            try {
                val updated = api.setAppFrozen(targetId, desired)
                _apps.update { list ->
                    list.map {
                        if (it.id == app.id) {
                            updated.copy(
                                status = if (desired) "frozen" else "active",
                                frozen = desired,
                                error = null,
                            )
                        } else it
                    }
                }
                graph.connection.kick()
            } catch (e: ApiException) {
                when (e.code) {
                    "operation_in_progress" -> {
                        // Another operation is already running for this app: ignore the tap.
                    }
                    "unauthorized" -> _messages.tryEmit(e.message)
                    else -> _messages.tryEmit(e.message)
                }
                if (e.code == "offline" || e.code == "network_error" || e.code == "unauthorized") graph.connection.kick()
                refresh()
            } catch (e: Exception) {
                _messages.tryEmit("Не удалось изменить состояние приложения")
                refresh()
            } finally {
                _pending.update { it - app.id }
            }
        }
    }
}
