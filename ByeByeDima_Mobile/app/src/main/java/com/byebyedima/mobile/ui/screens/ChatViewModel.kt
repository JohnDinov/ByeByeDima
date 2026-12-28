package com.byebyedima.mobile.ui.screens

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.ChatMessage
import com.byebyedima.mobile.domain.ConnectionStatus
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val loading: Boolean = false,
    val sending: Boolean = false,
    val error: String? = null,
    val sendError: String? = null,
    val connected: Boolean = false,
    val loadedOnce: Boolean = false,
)

/** Shared chat state used by both the Chat section and the Sleep/Lock control screen. */
class ChatViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val _state = MutableStateFlow(ChatUiState())
    val state: StateFlow<ChatUiState> = _state.asStateFlow()
    private var refreshJob: Job? = null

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
                _state.update {
                    it.copy(
                        messages = msgs,
                        loading = false,
                        connected = true,
                        error = null,
                        loadedOnce = true,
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

    fun send(text: String, onSent: () -> Unit = {}) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            _state.update { it.copy(sendError = "Введите сообщение") }
            return
        }
        if (_state.value.sending) return
        val api = graph.connection.currentApiOrNull()
        if (api == null) {
            _state.update { it.copy(sendError = "Нет связи с компьютером — сообщение не отправлено") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(sending = true, sendError = null) }
            try {
                api.sendChatMessage(clean)
                _state.update { it.copy(sending = false, sendError = null) }
                onSent()
                refresh()
            } catch (e: ApiException) {
                _state.update { it.copy(sending = false, sendError = e.message) }
                if (e.code == "network_error" || e.code == "offline") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(sending = false, sendError = "Не удалось отправить сообщение") }
            }
        }
    }

    fun clearSendError() {
        _state.update { it.copy(sendError = null) }
    }
}
