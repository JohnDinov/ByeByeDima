package com.byebyedima.mobile.ui.screens

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.byebyedima.mobile.ByeByeDimaApp
import com.byebyedima.mobile.core.ApiException
import com.byebyedima.mobile.core.ScreenTimeReport
import com.byebyedima.mobile.domain.ConnectionStatus
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ScreenTimePeriodOption(val key: String, val label: String, val shortLabel: String)

val SCREEN_TIME_PERIODS = listOf(
    ScreenTimePeriodOption("today", "Сегодня", "Сегодня"),
    ScreenTimePeriodOption("yesterday", "Вчера", "Вчера"),
    ScreenTimePeriodOption("7d", "Последние 7 дней", "7 дней"),
    ScreenTimePeriodOption("30d", "Последние 30 дней", "30 дней"),
    ScreenTimePeriodOption("this_month", "Этот месяц", "Месяц"),
    ScreenTimePeriodOption("last_month", "Прошлый месяц", "Пр. месяц"),
    ScreenTimePeriodOption("this_year", "Этот год", "Год"),
    ScreenTimePeriodOption("last_year", "Прошлый год", "Пр. год"),
    ScreenTimePeriodOption("all", "За всё время", "Всё время"),
    ScreenTimePeriodOption("custom", "Произвольный период", "Период…"),
)

data class ScreenTimeUiState(
    val report: ScreenTimeReport? = null,
    val loading: Boolean = false,
    val error: String? = null,
    val period: String = "today",
    val customFromMs: Long? = null,
    val customToMs: Long? = null,
    val connected: Boolean = false,
)

class ScreenTimeViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as ByeByeDimaApp).graph
    private val _state = MutableStateFlow(ScreenTimeUiState())
    val state: StateFlow<ScreenTimeUiState> = _state.asStateFlow()
    private var loadJob: Job? = null

    fun load(period: String, fromMs: Long? = null, toMs: Long? = null) {
        loadJob?.cancel()
        val conn = graph.connection.state.value
        if (conn.status != ConnectionStatus.CONNECTED) {
            _state.update {
                it.copy(
                    period = period,
                    customFromMs = fromMs,
                    customToMs = toMs,
                    loading = false,
                    connected = false,
                    error = if (it.report == null) "Нет связи с компьютером" else it.error,
                )
            }
            return
        }
        _state.update {
            it.copy(
                period = period,
                customFromMs = fromMs,
                customToMs = toMs,
                loading = it.report == null,
                error = null,
            )
        }
        loadJob = viewModelScope.launch {
            try {
                val api = graph.connection.requireApi()
                val report = api.getScreenTimeReport(
                    period = period,
                    from = fromMs?.div(1000.0),
                    to = toMs?.div(1000.0),
                )
                _state.update { it.copy(report = report, loading = false, error = null, connected = true) }
            } catch (e: ApiException) {
                _state.update { it.copy(loading = false, error = e.message, connected = e.code != "offline" && e.code != "network_error") }
                if (e.code == "offline" || e.code == "network_error" || e.code == "unauthorized") graph.connection.kick()
            } catch (e: Exception) {
                _state.update { it.copy(loading = false, error = "Не удалось загрузить статистику") }
            }
        }
    }

    fun reload() {
        val s = _state.value
        load(s.period, s.customFromMs, s.customToMs)
    }
}
